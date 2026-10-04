"""Multi-horizon targets.

For each decision row with an entry (time, price, session):

* session horizons (d1..d126): exit at the open h sessions after the entry
  session, so every holding is open-to-open and tradable;
* minute horizons (m1..h3): exit at the open of the bar h minutes after the entry
  bar, clipped to that session's last close (`clip_<h>` marks it). Minute bars
  exist from 2022-01 only; earlier rows have no minute labels.

ret = log(exit / entry). The bucket compares ret with the NIFTY 60-session daily
vol known at the decision, scaled to the horizon (sqrt of sessions, or of
minutes / 375). t1 is the exit time, which purged cross-validation needs.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from macro_shock import TZ
from macro_shock.data.store import at

MINUTES_PER_SESSION = 375.0


def sigma_scale(spec: dict) -> float:
    return np.sqrt(spec["sessions"]) if "sessions" in spec else np.sqrt(spec["minutes"] / MINUTES_PER_SESSION)


def make(cfg: dict, src: dict, rows: pd.DataFrame, rv60: pd.Series) -> pd.DataFrame:
    sessions = src["nifty"].index
    opens = src["nifty"]["open"].to_numpy()
    m = src["minute"]
    m_day = m.index.tz_localize(None).normalize()
    entry_px = rows["entry_px"].to_numpy(float)
    s_idx = sessions.get_indexer(pd.DatetimeIndex(rows["entry_session"]))
    # entry bar: the bar at the entry time (intraday), or that session's first bar (open)
    k = m.index.searchsorted(pd.DatetimeIndex(rows["entry_ts"]).tz_convert(TZ), "left")
    k_ok = (k < len(m)) & (m_day[np.clip(k, 0, len(m) - 1)] == pd.DatetimeIndex(rows["entry_session"]))
    last_bar = pd.Series(np.arange(len(m)), index=m_day).groupby(level=0).max()
    day_last = last_bar.reindex(pd.DatetimeIndex(rows["entry_session"])).to_numpy()
    edges = cfg["buckets"]["edges_sigma"]
    out = {}
    for h, spec in cfg["horizons"].items():
        if "sessions" in spec:
            j = s_idx + spec["sessions"]
            ok = (s_idx >= 0) & (j < len(sessions))
            exit_px = np.where(ok, opens[np.clip(j, 0, len(sessions) - 1)], np.nan)
            t1 = pd.Series(at(sessions[np.clip(j, 0, len(sessions) - 1)], 0, "09:15")).where(ok)
            clip = np.zeros(len(rows), bool)
        else:
            j = k + spec["minutes"]
            ok = k_ok & ~np.isnan(day_last)
            clip = ok & (j > np.nan_to_num(day_last, nan=-1))
            jj = np.clip(np.where(clip, np.nan_to_num(day_last, nan=0), j), 0, len(m) - 1).astype(int)
            exit_px = np.where(ok, np.where(clip, m["close"].to_numpy()[jj], m["open"].to_numpy()[jj]), np.nan)
            t1 = pd.Series(m.index[jj] + pd.to_timedelta(clip.astype(int), unit="min")).where(ok)
        ret = np.log(exit_px / entry_px)
        z = ret / (rv60.to_numpy() * sigma_scale(spec))
        out[f"ret_{h}"] = ret
        out[f"z_{h}"] = z
        out[f"y_{h}"] = np.where(np.isfinite(z), np.digitize(z, edges), np.nan)
        out[f"abs_{h}"] = np.abs(ret)
        out[f"t1_{h}"] = t1.to_numpy()
        out[f"clip_{h}"] = clip
    return pd.DataFrame(out, index=rows.index)


def effective_obs(t0: pd.Series, t1: pd.Series) -> int:
    """Greedy count of non-overlapping label windows: the honest sample size
    for a horizon whose labels overlap."""
    n, end = 0, None
    for a, b in sorted(zip(pd.to_datetime(t0), pd.to_datetime(t1))):
        if pd.isna(b):
            continue
        if end is None or a >= end:
            n, end = n + 1, b
    return n
