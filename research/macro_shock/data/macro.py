"""Macro releases: the printed value, when it was known, and how far it surprised.

FRED dates an observation by its reference period, not its release, and serves
the latest revision. Used naively that is two lookaheads at once. So:

* with FRED_API_KEY set, each observation is its FIRST release, available on the
  date ALFRED says it was released (output_type=4, realtime_start);
* without it, the latest vintage is used and made available `lag_days` after the
  end of the reference period, a conservative release date. The revision
  lookahead remains and every row says `pit=False`.

No consensus-forecast feed exists here, so a surprise is the print minus the mean
of the previous `expectation_obs` prints, scaled by the std of past surprises.
Swap in consensus (or a Cleveland/Atlanta Fed nowcast) at `surprise()` when one is
available.
"""
from __future__ import annotations

import json
import os
import urllib.request

import numpy as np
import pandas as pd

from macro_shock.data import mospi
from macro_shock.data.market import fred
from macro_shock.data.store import at, cached

ALFRED = ("https://api.stlouisfed.org/fred/series/observations?series_id={id}&api_key={key}"
          "&file_type=json&output_type=4&realtime_start=1776-07-04&realtime_end=9999-12-31")
# ALFRED stamps observations older than its vintage tracking with the date tracking
# began, sometimes years late; a "release" this long after the period ended is that
# artefact, so those rows fall back to the conservative lag rule (pit=False).
MAX_RELEASE_LAG = pd.Timedelta(days=100)


def first_release(series_id: str, key: str) -> pd.DataFrame:
    obs = json.load(urllib.request.urlopen(ALFRED.format(id=series_id, key=key), timeout=60))["observations"]
    frame = pd.DataFrame(obs)
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame.index = pd.to_datetime(frame["date"])
    return frame.assign(release=pd.to_datetime(frame["realtime_start"]))[["value", "release"]].dropna()


def period_end(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    step = pd.Series(index).diff().dt.days.median()
    if step > 80:
        return index + pd.offsets.QuarterEnd(0)
    if step > 20:
        return index + pd.offsets.MonthEnd(0)
    return index  # weekly series are dated by the week's last day


def transform(v: pd.Series, how: str) -> pd.Series:
    step = pd.Series(v.index).diff().dt.days.median()
    per_year = 4 if step > 80 else 12 if step > 20 else 52
    if how == "yoy":
        return v.pct_change(per_year, fill_method=None) * 100
    if how == "qoq":
        return ((v / v.shift(1)) ** 4 - 1) * 100
    if how == "diff":
        return v.diff()
    return v


def surprise(x: pd.Series, cfg: dict) -> pd.Series:
    s = x - x.shift(1).rolling(cfg["surprise"]["expectation_obs"]).mean()
    scale = s.shift(1).rolling(cfg["surprise"]["scale_obs"], min_periods=12).std()
    return s / scale


def releases(cfg: dict, refresh: bool = False) -> dict[str, pd.DataFrame]:
    """name -> frame(val, z, available_at, pit) indexed by reference period."""
    key = os.environ.get("FRED_API_KEY", "")
    out = {}
    for sid, spec in cfg["macro_series"].items():
        path = cfg["runtime"] / "cache" / ("alfred" if key else "fred") / f"{sid}.parquet"
        if spec.get("source") == "mospi":   # latest estimates, no vintages: conservative lag, pit=False
            mpath = cfg["runtime"] / "cache" / "mospi" / f"{sid}.parquet"
            prior = pd.read_parquet(mpath) if mpath.exists() else None
            raw = cached(mpath, lambda spec=spec, prior=prior: mospi.series(spec["series"], prior), refresh)
            avail = at(period_end(raw.index), spec["lag_days"], spec["time"])
            pit = np.zeros(len(raw), bool)
        elif key:
            raw = cached(path, lambda sid=sid: first_release(sid, key), refresh)
            ends = period_end(raw.index)
            pit = (raw["release"] - ends).to_numpy() <= MAX_RELEASE_LAG
            avail = pd.DatetimeIndex(np.where(pit, at(raw["release"], 0, spec["time"]),
                                              at(ends, spec["lag_days"], spec["time"])))
        else:
            raw = cached(path, lambda sid=sid: fred(sid).to_frame("value"), refresh)
            avail = at(period_end(raw.index), spec["lag_days"], spec["time"])
            pit = np.zeros(len(raw), bool)
        val = transform(raw["value"], spec["transform"])
        out[spec["name"]] = pd.DataFrame({"val": val, "z": surprise(val, cfg), "available_at": avail,
                                          "pit": pit}, index=raw.index).dropna(subset=["val"])
    return out


def release_events(cfg: dict, rel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Every scheduled print is an event, including the dull ones: a calendar is
    outcome-blind, which is the point. Severity is floor(|z|), capped at 3."""
    rows = []
    for spec in cfg["macro_series"].values():
        f = rel[spec["name"]].dropna(subset=["z"])
        for _, r in f.iterrows():
            z = float(r["z"])
            big = abs(z) >= 1.0
            rows.append({"ts": r["available_at"], "theme": "macro_policy",
                         "sub_theme": (spec["hot"] if z > 0 else spec["cold"]) if big else f"{spec['name']}_inline",
                         "severity": int(min(3, np.floor(abs(z)))), "direction": int(np.sign(z) * spec["equity_sign"]),
                         "region": spec["name"].split("_")[0], "value": z, "source": "calendar",
                         "description": f"{spec['name']} {r['val']:.2f} (surprise z={z:+.1f}, pit={r['pit']})"})
    return pd.DataFrame(rows)


def feature_blocks(rel: dict[str, pd.DataFrame]) -> list[pd.DataFrame]:
    return [pd.DataFrame({f"{name}_val": f["val"], f"{name}_z": f["z"], "available_at": f["available_at"]})
            for name, f in rel.items()]
