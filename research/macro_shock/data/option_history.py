"""Real 1-minute NIFTY option candles for expired contracts (Upstox Plus).

Upstox's expired-instruments API (needs UPSTOX_ACCESS_TOKEN and an Upstox Plus
plan) returns OHLC, volume and open interest per contract, from about 2024-10.
For every expired NIFTY expiry since `start`, this pulls every strike within
`strike_band_pct` of the range NIFTY traded in over the contract's last
`lookback_days`, one parquet per expiry. Resumable at contract level: each
contract is checkpointed as it arrives, and contracts or expiries Upstox has no
data for are marked `.empty` and never requested again. Reuses the repo's
data.research.expired_instruments.Client (401 handling), paced by WindowLimiter to
Upstox's published limits (50/s, 500/min, 2,000/30 min). The token is read
from the environment and never logged.

`price_at()` then gives the real traded price of a contract at a minute, which the
backtest uses in place of the Black-Scholes model wherever both the entry and the
exit bar exist.
"""
from __future__ import annotations

import os
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from data.research.expired_instruments import Client, ExpiredInstrumentsError
from macro_shock import TZ

UNDERLYING = "NSE_INDEX|Nifty 50"


def root(cfg: dict) -> Path:
    return cfg["runtime"] / "raw" / "options_1m"


class WindowLimiter:
    """Upstox's published limits for standard APIs: 50/s, 500/min, 2,000/30 min.
    Bursts as fast as the minute cap allows and stays under both windows, with a
    small margin (450/min, 1,950/30 min). The 30-minute cap is the binding one.
    With `state`, call times (wall clock) persist, so a restarted run counts the
    requests the previous run made in the same window."""

    def __init__(self, limits=((60.0, 450), (1800.0, 1950)), state: Path | None = None):
        self.limits = limits
        self.state = state
        self.calls: list[float] = []
        if state is not None:
            state.parent.mkdir(parents=True, exist_ok=True)
        if state is not None and state.exists():
            self.calls = [float(x) for x in state.read_text().split()]

    def wait(self) -> None:
        while True:
            now = time.time()
            self.calls = [t for t in self.calls if now - t < self.limits[-1][0]]
            waits = [self.calls[-n] + span - now for span, n in self.limits
                     if len([t for t in self.calls if now - t < span]) >= n]
            if not waits:
                self.calls.append(now)
                if self.state is not None:
                    self.state.write_text(" ".join(f"{t:.3f}" for t in self.calls))
                return
            time.sleep(max(min(waits), 0.05))


def _with_backoff(fn, log, what: str, max_wait: float = 600.0):
    """Retry on 429 (60 s doubling to 10 min, forever: skipping loses data).
    401 is raised; any other error is logged and returned as None."""
    delay = 60.0
    while True:
        try:
            return fn()
        except ExpiredInstrumentsError as exc:
            msg = str(exc)
            if "401" in msg:
                raise
            if "429" in msg:
                log(f"{what}: rate limited (429), waiting {delay:.0f} s")
                time.sleep(delay)
                delay = min(delay * 2, max_wait)
                continue
            log(f"{what}: {msg[:160]}")
            return None


def backfill(cfg: dict, nifty: pd.DataFrame, start: str = "2024-10-01", lookback_days: int = 35,
             strike_band_pct: float = 4.0, rps: float = 8.0, log=print) -> None:
    token = os.environ.get("UPSTOX_ACCESS_TOKEN")
    if not token:
        raise SystemExit("UPSTOX_ACCESS_TOKEN is not set (today's token; expired-instruments needs Upstox Plus)")
    client = Client(token, rps=rps)
    limiter = WindowLimiter(state=cfg["runtime"] / "cache" / "upstox_request_times.txt")
    raw_get = client._get

    def paced_get(path, params=None):
        limiter.wait()
        return raw_get(path, params)

    client._get = paced_get
    out = root(cfg)
    out.mkdir(parents=True, exist_ok=True)
    expiries = [e for e in client.expiries(UNDERLYING) if e >= start]
    log(f"{len(expiries)} expired NIFTY expiries since {start}")
    for expiry in expiries:
        path = out / f"expiry={expiry}.parquet"
        empty = out / f"expiry={expiry}.empty"          # Upstox has no bars for this expiry: never ask again
        if path.exists() or empty.exists():
            continue
        first = (pd.Timestamp(expiry) - pd.Timedelta(days=lookback_days)).date()
        window = nifty.loc[str(first):expiry]
        if window.empty:
            continue
        lo = window["low"].min() * (1 - strike_band_pct / 100)
        hi = window["high"].max() * (1 + strike_band_pct / 100)
        payload = _with_backoff(lambda: client._get("/v2/expired-instruments/option/contract",
                                                    {"instrument_key": UNDERLYING, "expiry_date": expiry}),
                                log, f"{expiry} contracts")
        if payload is None:
            continue
        contracts = payload.get("data") or []
        wanted = [c for c in contracts if lo <= float(c.get("strike_price", 0)) <= hi]
        # every contract is checkpointed as it arrives, so an interrupted run
        # (session end, expired token) resumes without re-requesting anything
        parts = out / f"expiry={expiry}.parts"
        parts.mkdir(exist_ok=True)
        for c in wanted:
            name = f"{float(c['strike_price']):g}_{c['instrument_type']}"
            if (parts / f"{name}.parquet").exists() or (parts / f"{name}.empty").exists():
                continue
            bars = _with_backoff(lambda c=c: client.candles(c["instrument_key"], "1minute", str(first), expiry),
                                 log, f"{expiry} {name}")
            if bars is None:
                continue          # non-429 error, logged: not marked, so the next run retries it
            if len(bars):
                bars.assign(strike=float(c["strike_price"]), type=c["instrument_type"],
                            lot_size=int(c.get("lot_size") or 0)).rename_axis("ts").reset_index().to_parquet(
                    parts / f"{name}.parquet")
            else:
                (parts / f"{name}.empty").touch()
        files = sorted(parts.glob("*.parquet"))
        done = len(files) + len(list(parts.glob("*.empty")))
        if done < len(wanted):
            log(f"{expiry}: {done}/{len(wanted)} contracts so far (errors); will resume next run")
            continue
        if files:
            f = pd.concat([pd.read_parquet(x) for x in files], ignore_index=True)
            f["ts"] = f["ts"].dt.tz_localize(TZ)
            f.assign(expiry=pd.Timestamp(expiry)).to_parquet(path)
            log(f"{expiry}: {len(files)}/{len(wanted)} contracts, {len(f):,} bars")
        else:
            empty.touch()
            log(f"{expiry}: no bars for {len(wanted)} contracts (marked empty)")
        for x in parts.iterdir():
            x.unlink()
        parts.rmdir()


@lru_cache(maxsize=64)
def _contract(root_dir: str, expiry: str, strike: float, typ: str) -> pd.DataFrame | None:
    path = Path(root_dir) / f"expiry={expiry}.parquet"
    if not path.exists():
        return None
    f = pd.read_parquet(path, filters=[("strike", "==", strike), ("type", "==", typ)])
    return f.set_index("ts").sort_index()[["open", "high", "low", "close", "volume", "oi"]] if len(f) else None


def contract(cfg: dict, expiry, strike: float, cp: int) -> pd.DataFrame | None:
    """One contract's real minute bars (only that contract is read), or None."""
    return _contract(str(root(cfg)), str(pd.Timestamp(expiry).date()), float(strike), "CE" if cp > 0 else "PE")


def price_at(bars: pd.DataFrame | None, ts: pd.Timestamp, field: str = "open",
             tolerance: pd.Timedelta = pd.Timedelta(minutes=3)) -> float:
    """The contract's real price at the first bar at or after `ts` (within
    `tolerance`), or NaN when the history does not cover it."""
    if bars is None:
        return np.nan
    i = bars.index.searchsorted(ts)
    if i >= len(bars) or bars.index[i] - ts > tolerance:
        return np.nan
    return float(bars[field].iloc[i])


def daily_closes(bars: pd.DataFrame) -> pd.Series:
    """Last traded price of each session (the 15:29 bar or the last one before it)."""
    return bars["close"].groupby(bars.index.tz_convert(TZ).tz_localize(None).normalize()).last()


def coverage(cfg: dict) -> dict:
    files = sorted(root(cfg).glob("expiry=*.parquet"))
    if not files:
        return {"expiries": 0}
    return {"expiries": len(files), "first": files[0].stem.split("=")[1], "last": files[-1].stem.split("=")[1],
            "size_mb": round(sum(f.stat().st_size for f in files) / 1e6, 1)}
