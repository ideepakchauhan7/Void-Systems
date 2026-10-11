#!/usr/bin/env python3
"""Scope NSE option contracts from archived daily F&O bhavcopies; no returns or signals."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import time
import uuid
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from data.research.bhavcopy_backfill import fetch, weekdays
from data.research.fo_bhavcopy_backfill import DEFAULT_ROOT, parse_legacy_date, raw_path, required_sessions, url_for

OUTPUT_DIR = Path("research/data/lake/normalized/options/fo_bhavcopy")
MANIFEST = Path("research/data/analytics/research/fo_option_bhavcopy_scope.json")
FIELDS = ("date", "instrument", "symbol", "expiry", "strike", "option_type",
          "open", "high", "low", "close", "settlement", "reported_volume",
          "turnover_rupees", "open_interest", "board_lot_qty",
          "underlying_reference_price", "underlying_reference_source", "schema", "source_sha256")


def quarantine_path(root: Path, day: date) -> Path:
    return root / "quarantine" / f"{day:%Y}" / f"fo_{day:%Y%m%d}.zip"


def parse_options(payload: bytes, expected_day: date) -> list[dict]:
    """Keep traded and untraded option rows from NSE's legacy and UDiFF layouts."""
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        if len(names) != 1:
            raise ValueError(f"Expected one CSV in archive, found {len(names)}")
        reader = csv.DictReader(io.StringIO(archive.read(names[0]).decode("utf-8-sig")))
        rows = list(reader)
    if not rows:
        raise ValueError("F&O archive contains no rows")
    udiff = "TradDt" in rows[0]
    instrument_key = "FinInstrmTp" if udiff else "INSTRUMENT"
    symbol_key = "TckrSymb" if udiff else "SYMBOL"
    expiry_key = "XpryDt" if udiff else "EXPIRY_DT"
    option_types = {"IDO": "index", "STO": "stock"} if udiff else {"OPTIDX": "index", "OPTSTK": "stock"}
    future_types = {"IDF", "STF"} if udiff else {"FUTIDX", "FUTSTK"}
    parse_date = date.fromisoformat if udiff else parse_legacy_date
    option_type_key = "OptnTp" if udiff else ("OPTION_TYP" if "OPTION_TYP" in rows[0] else "OPTIONTYPE")
    if option_type_key not in rows[0]:
        raise ValueError(f"Missing option type column in {expected_day} archive")

    # Legacy files have no underlying price. The nearest unexpired future is an
    # explicitly labelled ATM proxy, not a spot price or executable quote.
    futures: dict[str, tuple[date, float]] = {}
    for row in rows:
        if row[instrument_key] not in future_types:
            continue
        traded = parse_date(row["TradDt"] if udiff else row["TIMESTAMP"])
        if traded != expected_day:
            raise ValueError(f"Internal future trade date {traded} does not match {expected_day}")
        expiry = parse_date(row[expiry_key])
        close = float(row["ClsPric"] if udiff else row["CLOSE"])
        symbol = row[symbol_key].strip()
        if (expiry >= expected_day and math.isfinite(close) and close > 0
                and (symbol not in futures or expiry < futures[symbol][0])):
            futures[symbol] = (expiry, close)

    result = []
    keys = set()
    for row in rows:
        instrument = option_types.get(row[instrument_key])
        if instrument is None:
            continue
        traded = parse_date(row["TradDt"] if udiff else row["TIMESTAMP"])
        expiry = parse_date(row[expiry_key])
        symbol = row[symbol_key].strip()
        strike = float(row["StrkPric"] if udiff else row["STRIKE_PR"])
        side = row[option_type_key]
        if (traded != expected_day or expiry < traded or not math.isfinite(strike)
                or strike <= 0 or side not in {"CE", "PE", "CA", "PA"}):
            raise ValueError(f"Invalid option contract in {expected_day}: {symbol} {expiry} {strike} {side}")
        key = (instrument, symbol, expiry, strike, side)
        if key in keys:
            raise ValueError(f"Duplicate option contract in {expected_day}: {key}")
        keys.add(key)
        price_fields = (("OpnPric", "HghPric", "LwPric", "ClsPric", "SttlmPric", "TtlTradgVol", "TtlTrfVal", "OpnIntrst")
                        if udiff else ("OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS", "VAL_INLAKH", "OPEN_INT"))
        opening, high, low, close, settlement, volume, turnover, open_interest = (float(row[name]) for name in price_fields)
        if any(not math.isfinite(value) or value < 0 for value in
               (opening, high, low, close, settlement, volume, turnover, open_interest)):
            raise ValueError(f"Negative option price, volume, or interest in {expected_day}: {key}")
        underlying = float(row.get("UndrlygPric") or 0) if udiff else 0.0
        if not math.isfinite(underlying) or underlying < 0:
            raise ValueError(f"Invalid underlying reference in {expected_day}: {key}")
        source = "reported_underlying_price" if underlying > 0 else ""
        if not source and symbol in futures:
            underlying = futures[symbol][1]
            source = "nearest_future_close_proxy"
        result.append({
            "date": traded.isoformat(), "instrument": instrument, "symbol": symbol,
            "expiry": expiry.isoformat(), "strike": strike, "option_type": side,
            "open": opening, "high": high, "low": low, "close": close,
            "settlement": settlement, "reported_volume": volume,
            "turnover_rupees": turnover if udiff else turnover * 100_000,
            "open_interest": open_interest,
            "board_lot_qty": row.get("NewBrdLotQty", "") if udiff else "",
            "underlying_reference_price": underlying if source else "",
            "underlying_reference_source": source,
            "schema": "udiff" if udiff else "legacy",
        })
    if not result:
        raise ValueError(f"No option rows in {expected_day} archive")
    return result


def acquire_missing(start: date, end: date, root: Path = DEFAULT_ROOT, rps: float = 2.0) -> dict:
    """Fetch missing official ZIPs for options without requiring traded futures rows."""
    if rps <= 0:
        raise ValueError("rps must be positive")
    fetched = 0
    cached = 0
    unresolved = []
    quarantined = {}
    for day in weekdays(start, end):
        target = raw_path(root, day)
        if target.exists():
            cached += 1
            continue
        quarantine = quarantine_path(root, day)
        if quarantine.exists():
            quarantined[day.isoformat()] = "previously quarantined"
            continue
        started = time.monotonic()
        try:
            payload = fetch(url_for(day))
            if payload is None:
                unresolved.append(day.isoformat())
                continue
            try:
                parse_options(payload, day)
            except ValueError as error:
                quarantine.parent.mkdir(parents=True, exist_ok=True)
                temporary = quarantine.with_name(f"{quarantine.name}.{uuid.uuid4().hex}.tmp")
                temporary.write_bytes(payload)
                temporary.replace(quarantine)
                quarantined[day.isoformat()] = str(error)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
            temporary.write_bytes(payload)
            temporary.replace(target)
            fetched += 1
        finally:
            time.sleep(max(0, 1 / rps - (time.monotonic() - started)))
    return {"fetched": fetched, "cached": cached, "unresolved_sessions": unresolved,
            "quarantined_sessions": quarantined}


def build_scope(start: date, end: date, root: Path = DEFAULT_ROOT,
                output_dir: Path = OUTPUT_DIR, manifest_path: Path = MANIFEST) -> dict:
    cash_sessions = required_sessions(start, end)
    raw_days = sorted(day for path in (root / "raw").glob("*/*.zip")
                      if (day := date.fromisoformat(path.stem.removeprefix("fo_"))) >= start and day <= end)
    quarantined_days = sorted(day for path in (root / "quarantine").glob("*/*.zip")
                              if (day := date.fromisoformat(path.stem.removeprefix("fo_"))) >= start and day <= end
                              and day not in raw_days)
    sessions = sorted(set(cash_sessions) | set(raw_days) | set(quarantined_days))
    available = raw_days
    missing = [day.isoformat() for day in cash_sessions if not raw_path(root, day).exists()]
    if not available:
        raise FileNotFoundError("No F&O ZIP archives in the requested range")
    unverified = sorted(set(raw_days) - set(cash_sessions))

    output_dir.mkdir(parents=True, exist_ok=True)
    by_year = defaultdict(list)
    for day in available:
        by_year[day.year].append(day)
    summary = {
        "status": "PARTIAL_SOURCE" if missing or quarantined_days else ("CALENDAR_UNVERIFIED" if unverified else "SOURCE_COMPLETE"),
        "promotion_allowed": False,
        "start": start.isoformat(), "end": end.isoformat(),
        "expected_sessions": len(sessions), "source_sessions": len(available),
        "missing_sessions": missing, "years": {},
        "quarantined_sessions": [day.isoformat() for day in quarantined_days],
        "sessions_outside_cash_calendar": len(unverified),
        "cash_calendar_first_session": cash_sessions[0].isoformat() if cash_sessions else None,
        "limitations": [
            "Daily close and settlement are not executable bid/ask quotes.",
            "Legacy ATM references are nearest-future close proxies, not spot prices.",
            "Dates before the local cash-market calendar cannot be checked for missing F&O sessions.",
            "Quarantined source sessions are excluded from normalized rows and power counts.",
            "Historical board lots are absent from legacy files; option costs and margins require separate evidence.",
            "No returns, alpha, paper, or live activation gate is established by this scope.",
        ],
    }
    for year, days in sorted(by_year.items()):
        target = output_dir / f"{year}.csv.gz"
        temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        contracts = Counter()
        unique_contracts = defaultdict(set)
        expiries = defaultdict(set)
        atm_pairs = Counter()
        zero_by_symbol = Counter()
        zero_volume = 0
        rows_written = 0
        with temporary.open("wb") as raw_output:
            with gzip.GzipFile(filename="", fileobj=raw_output, mode="wb", mtime=0, compresslevel=1) as compressed:
                with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_output:
                    writer = csv.DictWriter(text_output, fieldnames=FIELDS)
                    writer.writeheader()
                    for day in days:
                        payload = raw_path(root, day).read_bytes()
                        digest = hashlib.sha256(payload).hexdigest()
                        records = parse_options(payload, day)
                        around_atm = defaultdict(set)
                        for record in records:
                            record["source_sha256"] = digest
                            writer.writerow(record)
                            rows_written += 1
                            symbol = record["symbol"]
                            contracts[symbol] += 1
                            unique_contracts[symbol].add((record["instrument"], record["expiry"],
                                                          record["strike"], record["option_type"]))
                            expiries[symbol].add(record["expiry"])
                            zero_volume += record["reported_volume"] == 0
                            zero_by_symbol[symbol] += record["reported_volume"] == 0
                            reference = record["underlying_reference_price"]
                            if reference and abs(record["strike"] / reference - 1) <= 0.05:
                                around_atm[(symbol, record["expiry"], record["strike"])].add(record["option_type"])
                        for (symbol, _, _), sides in around_atm.items():
                            atm_pairs[symbol] += sides in ({"CE", "PE"}, {"CA", "PA"})
        temporary.replace(target)
        summary["years"][str(year)] = {
            "sessions": len(days), "option_rows": rows_written,
            "zero_volume_share": round(zero_volume / rows_written, 6),
            "zero_volume_share_by_underlying": {
                symbol: round(zero_by_symbol[symbol] / count, 6) for symbol, count in sorted(contracts.items())},
            "contract_rows_by_underlying": dict(sorted(contracts.items())),
            "unique_contracts_by_underlying": {symbol: len(values) for symbol, values in sorted(unique_contracts.items())},
            "expiries_by_underlying": {symbol: len(values) for symbol, values in sorted(expiries.items())},
            "paired_atm_strike_days_within_5pct": dict(sorted(atm_pairs.items())),
            "output": str(target),
        }
        print(f"{year}: {len(days)} sessions, {rows_written:,} option rows", flush=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = manifest_path.with_name(f"{manifest_path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    temporary.replace(manifest_path)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2019, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 12, 31))
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args()
    result = build_scope(args.start, args.end, args.root, args.output_dir, args.manifest)
    print(f"{result['status']}: {result['source_sessions']}/{result['expected_sessions']} sessions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
