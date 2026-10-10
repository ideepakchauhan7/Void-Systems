"""Strategy 2 stress tests on 1-minute bars (2022-01 -> lake end) for the frozen rule's actual picks.

1. exit at 14:54 (before the 15:00 intraday square-off) instead of the official close;
2. upper-circuit risk on shorts: a short whose last 15 minutes trade flat at the day's high, up at least
   1.95% (the smallest NSE band is 2%) -- likely locked at the upper circuit, so it cannot be bought back;
3. impact proxy: our leg (Rs 50k long-short, Rs 1L one-sided) vs the stock's 09:15-minute traded value.
Streams one picked name at a time through load_bars; the picks come from the frozen rule (lake data).
"""
import numpy as np
import pandas as pd

exec(open("research/notebooks/a1_overnight_explore/a1_morning_holdout.py").read().split("def line(")[0])
from data.research.bar_backtester import DEFAULT_LAKE_ROOT, load_bars  # noqa: E402

START = "2022-01-01"
picked = (longs | shorts).loc[START:]
names = sorted(picked.columns[picked.any()])
print(f"picked names {START} -> {LAKE_END}: {len(names)}")
recs = []
for k in names:
    days = picked.index[picked[k]]
    fr = load_bars([k], lake_root=DEFAULT_LAKE_ROOT, unit="minutes", interval=1, start=START, end=LAKE_END)
    if not fr:
        continue
    f = list(fr.values())[0]
    ix = pd.to_datetime(f.index)
    f.index = ix.tz_localize(None) if ix.tz is not None else ix
    f = f[~f.index.duplicated()].sort_index()
    f = f[f.index.normalize().isin(days)]
    if f.empty:
        continue
    day, hhmm = f.index.normalize(), f.index.strftime("%H:%M")
    g = f.groupby(day)
    out = pd.DataFrame({"m_open": g["open"].first(), "m_last": g["close"].last(), "day_high": g["high"].max()})
    out["c1454"] = f["close"][hhmm == "14:54"].groupby(day[hhmm == "14:54"]).last()
    first = f[hhmm == "09:15"]
    out["first_min_value"] = (first["close"] * first["volume"]).groupby(first.index.normalize()).sum()
    tail = f[(hhmm >= "15:00") & (hhmm <= "15:14")]
    tg = tail.groupby(tail.index.normalize())
    out["tail_flat_at_high"] = (tg["high"].max() == tg["low"].min()) & (tg["low"].min() >= out["day_high"].reindex(tg.size().index) - 1e-9)
    out["key"] = k
    recs.append(out)
m = pd.concat(recs)
m.index.name = "date"
m = m.reset_index()
m["side"] = np.where([longs.at[dt, k] for dt, k in zip(m.date, m.key)], 1, -1)
m["daily_ret"] = [Yi.at[dt, k] for dt, k in zip(m.date, m.key)]
m["ret_1454"] = (m["c1454"] / m["m_open"] - 1) * 1e4
m["prev_close"] = [c.shift(1).at[dt, k] for dt, k in zip(m.date, m.key)]
m["up_pct"] = (m["m_last"] / m["prev_close"] - 1) * 100
m = m.dropna(subset=["ret_1454", "daily_ret"])
for lab, sl in (("2022-2023", ("2022-01-01", "2023-12-31")), ("HOLDOUT 2024-26", ("2024-01-01", LAKE_END))):
    s = m[(m.date >= sl[0]) & (m.date <= sl[1])]
    print(f"\n[{lab}] picked stock-days with minute data: {len(s)}")
    for side, nm in ((1, "long"), (-1, "short")):
        x = s[s.side == side]
        print(f"  {nm:<5} gross move (signed): to close {(side * x.daily_ret).mean():6.1f} bps | to 14:54 {(side * x.ret_1454).mean():6.1f} bps")
    ls_close = (s.side * s.daily_ret).mean()
    ls_1454 = (s.side * s.ret_1454).mean()
    print(f"  long-short gross: close {ls_close:6.1f} -> 14:54 {ls_1454:6.1f} bps  (net changes by {ls_1454 - ls_close:+.1f})")
    sh = s[s.side == -1]
    lock = sh[sh.tail_flat_at_high & (sh.up_pct >= 1.95)]
    print(f"  upper-circuit-like shorts: {len(lock)} of {len(sh)} short stock-days ({100 * len(lock) / max(len(sh), 1):.2f}%), "
          f"avg move against us {-lock.ret_1454.mean() if len(lock) else 0:.0f} bps already in the result")
    v = s["first_min_value"].replace(0, np.nan).dropna()
    print(f"  09:15-minute traded value of picks: median Rs {v.median() / 1e5:.1f}L, 10th pct Rs {v.quantile(.1) / 1e5:.2f}L; "
          f"our Rs 50k leg > 10% of it on {100 * (50_000 > 0.1 * v).mean():.0f}% of picks, > 50% on {100 * (50_000 > 0.5 * v).mean():.0f}%")
