"""A1 overnight exploration: do macro moves known at the Indian close predict the basket's gap tonight?

FRED series are US/London closes that print after India's 15:30 close, so for the night that
starts at Indian close d only FRED dates strictly BEFORE d are used (no lookahead). Same
BUILD (2016-2020) / CHECK (2021-2023) split as a1_model.py. Night-level tests only.
"""
import numpy as np
import pandas as pd

from a1_data import load

BUILD, CHECK = slice("2016-01-01", "2020-12-31"), slice("2021-01-01", "2023-12-31")
FRED = "research/data/lake/reference/fred/fred_{}.csv"

d = load()
gap, elig = d["gap"], d["elig"]
Y = gap.where(elig.shift(1, fill_value=False)).shift(-1)       # row d: night starting at the close of d
basket = Y.where(elig).mean(axis=1).dropna()


def fred(series: str) -> pd.Series:
    s = pd.read_csv(FRED.format(series))
    s.columns = ["date", "value"]
    s["date"] = pd.to_datetime(s["date"])
    return pd.to_numeric(s.set_index("date")["value"], errors="coerce").dropna()


def known_before(s: pd.Series, dates: pd.DatetimeIndex) -> pd.Series:
    """Latest value dated strictly before each Indian session date."""
    pos = s.index.searchsorted(dates, side="left") - 1
    out = pd.Series(np.where(pos >= 0, s.to_numpy()[np.clip(pos, 0, None)], np.nan), index=dates)
    return out


night = {}
for name, series, kind in (("S&P 500 last US day %", "SP500", "pct"), ("Brent last day %", "DCOILBRENTEU", "pct"),
                           ("USD/INR last day %", "DEXINUS", "pct"), ("US 10y last day chg bp", "DGS10", "diff")):
    s = fred(series)
    chg = s.pct_change() * 100 if kind == "pct" else s.diff() * 100
    night[name] = known_before(chg.dropna(), basket.index)
    chg5 = (s / s.shift(5) - 1) * 100 if kind == "pct" else (s - s.shift(5)) * 100
    night[name.replace("last day", "5 days")] = known_before(chg5.dropna(), basket.index)

print("night-level macro factors vs the basket's gap tonight (bps): correlation and tercile means")
for k, x in night.items():
    for lab, sl in (("build", BUILD), ("check", CHECK)):
        xs, ys = x.loc[sl], basket.loc[sl]
        m = xs.notna() & ys.notna()
        xs, ys = xs[m], ys[m]
        tq = pd.qcut(xs.rank(method="first"), 3, labels=["low", "mid", "high"])
        desc = "  ".join(f"{q}:{ys[tq == q].mean():5.1f}" for q in ["low", "mid", "high"])
        print(f"  {k:<26}{lab:<6} n {len(xs):4d} corr {xs.corr(ys):6.3f}   {desc}")
