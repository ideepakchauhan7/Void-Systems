"""Market breadth from the survivorship-free, adjusted NSE panel (pit_panel).

Universe each day: the `top` names by trailing 60-session median turnover, known
before that day, so dead and delisted names count while they traded. Features
use only ratios and returns; the panel's back-adjustment scales every price
before an ex-date by one constant, so none of them sees a future action.

Bhavcopy for a session is out that evening; features are used from 20:00 IST.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from macro_shock import REPO
from macro_shock.data.store import at, cached

PANEL = REPO / "research/data/lake/reference/pit_panel"


def _panel(name: str) -> pd.DataFrame:
    z = np.load(PANEL / f"{name}.npz", allow_pickle=True)
    return pd.DataFrame(z["values"], index=pd.DatetimeIndex(z["index"]), columns=z["columns"])


def compute(top: int = 500) -> pd.DataFrame:
    px, turn = _panel("adjusted_close"), _panel("turnover")
    turn = turn.reindex(index=px.index, columns=px.columns)
    liquid = turn.rolling(60, min_periods=40).median().shift(1)       # known before the day
    rank = liquid.rank(axis=1, ascending=False)
    uni = (rank <= top) & px.notna() & px.shift(1).notna()
    r = np.log(px / px.shift(1)).where(uni)
    n = uni.sum(axis=1).replace(0, np.nan)
    f = pd.DataFrame(index=px.index)
    f["breadth_adv1"] = (r > 0).sum(axis=1) / n
    f["breadth_adv5"] = f["breadth_adv1"].rolling(5).mean()
    for w in (50, 200):
        ma = px.rolling(w, min_periods=int(w * 0.8)).mean()
        f[f"breadth_above{w}"] = ((px > ma) & uni).sum(axis=1) / n
    hi, lo = px.rolling(250, min_periods=200).max(), px.rolling(250, min_periods=200).min()
    f["breadth_hi_lo"] = (((px >= hi) & uni).sum(axis=1) - ((px <= lo) & uni).sum(axis=1)) / n
    f["breadth_dispersion"] = r.quantile(0.75, axis=1) - r.quantile(0.25, axis=1)   # IQR: corrupt prints exist
    f["breadth_med_ret1"] = r.median(axis=1)
    return f[n.notna() & (n >= top * 0.5)]


def features(cfg: dict, refresh: bool = False) -> pd.DataFrame:
    source = PANEL / "adjusted_close.npz"
    path = cfg["runtime"] / "cache" / "breadth.parquet"
    stale = refresh or not path.exists() or path.stat().st_mtime < source.stat().st_mtime
    f = cached(path, compute, stale)
    return f.assign(available_at=at(f.index, 0, "20:00"))
