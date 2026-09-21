#!/usr/bin/env python3
"""Backfill expired NIFTY option contracts around the money.

The full chain is 101 expiries x 282 strikes = 28,482 contracts, which is eight
hours at a polite request rate and mostly useless -- deep out-of-the-money
strikes barely trade. A variance-risk-premium test needs the money, so this
pulls a band of strikes either side of at-the-money for each expiry and stops.

ATM is chosen from the underlying's close on the ENTRY session, not on the
expiry: picking the strike that ended up nearest the settlement price would be
choosing the option with hindsight, and for a short-straddle study that is the
difference between measuring a risk premium and measuring the past.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import load_bars, resample_to_daily  # noqa: E402
from data.research.expired_instruments import (  # noqa: E402
    Client,
    ExpiredInstrumentsError,
    is_daily_interval,
)

UNDERLYING = "NSE_INDEX|Nifty 50"
LAKE_ROOT = Path("research/data/lake/normalized/market_data")
OUT_DIR = Path("research/data/lake/normalized/options")

# V3 serves at most one calendar month per request for intervals of 15 minutes or
# finer. The default entry window is a handful of sessions, so this is a guard
# rather than a chunker: if a caller widens the window past the limit the API
# silently returns a truncated series, and a short series with no error is exactly
# the kind of missing leg `load_bars` was taught to raise on.
MAX_INTRADAY_REQUEST_DAYS = 28


def default_out_dir(interval: str) -> Path:
    """Daily keeps the established path; every intraday interval gets its own.

    A8's `expiry=<date>.jsonl` names carry no interval, so sharing a directory
    would make a minute pull and the daily lake indistinguishable on disk.
    """
    return OUT_DIR if is_daily_interval(interval) else OUT_DIR / interval.lower()


def underlying_closes(lake_root: Path = LAKE_ROOT) -> pd.Series:
    """Daily closes of the index, used only to locate at-the-money."""
    frames = load_bars(["NSE_INDEX_Nifty_50"], lake_root=lake_root, unit="minutes", interval=1)
    daily = resample_to_daily(frames)["NSE_INDEX_Nifty_50"]
    closes = daily["close"]
    closes.index = closes.index.tz_localize(None).normalize()
    return closes


def atm_band(contracts: list[dict[str, Any]], spot: float, width: int) -> list[dict[str, Any]]:
    """The `width` strikes either side of spot, calls and puts."""
    strikes = sorted({float(c["strike_price"]) for c in contracts if c.get("strike_price")})
    if not strikes:
        return []
    nearest = min(range(len(strikes)), key=lambda i: abs(strikes[i] - spot))
    keep = set(strikes[max(0, nearest - width): nearest + width + 1])
    return [c for c in contracts if float(c.get("strike_price") or -1) in keep]


def backfill(
    client: Client,
    *,
    width: int,
    entry_offset_sessions: int,
    out_dir: Path,
    interval: str = "day",
    limit_expiries: int = 0,
    resume: bool = True,
) -> dict[str, Any]:
    closes = underlying_closes()
    expiries = client.expiries(UNDERLYING)
    if limit_expiries:
        expiries = expiries[-limit_expiries:]

    intraday = not is_daily_interval(interval)
    out_dir.mkdir(parents=True, exist_ok=True)
    written, skipped, resumed, contracts_total = 0, 0, 0, 0

    for expiry in expiries:
        # Resume by expiry file. The token expires daily and a full minute pull is
        # thousands of requests, so a run that dies at hour two must not start over.
        path = out_dir / f"expiry={expiry}.jsonl"
        if resume and path.exists() and path.stat().st_size > 0:
            resumed += 1
            continue

        expiry_ts = pd.Timestamp(expiry)
        before = closes.index[closes.index < expiry_ts]
        if len(before) <= entry_offset_sessions:
            skipped += 1
            continue
        entry_date = before[-entry_offset_sessions]
        spot = float(closes.loc[entry_date])

        if intraday and (expiry_ts - entry_date).days > MAX_INTRADAY_REQUEST_DAYS:
            raise ValueError(
                f"{expiry}: a {(expiry_ts - entry_date).days}-day window exceeds V3's "
                f"{MAX_INTRADAY_REQUEST_DAYS}-day intraday limit and would be silently "
                "truncated. Reduce --entry-offset or add chunking before widening it.")

        try:
            payload = client._get("/v2/expired-instruments/option/contract",
                                  {"instrument_key": UNDERLYING, "expiry_date": expiry})
        except ExpiredInstrumentsError:
            skipped += 1
            continue
        chain = payload.get("data") or []
        if not chain:
            skipped += 1
            continue

        band = atm_band(chain, spot, width)
        rows: list[dict[str, Any]] = []
        for contract in band:
            try:
                bars = client.candles(
                    contract["instrument_key"], interval,
                    entry_date.strftime("%Y-%m-%d"), expiry)
            except ExpiredInstrumentsError:
                continue
            if bars.empty:
                continue
            contracts_total += 1
            for timestamp, bar in bars.iterrows():
                rows.append({
                    "expiry": expiry,
                    "entry_date": entry_date.strftime("%Y-%m-%d"),
                    "spot_at_entry": spot,
                    "instrument_key": contract["instrument_key"],
                    "trading_symbol": contract.get("trading_symbol"),
                    "strike": float(contract["strike_price"]),
                    "option_type": contract.get("instrument_type") or contract.get("option_type"),
                    "lot_size": contract.get("lot_size"),
                    # Full ISO for intraday. Writing "%Y-%m-%d" here would throw the
                    # time away AFTER the client had correctly preserved it, and a
                    # minute lake indistinguishable from a daily one is the failure
                    # this whole path exists to avoid.
                    "ts": (pd.Timestamp(timestamp).isoformat() if intraday
                           else pd.Timestamp(timestamp).strftime("%Y-%m-%d")),
                    "open": bar["open"], "high": bar["high"],
                    "low": bar["low"], "close": bar["close"], "volume": bar["volume"],
                })

        if rows:
            with path.open("w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row) + "\n")
            written += 1
            print(f"  {expiry}  spot {spot:,.0f}  {len(band)} strikes  {len(rows)} bars")

    return {"expiries_written": written, "expiries_skipped": skipped,
            "expiries_resumed": resumed, "contracts": contracts_total,
            "strike_width": width, "interval": interval,
            "entry_offset_sessions": entry_offset_sessions}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--width", type=int, default=3, help="strikes either side of ATM")
    parser.add_argument("--entry-offset", type=int, default=5, help="sessions before expiry to price ATM from")
    parser.add_argument("--rps", type=float, default=1.5)
    parser.add_argument("--out-dir", type=Path, default=None,
                        help="Default is interval-scoped. The daily lake and a minute pull share "
                             "the same expiry=<date>.jsonl filenames, so one out-dir for both "
                             "means a minute run either overwrites the daily lake or -- with "
                             "resume on, which is the default -- silently skips every expiry and "
                             "reports success having fetched nothing.")
    parser.add_argument("--limit-expiries", type=int, default=0)
    parser.add_argument("--interval", default="day", help="day, or V3 intraday: 1minute/5minute/15minute")
    parser.add_argument("--no-resume", action="store_true",
                        help="Refetch expiries already on disk. The default resumes, because a "
                             "minute pull is thousands of requests on a token that expires daily.")
    parser.add_argument("--plan", action="store_true",
                        help="Print the request budget and exit. No token, no network.")
    args = parser.parse_args(argv)

    if args.plan:
        # Deliberately token-free: the request budget is the thing worth knowing
        # BEFORE committing an attended session to a fetch that cannot be resumed
        # across a token expiry boundary without care.
        contracts_per_expiry = (2 * args.width + 1) * 2
        expiries = args.limit_expiries or 101
        requests = expiries * (1 + contracts_per_expiry)
        print(json.dumps({
            "interval": args.interval,
            "strike_width": args.width,
            "contracts_per_expiry": contracts_per_expiry,
            "expiries": expiries,
            "requests": requests,
            "estimated_minutes": round(requests / args.rps / 60.0, 1),
            "note": "one chain lookup plus one candle request per contract, at --rps",
        }, indent=2, sort_keys=True))
        return 0

    token = os.environ.get("UPSTOX_ACCESS_TOKEN")
    if not token:
        print(json.dumps({"error": "missing_upstox_access_token"}), file=sys.stderr)
        return 1

    client = Client(access_token=token, rps=args.rps)
    out_dir = args.out_dir or default_out_dir(args.interval)
    report = backfill(client, width=args.width, entry_offset_sessions=args.entry_offset,
                      out_dir=out_dir, interval=args.interval,
                      limit_expiries=args.limit_expiries, resume=not args.no_resume)
    print("\n" + json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
