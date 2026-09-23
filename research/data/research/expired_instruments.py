#!/usr/bin/env python3
"""Upstox expired-instruments client and futures backfill.

Expired derivative contracts are the one dataset the desk repeatedly found it
could not buy. They ARE available on the Upstox Plus plan, and the measured
extent is what matters:

    NIFTY 50 expiries: 101, 2024-10-03 .. 2026-09-01     ~23 months
    NIFTY Bank:         29, 2024-10-01 .. 2026-08-25
    RELIANCE:           23, 2024-10-31 .. 2026-08-25

That is 23 months, not years, and it decides what this unblocks. A strategy
trading every session gets ~480 sessions and ~240 in the walk-forward test
window, comfortably past MIN_OBSERVATIONS. A strategy holding for days or weeks
gets a few dozen round trips and cannot clear it at all -- so A6, A9 and A10
stay blocked no matter how good they might be, and A1's index cells become
testable on real prices instead of an index proxy.

TWO API DETAILS THAT COST TIME

The documented interval for daily candles is `days`; the API wants `day` and
returns 400 for the plural. And the endpoint sits behind Cloudflare, which
rejects urllib's default user agent with a 1010 before the request ever reaches
Upstox -- a failure that looks exactly like an auth problem and is not.

The access token expires daily. Historical candles on the public v3 endpoint do
NOT need one, which is why the equity backfill worked with a stale token; every
expired-instruments call does.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.futures_series import (  # noqa: E402
    DEFAULT_ROLL_BUFFER_SESSIONS,
    ContractBars,
    continuous_minute_series,
    continuous_series,
    naive_splice_bias_bps,
    roll_diagnostics,
)

BASE_URL = "https://api.upstox.com"
# Cloudflare rejects urllib's default agent with error 1010 before Upstox sees
# the request, which surfaces as a 403 that looks like an auth failure.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

DEFAULT_UNDERLYINGS = (
    "NSE_INDEX|Nifty 50",
    "NSE_INDEX|Nifty Bank",
    "NSE_INDEX|Nifty Fin Service",
    "NSE_INDEX|NIFTY MID SELECT",
)


MAX_MINUTE_REQUEST_DAYS = 60
# Minute pulls cover one monthly contract's held window plus the prior month's
# overlap, which supplies the previous bar the first held return is measured from.
MINUTE_LOOKBACK_DAYS = 50
FUTURES_MINUTE_ROOT = Path("research/data/lake/normalized/futures")
DEFAULT_REPORT = Path("research/data/universe/futures_series.json")


class ExpiredInstrumentsError(RuntimeError):
    pass


def is_daily_interval(interval: str) -> bool:
    """True for the daily/weekly/monthly intervals that carry one bar per session.

    Anything else is intraday and its timestamps must survive intact. This is a
    whitelist rather than a `"minute" in interval` test so an unrecognised interval
    is treated as intraday: keeping too much resolution is recoverable, and
    silently flattening a minute series to daily is not.
    """
    return interval.lower() in {"day", "week", "month"}


@dataclass
class Client:
    access_token: str
    rps: float = 1.0
    timeout: float = 60.0
    _last_call: float = 0.0

    def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        wait = (1.0 / self.rps) - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

        url = BASE_URL + path + ("?" + urllib.parse.urlencode(params) if params else "")
        request = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        })
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            body = {}
            try:
                body = json.loads(error.read().decode())
            except Exception:
                pass
            if error.code == 401:
                raise ExpiredInstrumentsError(
                    "401 from Upstox: the access token is expired or not a live-mode token. "
                    "Public v3 historical candles do not need one, but every expired-instruments "
                    "call does."
                ) from error
            message = ""
            if isinstance(body, dict) and body.get("errors"):
                message = body["errors"][0].get("message", "")
            raise ExpiredInstrumentsError(f"HTTP {error.code} on {path}: {message}") from error

    def expiries(self, instrument_key: str) -> list[str]:
        payload = self._get("/v2/expired-instruments/expiries", {"instrument_key": instrument_key})
        return sorted(payload.get("data") or [])

    def future_contract(self, instrument_key: str, expiry: str) -> dict[str, Any] | None:
        try:
            payload = self._get("/v2/expired-instruments/future/contract",
                                {"instrument_key": instrument_key, "expiry_date": expiry})
        except ExpiredInstrumentsError:
            return None
        rows = payload.get("data") or []
        return rows[0] if rows else None

    def candles(self, expired_key: str, interval: str, from_date: str, to_date: str) -> pd.DataFrame:
        """Daily or intraday candles for one expired contract.

        `interval` is `day`, not `days` -- the documented plural returns 400.
        Intraday intervals are V3-style: `1minute`, `5minute`, `15minute`.
        """
        encoded = urllib.parse.quote(expired_key, safe="")
        payload = self._get(
            f"/v2/expired-instruments/historical-candle/{encoded}/{interval}/{to_date}/{from_date}")
        rows = (payload.get("data") or {}).get("candles") or []
        if not rows:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "oi"])
        frame = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "oi"])
        stamps = pd.to_datetime(frame["ts"], format="ISO8601").dt.tz_localize(None)
        # `.normalize()` here was a silent minute-data destroyer: it truncated every
        # timestamp to midnight, and the dedupe below then kept ONE bar per session
        # and discarded the other 374. A minute request would have returned a daily
        # series with no error anywhere. Normalise only for daily intervals, where
        # one bar per session is the invariant the daily equity lake needs -- without
        # it `bars.loc[date]` returns a frame rather than a row and every downstream
        # scalar conversion fails, which is how that surfaced on real data.
        frame["ts"] = stamps.dt.normalize() if is_daily_interval(interval) else stamps
        frame = (
            frame.set_index("ts")[["open", "high", "low", "close", "volume", "oi"]]
            .astype(float).sort_index()
        )
        return frame[~frame.index.duplicated(keep="first")]


def collect_contracts(
    client: Client,
    underlying: str,
    *,
    interval: str = "day",
    lookback_days: int = 200,
) -> list[ContractBars]:
    """Every expired FUTURES contract for one underlying, with its bars.

    Most expiries on an index are weekly OPTION expiries with no future, so the
    contract lookup simply returns nothing for them and they are skipped.
    """
    contracts: list[ContractBars] = []
    for expiry in client.expiries(underlying):
        contract = client.future_contract(underlying, expiry)
        if not contract:
            continue
        expiry_ts = pd.Timestamp(expiry)
        start = expiry_ts - pd.Timedelta(days=lookback_days)
        try:
            if is_daily_interval(interval):
                bars = client.candles(contract["instrument_key"], interval,
                                      start.strftime("%Y-%m-%d"), expiry)
            else:
                # A 60-day 1minute window was measured to return in full (15,750
                # bars, no truncation); chunk anything wider rather than trust it.
                pieces = []
                chunk_start = start
                while chunk_start <= expiry_ts:
                    chunk_end = min(chunk_start + pd.Timedelta(days=MAX_MINUTE_REQUEST_DAYS), expiry_ts)
                    pieces.append(client.candles(contract["instrument_key"], interval,
                                                 chunk_start.strftime("%Y-%m-%d"),
                                                 chunk_end.strftime("%Y-%m-%d")))
                    chunk_start = chunk_end + pd.Timedelta(days=1)
                bars = pd.concat([p for p in pieces if not p.empty]) if any(
                    not p.empty for p in pieces) else pieces[0]
                bars = bars[~bars.index.duplicated(keep="first")].sort_index()
        except ExpiredInstrumentsError:
            continue
        if bars.empty:
            continue
        contracts.append(ContractBars(
            instrument_key=contract["instrument_key"], expiry=expiry_ts, bars=bars))
    return contracts


def safe_name(underlying: str) -> str:
    return "NSE_FUT_" + underlying.split("|", 1)[-1].replace(" ", "_")


def write_series(series: pd.DataFrame, name: str, lake_root: Path, unit: str = "days") -> Path:
    """Write the continuous series into the lake in the same JSONL shape the rest
    of the pipeline reads, so `load_bars` picks it up with no special case."""
    directory = lake_root / f"intraday_{unit}_1" / name / "date=continuous"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "continuous.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for timestamp, row in series.iterrows():
            handle.write(json.dumps({
                "instrument_key": name,
                "unit": unit,
                "interval": 1,
                "ts": pd.Timestamp(timestamp).tz_localize("Asia/Kolkata").isoformat(),
                "open": row["open"], "high": row["high"],
                "low": row["low"], "close": row["close"],
                "volume": row["volume"],
                "oi": float(row.get("oi", 0.0)),
                "oi_change": float(row.get("oi_change", 0.0)),
                "roll": bool(row.get("roll", False)),
            }) + "\n")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--underlying", action="append", default=None)
    parser.add_argument("--interval", default="day")
    parser.add_argument("--roll-buffer", type=int, default=DEFAULT_ROLL_BUFFER_SESSIONS)
    parser.add_argument("--rps", type=float, default=1.0)
    parser.add_argument("--lake-root", type=Path, default=Path("research/data/lake/normalized/market_data"))
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--dry-run", action="store_true", help="List expiries only; no candle fetch.")
    args = parser.parse_args(argv)

    token = os.environ.get("UPSTOX_ACCESS_TOKEN")
    if not token:
        print(json.dumps({"error": "missing_upstox_access_token"}), file=sys.stderr)
        return 1

    client = Client(access_token=token, rps=args.rps)
    underlyings = tuple(args.underlying) if args.underlying else DEFAULT_UNDERLYINGS
    report: dict[str, Any] = {}

    for underlying in underlyings:
        try:
            expiries = client.expiries(underlying)
        except ExpiredInstrumentsError as error:
            print(f"{underlying}: {error}", file=sys.stderr)
            return 2
        print(f"{underlying}: {len(expiries)} expiries "
              f"{expiries[0] if expiries else '-'} .. {expiries[-1] if expiries else '-'}")
        if args.dry_run:
            continue

        daily = is_daily_interval(args.interval)
        contracts = collect_contracts(
            client, underlying, interval=args.interval,
            lookback_days=200 if daily else MINUTE_LOOKBACK_DAYS)
        series = (continuous_series(contracts, roll_buffer_sessions=args.roll_buffer) if daily
                  else continuous_minute_series(contracts, roll_buffer_sessions=args.roll_buffer))
        if series.empty:
            print("   no futures contracts resolved; skipped")
            continue

        name = safe_name(underlying)
        # Minute futures stay outside market_data/: the historical gate judges bars
        # against 09:15-15:30 and would read every post-2026-08-03 F&O session
        # (which runs to 15:39) as corrupt.
        path = (write_series(series, name, args.lake_root) if daily
                else write_series(series, name, FUTURES_MINUTE_ROOT, unit="minutes"))
        diagnostics = roll_diagnostics(contracts, series)
        if daily:
            diagnostics["naive_splice_bias_bps_per_roll"] = round(
                naive_splice_bias_bps(contracts, args.roll_buffer), 2)
        else:
            diagnostics["bars"] = diagnostics.pop("sessions")
            diagnostics["sessions"] = int(pd.DatetimeIndex(series.index).normalize().nunique())
            diagnostics["naive_splice_bias_bps_per_roll"] = None
        report[name] = diagnostics
        bias = diagnostics["naive_splice_bias_bps_per_roll"]
        print(f"   {diagnostics['contracts']} contracts -> {diagnostics['sessions']} sessions, "
              f"{diagnostics['rolls']} rolls"
              + (f", naive splice would invent {bias:+.2f} bps/roll" if bias is not None else ""))
        print(f"   wrote {path}")

    if report and not args.dry_run:
        if not is_daily_interval(args.interval) and args.out == DEFAULT_REPORT:
            args.out = args.out.with_name(f"futures_series_{args.interval}.json")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
