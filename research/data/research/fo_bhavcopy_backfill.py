#!/usr/bin/env python3
"""Resumable NSE F&O bhavcopy archive for index-futures calendar research.

The cash-market bhavcopy archive supplies the required trading sessions. A missing
F&O file is therefore an unresolved gap, never silently reclassified as a holiday.
Daily closes support economic screening only; they are not synchronized two-leg
quotes and cannot establish executable spread returns.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import time
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any, Iterable

from data.research.bhavcopy_backfill import DEFAULT_ROOT as CM_ROOT
from data.research.bhavcopy_backfill import fetch, stored_days

DEFAULT_ROOT = Path("research/data/lake/reference/fo_bhavcopy")
DEFAULT_PANEL = Path("research/data/analytics/fo_index_futures_contract_panel.csv")
DEFAULT_MANIFEST = Path("research/data/analytics/fo_index_futures_contract_panel_manifest.json")
CUTOVER = date(2024, 7, 8)
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
SYMBOLS = ("NIFTY", "BANKNIFTY")
REPORT_PAGE = "https://www.nseindia.com/report-detail/fo_eq_security"
CONTRACT_API = "https://www.nseindia.com/api/historicalOR/foCPV"


def url_for(day: date) -> str:
    if day >= CUTOVER:
        return ("https://nsearchives.nseindia.com/content/fo/"
                f"BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip")
    month = MONTHS[day.month - 1]
    return ("https://nsearchives.nseindia.com/content/historical/DERIVATIVES/"
            f"{day.year}/{month}/fo{day.day:02d}{month}{day.year}bhav.csv.zip")


def raw_path(root: Path, day: date) -> Path:
    return root / "raw" / f"{day:%Y}" / f"fo_{day:%Y%m%d}.zip"


def supplement_path(root: Path, day: date) -> Path:
    return root / "supplements" / f"{day:%Y}" / f"fo_{day:%Y%m%d}_contract_api.json"


def required_sessions(start: date, end: date, cm_root: Path = CM_ROOT) -> list[date]:
    return [day for day in stored_days(cm_root) if start <= day <= end]


def _number(value: Any) -> float:
    return float(str(value).strip())


def parse_legacy_date(value: str) -> date:
    """NSE's legacy files use both four- and two-digit years, sometimes within a month."""
    year_text = value.rsplit("-", 1)[-1]
    if len(year_text) not in (2, 4):
        raise ValueError(f"Invalid legacy F&O date: {value}")
    return datetime.strptime(value, "%d-%b-%y" if len(year_text) == 2 else "%d-%b-%Y").date()


def parse_index_futures(payload: bytes, expected_day: date) -> list[dict[str, Any]]:
    """Normalize only NIFTY and BANKNIFTY futures from either NSE layout."""
    if not zipfile.is_zipfile(io.BytesIO(payload)):
        raise ValueError("F&O payload is not a ZIP archive")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        if len(names) != 1:
            raise ValueError(f"Expected one CSV in archive, found {len(names)}")
        reader = csv.DictReader(io.StringIO(archive.read(names[0]).decode("utf-8-sig")))
        rows = list(reader)
    if not rows:
        raise ValueError("F&O archive contains no rows")

    udiff = "TradDt" in rows[0]
    out: list[dict[str, Any]] = []
    for row in rows:
        symbol = (row.get("TckrSymb") if udiff else row.get("SYMBOL") or "").strip()
        instrument = (row.get("FinInstrmTp") if udiff else row.get("INSTRUMENT") or "").strip()
        if symbol not in SYMBOLS or instrument != ("IDF" if udiff else "FUTIDX"):
            continue
        traded = date.fromisoformat(row["TradDt"]) if udiff else parse_legacy_date(row["TIMESTAMP"])
        expiry = date.fromisoformat(row["XpryDt"]) if udiff else parse_legacy_date(row["EXPIRY_DT"])
        if traded != expected_day:
            raise ValueError(f"Internal trade date {traded} does not match {expected_day}")
        record = {
            "date": traded.isoformat(), "symbol": symbol, "expiry": expiry.isoformat(),
            "open": _number(row["OpnPric"] if udiff else row["OPEN"]),
            "high": _number(row["HghPric"] if udiff else row["HIGH"]),
            "low": _number(row["LwPric"] if udiff else row["LOW"]),
            "close": _number(row["ClsPric"] if udiff else row["CLOSE"]),
            "settlement": _number(row["SttlmPric"] if udiff else row["SETTLE_PR"]),
            "reported_volume": _number(row["TtlTradgVol"] if udiff else row["CONTRACTS"]),
            "turnover_rupees": (_number(row["TtlTrfVal"]) if udiff else _number(row["VAL_INLAKH"]) * 100_000),
            "open_interest": _number(row["OpnIntrst"] if udiff else row["OPEN_INT"]),
            "board_lot_qty": _number(row["NewBrdLotQty"]) if udiff and row.get("NewBrdLotQty") else "",
            "schema": "udiff" if udiff else "legacy",
        }
        if record["close"] <= 0 or record["reported_volume"] < 0 or expiry < traded:
            raise ValueError(f"Invalid price, volume, or expiry for {symbol} {expiry}")
        out.append(record)

    keys = [(row["symbol"], row["expiry"]) for row in out]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate symbol/expiry rows")
    counts = Counter(symbol for symbol, expiry in keys)
    if any(counts[symbol] < 2 for symbol in SYMBOLS):
        raise ValueError(f"Insufficient simultaneous expiries: {dict(counts)}")
    for symbol in SYMBOLS:
        ranked = sorted((row for row in out if row["symbol"] == symbol), key=lambda row: row["expiry"])
        for rank, row in enumerate(ranked, 1):
            row["expiry_rank"] = rank
    return sorted(out, key=lambda row: (row["symbol"], row["expiry"]))


def recover_session(day: date, root: Path) -> Path:
    """Recover a missing daily ZIP from NSE's official contract-history API."""
    reference = next((raw_path(root, candidate) for candidate in required_sessions(day, date(day.year, 12, 31))
                      if candidate > day and raw_path(root, candidate).exists()), None)
    if reference is None:
        raise FileNotFoundError("A later cached session is required to discover live expiries")
    reference_rows = parse_index_futures(reference.read_bytes(),
                                         datetime.strptime(reference.stem[3:], "%Y%m%d").date())
    expiries = {symbol: sorted({row["expiry"] for row in reference_rows if row["symbol"] == symbol})
                for symbol in SYMBOLS}
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/javascript, */*; q=0.01",
               "Referer": REPORT_PAGE}
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    opener.open(urllib.request.Request(REPORT_PAGE, headers=headers), timeout=30).read()
    responses = []
    normalized = []
    for symbol in SYMBOLS:
        for expiry_text in expiries[symbol]:
            expiry = date.fromisoformat(expiry_text)
            query = urllib.parse.urlencode({"from": day.strftime("%d-%m-%Y"), "to": day.strftime("%d-%m-%Y"),
                                            "instrumentType": "FUTIDX", "symbol": symbol,
                                            "year": day.year, "expiryDate": expiry.strftime("%d-%b-%Y").upper()})
            url = f"{CONTRACT_API}?{query}"
            with opener.open(urllib.request.Request(url, headers=headers), timeout=30) as response:
                document = json.loads(response.read())
            data = document.get("data", [])
            if len(data) != 1:
                raise ValueError(f"Expected one API row for {symbol} {expiry}, found {len(data)}")
            row = data[0]
            traded = datetime.strptime(row["FH_TIMESTAMP"], "%d-%b-%Y").date()
            actual_expiry = datetime.strptime(row["FH_EXPIRY_DT"], "%d-%b-%Y").date()
            if traded != day or actual_expiry != expiry or row["FH_SYMBOL"] != symbol:
                raise ValueError("Contract-history response does not match the requested contract")
            lot = _number(row["FH_MARKET_LOT"])
            normalized.append({
                "date": day.isoformat(), "symbol": symbol, "expiry": expiry.isoformat(),
                "open": _number(row["FH_OPENING_PRICE"]), "high": _number(row["FH_TRADE_HIGH_PRICE"]),
                "low": _number(row["FH_TRADE_LOW_PRICE"]), "close": _number(row["FH_CLOSING_PRICE"]),
                "settlement": _number(row["FH_SETTLE_PRICE"]),
                "reported_volume": _number(row["FH_TOT_TRADED_QTY"]) / lot,
                "turnover_rupees": _number(row["FH_TOT_TRADED_VAL"]) * 100_000,
                "open_interest": _number(row["FH_OPEN_INT"]), "board_lot_qty": lot,
                "schema": "contract_history_api",
            })
            responses.append({"url": url, "response": document})
    for symbol in SYMBOLS:
        ranked = sorted((row for row in normalized if row["symbol"] == symbol), key=lambda row: row["expiry"])
        for rank, row in enumerate(ranked, 1):
            row["expiry_rank"] = rank
    target = supplement_path(root, day)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps({"source": "NSE_CONTRACT_HISTORY_API", "responses": responses,
                                     "normalized_rows": sorted(normalized, key=lambda row: (row["symbol"], row["expiry"]))},
                                    indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)
    return target


def rows_for_day(root: Path, day: date) -> tuple[list[dict[str, Any]], bytes]:
    archive = raw_path(root, day)
    if archive.exists():
        payload = archive.read_bytes()
        return parse_index_futures(payload, day), payload
    supplement = supplement_path(root, day)
    if not supplement.exists():
        raise FileNotFoundError(day.isoformat())
    payload = supplement.read_bytes()
    rows = json.loads(payload)["normalized_rows"]
    keys = {(row["symbol"], row["expiry"]) for row in rows}
    if len(keys) != len(rows) or any(sum(row["symbol"] == symbol for row in rows) < 2 for symbol in SYMBOLS):
        raise ValueError(f"Invalid supplemental contract set for {day}")
    return rows, payload


def acquire(days: Iterable[date], root: Path, rps: float, refetch: bool = False,
            workers: int = 4) -> dict[str, Any]:
    days = list(days)
    pending = [day for day in days if refetch or
               (not raw_path(root, day).exists() and not supplement_path(root, day).exists())]
    cached = len(days) - len(pending)
    fetched = 0
    unresolved: list[str] = []
    minimum_worker_interval = workers / rps if rps > 0 else 0.0

    def download(day: date) -> tuple[date, bool]:
        started = time.monotonic()
        target = raw_path(root, day)
        payload = fetch(url_for(day))
        if payload is None:
            return day, False
        try:
            parse_index_futures(payload, day)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(".zip.tmp")
            temporary.write_bytes(payload)
            temporary.replace(target)
            return day, True
        finally:
            time.sleep(max(0.0, minimum_worker_interval - (time.monotonic() - started)))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for completed, (day, found) in enumerate(pool.map(download, pending), 1):
            if found:
                fetched += 1
            else:
                unresolved.append(day.isoformat())
            if completed % 50 == 0:
                print(f"  {completed:,}/{len(pending):,} downloads checked; {fetched:,} fetched", flush=True)
    return {"fetched": fetched, "cached": cached, "unresolved_sessions": unresolved}


def build_panel(days: Iterable[date], root: Path, panel_path: Path, manifest_path: Path) -> dict[str, Any]:
    days = list(days)
    missing = [day.isoformat() for day in days
               if not raw_path(root, day).exists() and not supplement_path(root, day).exists()]
    if missing:
        raise FileNotFoundError(f"Missing {len(missing)} required F&O sessions; first: {missing[:5]}")
    records: list[dict[str, Any]] = []
    schema_sessions: Counter[str] = Counter()
    yearly_sessions: Counter[int] = Counter()
    for day in days:
        rows, payload = rows_for_day(root, day)
        digest = hashlib.sha256(payload).hexdigest()
        for row in rows:
            row["source_sha256"] = digest
        records.extend(rows)
        schema_sessions[rows[0]["schema"]] += 1
        yearly_sessions[day.year] += 1
    fieldnames = list(records[0])
    panel_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = panel_path.with_suffix(panel_path.suffix + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
    temporary.replace(panel_path)
    manifest = {
        "status": "SOURCE_COMPLETE", "promotion_allowed": False,
        "first_session": days[0].isoformat(), "last_session": days[-1].isoformat(),
        "sessions": len(days), "contract_rows": len(records),
        "schema_sessions": dict(schema_sessions),
        "sessions_by_year": {str(year): count for year, count in sorted(yearly_sessions.items())},
        "panel": str(panel_path),
        "limitations": [
            "Daily closes are not synchronized executable two-leg quotes.",
            "Reported volume semantics and historical lot sizes require a separate normalization audit.",
            "No transaction-cost, margin, statistical, paper, or activation gate has passed.",
        ],
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_manifest = manifest_path.with_suffix(".json.tmp")
    tmp_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tmp_manifest.replace(manifest_path)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2019, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 12, 31))
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--panel", type=Path, default=DEFAULT_PANEL)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--rps", type=float, default=2.0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--refetch", action="store_true")
    parser.add_argument("--skip-fetch", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--recover-session", type=date.fromisoformat,
                        help="recover one missing daily ZIP from NSE contract history and exit")
    args = parser.parse_args()
    if args.recover_session:
        print(recover_session(args.recover_session, args.root))
        return 0
    days = required_sessions(args.start, args.end)
    if not days:
        raise ValueError("No required cash-market sessions found for the requested range")
    cached = sum(raw_path(args.root, day).exists() or supplement_path(args.root, day).exists() for day in days)
    print(f"{len(days):,} required sessions {days[0]} -> {days[-1]}; {cached:,} cached")
    if args.dry_run:
        return 0
    if not args.skip_fetch:
        result = acquire(days, args.root, args.rps, args.refetch, args.workers)
        print(json.dumps(result), flush=True)
        if result["unresolved_sessions"]:
            return 2
    manifest = build_panel(days, args.root, args.panel, args.manifest)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
