"""NIFTY, India VIX and global market inputs.

NIFTY and India VIX come from the lake (`load_bars`, the repo's candle loader). India VIX was backfilled into the lake on 2026-09-29 with the existing
`intraday_backfill.py --unit days`. Global series come from FRED's public CSV,
which needs no key.
"""
from __future__ import annotations

import io
import json
import urllib.request

import numpy as np
import pandas as pd

from data.research.bar_backtester import DEFAULT_LAKE_ROOT, load_bars
from macro_shock import TZ
from macro_shock.data.store import at, cached

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}"


def _lake(key: str, unit: str) -> pd.DataFrame:
    frame = load_bars([key], lake_root=DEFAULT_LAKE_ROOT, unit=unit, interval=1)[key]
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame[["open", "high", "low", "close"]].astype(float)


def daily(cfg: dict, key: str) -> pd.DataFrame:
    """Session bars indexed by naive session date, Muhurat sessions removed."""
    frame = _lake(key, "days")
    frame.index = frame.index.tz_localize(None).normalize()
    return frame.drop(pd.to_datetime(cfg["market"]["muhurat"]), errors="ignore")


def minute(cfg: dict, key: str) -> pd.DataFrame:
    """1-minute bars, tz-aware IST, 2022-01 onward. Each bar is labelled by its
    start: its open is tradable at the label, its close one minute later."""
    frame = _lake(key, "minutes")
    return frame[~frame.index.normalize().tz_localize(None).isin(pd.to_datetime(cfg["market"]["muhurat"]))]


def intraday_today(cfg: dict, key: str) -> pd.DataFrame:
    """Live: today's 1-minute candles from Upstox's public endpoint (no token)."""
    url = cfg["market"]["intraday_url"].format(key=urllib.request.quote(key, safe=""))
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 macro-shock"})
    candles = json.load(urllib.request.urlopen(req, timeout=20))["data"]["candles"]
    frame = pd.DataFrame(candles, columns=["ts", "open", "high", "low", "close", "volume", "oi"])
    frame.index = pd.to_datetime(frame.pop("ts")).dt.tz_convert(TZ)
    return frame[["open", "high", "low", "close"]].astype(float).sort_index()


def fred(series_id: str) -> pd.Series:
    text = urllib.request.urlopen(FRED_CSV.format(id=series_id), timeout=60).read().decode()
    frame = pd.read_csv(io.StringIO(text))
    s = pd.to_numeric(frame.iloc[:, 1], errors="coerce")
    s.index = pd.to_datetime(frame.iloc[:, 0])
    return s.dropna().rename(series_id)


def global_levels(cfg: dict, refresh: bool = False) -> dict[str, pd.DataFrame]:
    """name -> frame(value, available_at), one row per observation."""
    out = {}
    for sid, spec in cfg["global_series"].items():
        s = cached(cfg["runtime"] / "cache" / "fred" / f"{sid}.parquet",
                   lambda sid=sid: fred(sid).to_frame("value"), refresh)["value"]
        days, hhmm = spec["avail"]
        out[spec["name"]] = pd.DataFrame({"value": s.values, "available_at": at(s.index, days, hhmm)}, index=s.index)
    return out


def changes(levels: pd.DataFrame, kind: str) -> pd.DataFrame:
    """1- and 5-observation changes: log returns for prices, differences for rates and levels."""
    v = levels["value"]
    diff = np.log(v.where(v > 0)).diff if kind == "price" else v.diff  # WTI printed -37 on 2020-04-20
    return levels.assign(chg1=diff(1), chg5=diff(5))
