"""Design B check on 1-minute bars (2022-01 -> 2023-12, the minute lake's names): WHERE does the
open -> close reversal happen, and what is left for an exit before Flattrade's 15:00 intraday square-off?

For every name and day: first bar open (the auction price), closes at 09:15, 09:19, 09:29, 09:59,
11:59 and 14:54, and the day's last bar. Streams one name at a time through load_bars (studies never
read the warehouse). Then splits the open -> X move by this morning's gap decile (gap vs prev close).
"""
import os

import numpy as np
import pandas as pd

from data.research.bar_backtester import DEFAULT_LAKE_ROOT, load_bars

MARKS = ["09:15", "09:19", "09:29", "09:59", "11:59", "14:54"]
CACHE = "runtime/a1_explore_cache/morning_minutes_2022_2023.parquet"
rows = []
names = [] if os.path.exists(CACHE) else sorted(x.replace("NSE_EQ_", "NSE_EQ|", 1) for x in os.listdir(DEFAULT_LAKE_ROOT / "intraday_minutes_1")
               if x.startswith("NSE_EQ_INE"))
for i, k in enumerate(names):
    fr = load_bars([k], lake_root=DEFAULT_LAKE_ROOT, unit="minutes", interval=1, start="2021-12-20", end="2023-12-31")
    if not fr:
        continue
    f = list(fr.values())[0]
    ix = pd.to_datetime(f.index)
    f.index = ix.tz_localize(None) if ix.tz is not None else ix
    f = f[~f.index.duplicated()].sort_index()
    day = f.index.normalize()
    hhmm = f.index.strftime("%H:%M")
    g = f.groupby(day)
    out = pd.DataFrame({"open": g["open"].first(), "last": g["close"].last()})
    for m in MARKS:
        out[m] = f["close"][hhmm == m].groupby(day[hhmm == m]).last()
    out["prev_close"] = out["last"].shift(1)        # last minute close ~ official close (VWAP differs a little)
    out["key"] = k
    rows.append(out)
    if i % 200 == 0:
        print(f"  {i}/{len(names)}", flush=True)
if rows:
    pd.concat(rows).to_parquet(CACHE)
p = pd.read_parquet(CACHE).sort_index()
p = p[p.index >= "2022-01-01"]
p["gap"] = (p["open"] / p["prev_close"] - 1) * 1e4
p = p[p["gap"].abs() < 2000].dropna(subset=["gap"])
for m in MARKS + ["last"]:
    p[f"to_{m}"] = (p[m] / p["open"] - 1) * 1e4
p["decile"] = p.groupby(level=0)["gap"].rank(pct=True).mul(10).clip(upper=9.999).astype(int) + 1
cols = [f"to_{m}" for m in MARKS + ["last"]]
day_mean = p.groupby(level=0)[cols].transform("mean")
ex = p[cols] - day_mean                                  # vs that day's average stock
ex["decile"] = p["decile"]
t = ex.groupby("decile")[cols].mean().round(1)
t.columns = [c.replace("to_", "open->") for c in t.columns]
print(f"\n{p['key'].nunique()} names, {len(p)} name-days. Move from the open, minus that day's average (bps), by gap decile:")
print(t.to_string())
spread = (ex[ex.decile == 1][cols].groupby(level=0).mean() - ex[ex.decile == 10][cols].groupby(level=0).mean())
print("\nlong D1 (biggest gap-down) minus short D10 (biggest gap-up), per day mean (bps) and t:")
for col in cols:
    s = spread[col].dropna()
    print(f"  {col.replace('to_', 'open->'):<14} {s.mean():6.1f}  t {s.mean() / (s.std() / np.sqrt(len(s))):5.1f}")
