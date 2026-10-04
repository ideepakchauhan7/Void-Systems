"""Parquet cache and the one point-in-time join every feature goes through.

Every source frame carries `available_at` (tz-aware IST): the moment the value
could first have been known. Features are joined with `asof`, which only ever
looks strictly before the decision time. There is no other join path.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import pandas as pd

from macro_shock import TZ


def cached(path: Path, fetch: Callable[[], pd.DataFrame], refresh: bool = False) -> pd.DataFrame:
    if path.exists() and not refresh:
        return pd.read_parquet(path)
    frame = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path)
    return frame


def at(dates, days: int, hhmm: str) -> pd.DatetimeIndex:
    """`dates` (naive, day resolution) shifted by `days`, at IST wall-clock `hhmm`."""
    h, m = (int(x) for x in hhmm.split(":"))
    idx = pd.DatetimeIndex(pd.to_datetime(dates)).normalize()
    return (idx + pd.Timedelta(days=days, hours=h, minutes=m)).tz_localize(TZ)


def asof(ts: pd.DatetimeIndex, block: pd.DataFrame, max_age: pd.Timedelta | None = None) -> pd.DataFrame:
    """Latest row of `block` with available_at < ts (strict), per ts. Values older
    than `max_age` come back NaN rather than forward-filling a dead series."""
    left = pd.DataFrame({"_ts": pd.DatetimeIndex(ts)}).reset_index(names="_pos")
    right = block.sort_values("available_at").rename(columns={"available_at": "_ts"})
    right = right.dropna(subset=["_ts"])
    right["_ts"] = right["_ts"].astype(left["_ts"].dtype)
    joined = pd.merge_asof(left.sort_values("_ts"), right, on="_ts",
                           allow_exact_matches=False, tolerance=max_age)
    return joined.sort_values("_pos").drop(columns=["_pos", "_ts"]).set_index(pd.DatetimeIndex(ts))
