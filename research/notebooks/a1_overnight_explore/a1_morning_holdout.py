"""Strategy 2 (design B, morning auction): the ONE run on the sealed holdout 2024-01-01 -> lake end.

Applies the rule frozen in FREEZE_DRAFT.md ("Strategy 2 ... frozen 2026-10-10") exactly; factor list
and signs are the BUILD (2016-2020) choice recorded there. Nothing here may be tuned after this run.
"""
import numpy as np
import pandas as pd

from a1_data import load
from data.research.india_costs import InstrumentClass, round_trip_bps

LAKE_END = "2026-08-31"
CHECK, HOLD = slice("2021-01-01", "2023-12-31"), slice("2024-01-01", LAKE_END)
K, BOOK, TICK, IMPACT_SIDE = 10, 1_000_000.0, 0.05, 2.0
FACTORS = {"gap_this_morning": -1, "gap_vs_market_gap": -1, "yesterday_close_in_range": 1, "trail_intraday_12m": 1,
           "trail_gap_12m": -1, "ret_5d_to_yday": -1, "price_raw": 1, "turnover_126d": 1, "volume_yday_vs_126d": -1}
tstat = lambda x: x.mean() / (x.std() / np.sqrt(len(x)))

import os
SOURCE = os.environ.get("A1_SOURCE", "lake")      # "pit": survivorship-free bhavcopy panels (a1_pit.py)
if SOURCE == "pit":
    from a1_pit import load_pit
    d = load_pit("2026-10-09")
else:
    d = load(end_date=LAKE_END)
print(f"price source: {SOURCE}")
c, o, h, l, v, elig, gap = (d[k] for k in ("c", "o", "h", "l", "v", "elig", "gap"))
px = d["rawpx"].fillna(c)
el = elig.shift(1, fill_value=False)
Yi = ((c / o - 1) * 1e4).where(el)
if "eq_today" in d:                               # BE/BZ (trade-for-trade) days cannot be traded intraday
    Yi = Yi.where(d["eq_today"])
g_on = gap.where(el)
intr = (c / o - 1) * 1e4
feats = {
    "gap_this_morning": g_on,
    "gap_vs_market_gap": g_on.sub(g_on.mean(axis=1), axis=0),
    "yesterday_close_in_range": ((c - l) / (h - l)).where(h > l).shift(1),
    "trail_intraday_12m": intr.where(el).rolling(252, min_periods=200).mean().shift(1),
    "trail_gap_12m": g_on.rolling(252, min_periods=200).mean().shift(1),
    "ret_5d_to_yday": (c / c.shift(5) - 1).shift(1) * 1e4,
    "price_raw": px.shift(1),
    "turnover_126d": np.log((c * v).rolling(126, min_periods=60).median()).shift(1),
    "volume_yday_vs_126d": np.log(v / v.rolling(126, min_periods=60).median().shift(1)).shift(1),
}
ranks = np.stack([(feats[k].where(el).rank(axis=1, pct=True) * s).to_numpy() for k, s in FACTORS.items()])
with np.errstate(all="ignore"):
    score = pd.DataFrame(np.nanmean(ranks, axis=0), index=c.index, columns=c.columns)
score = score.where(np.isfinite(ranks).sum(axis=0) >= len(FACTORS) - 2)
valid = Yi.notna()
tick = TICK / px * 1e4
r = score.where(valid)
longs = r.rank(axis=1, ascending=False, method="first") <= K
shorts = r.rank(axis=1, ascending=True, method="first") <= K
st100 = round_trip_bps(BOOK / K, InstrumentClass.EQUITY_INTRADAY)
st50 = round_trip_bps(BOOK / (2 * K), InstrumentClass.EQUITY_INTRADAY)
zerodha = lambda leg: 2 * min(20.0, 0.0003 * leg) * 1.18 / leg * 1e4      # intraday brokerage + GST, per round trip
lo_net = (Yi - 0.5 * tick - 2 * IMPACT_SIDE).where(longs).mean(axis=1) - st100
sh_net = (-Yi - 0.5 * tick - 2 * IMPACT_SIDE).where(shorts).mean(axis=1) - st100
ls_net = ((Yi - 0.5 * tick - 2 * IMPACT_SIDE).where(longs).sum(axis=1)
          + (-Yi - 0.5 * tick - 2 * IMPACT_SIDE).where(shorts).sum(axis=1)) / (longs | shorts).sum(axis=1) - st50


def line(label, s, sl, zer):
    s = s.loc[sl].dropna()
    eq = (s / 1e4 * BOOK).cumsum()
    return (f"{label:<12} days {len(s):4d}  net {s.mean():6.1f} bps (t {tstat(s):5.2f})  Rs/yr {s.mean() * 252 * BOOK / 1e9:5.2f}L  "
            f"maxDD {100 * (eq - eq.cummax()).min() / BOOK:5.1f}%  | at Zerodha brokerage: net {s.mean() - zer:6.1f}")


for title, sl in (("sanity: CHECK 2021-2023 (must match exploration: L/S ~28.7, long ~8.6, short ~37)", CHECK),
                  ("=== HOLDOUT 2024-01 -> 2026-08 (opened once, 2026-10-10) ===", HOLD)):
    print("\n" + title)
    print("  " + line("long-short", ls_net, sl, zerodha(BOOK / (2 * K))))
    print("  " + line("long-only", lo_net, sl, zerodha(BOOK / K)))
    print("  " + line("short-only", sh_net, sl, zerodha(BOOK / K)))
print("\nholdout by year (net bps per leg-day; Rs/yr):")
for y in ("2024", "2025", "2026"):
    sl = slice(f"{y}-01-01", f"{y}-12-31")
    print(f"  {y}: " + " | ".join(f"{n} {s.loc[sl].mean():6.1f} (t {tstat(s.loc[sl].dropna()):4.1f}) Rs {s.loc[sl].mean() * 252 * BOOK / 1e9:5.2f}L"
                                  for n, s in (("L/S", ls_net), ("long", lo_net), ("short", sh_net))))
hl = ls_net.loc[HOLD].dropna()
h24, h2526 = ls_net.loc["2024"].mean(), ls_net.loc["2025-01-01":LAKE_END].mean()
print("\nagainst the prediction:")
print(f"  PRIMARY long-short +5..+20 bps, t >= 2: {'YES' if 5 <= hl.mean() <= 20 and tstat(hl) >= 2 else 'NO'} ({hl.mean():.1f}, t {tstat(hl):.2f})")
print(f"  2025-26 weaker than 2024: {'YES' if h2526 < h24 else 'NO'} ({h24:.1f} -> {h2526:.1f})")
print(f"  long-only -5..+8: {lo_net.loc[HOLD].mean():.1f} | short-only +15..+35: {sh_net.loc[HOLD].mean():.1f}")
print(f"  FAIL condition (PRIMARY < 10 or t < 2): {'FAILED -> drop, do not tune' if hl.mean() < 10 or tstat(hl) < 2 else 'not triggered -> passes the screen'}")
