"""A1 overnight stock selection: the ONE run on the sealed holdout (2024-01-01 -> lake end).

Applies the frozen cell in FREEZE_DRAFT.md exactly (approved by Deepak Chauhan, Head of Trading,
2026-10-09; rule unchanged by the 2026-10-10 announcements test). Every parameter is taken from
BUILD (2016-2020) only: factor signs (recorded), score calibration, weak-day threshold; the
night-before-results uplift is the recorded 16.2 bps. Nothing here may be tuned after this run.

    PYTHONPATH=research:research/notebooks/a1_overnight_explore .venv/bin/python \
        research/notebooks/a1_overnight_explore/a1_holdout.py
"""
import numpy as np
import pandas as pd

from a1_data import load
from a1_events import board_meeting_flags
from data.research.india_costs import InstrumentClass, round_trip_bps

LAKE_END = "2026-08-31"
BUILD, CHECK, HOLD = slice("2016-01-01", "2020-12-31"), slice("2021-01-01", "2023-12-31"), slice("2024-01-01", LAKE_END)
K, BOOK, TICK, IMPACT_SIDE, TAX, EVE_UPLIFT = 10, 1_000_000.0, 0.05, 2.0, 0.36, 16.2
FACTORS = {"trail_gap_12m": 1, "trail_gap_std_12m": 1, "gap_today": 1, "intraday_today": -1, "ret_5d": -1,
           "ret_21d": -1, "close_in_day_range": -1, "price_raw": -1, "turnover_126d": -1, "volume_today_vs_126d": 1}

d = load(end_date=LAKE_END)
c, o, h, l, v, elig, gap = (d[k] for k in ("c", "o", "h", "l", "v", "elig", "gap"))
px = d["rawpx"].fillna(c)
g = gap.where(elig.shift(1, fill_value=False))
Y = g.shift(-1)                                            # row d: the night that starts at the close of d
valid = Y.notna()
div_bps = (d["div_rs"] / d["rawpx"] * 1e4).where(d["rawpx"].notna(), 0.0).fillna(0.0)
feats = {
    "trail_gap_12m": g.rolling(252, min_periods=200).mean(),
    "trail_gap_std_12m": g.rolling(252, min_periods=200).std(),
    "gap_today": gap,
    "intraday_today": (c / o - 1) * 1e4,
    "ret_5d": (c / c.shift(5) - 1) * 1e4,
    "ret_21d": (c / c.shift(21) - 1) * 1e4,
    "close_in_day_range": ((c - l) / (h - l)).where(h > l),
    "price_raw": px,
    "turnover_126d": np.log((c * v).rolling(126, min_periods=60).median()),
    "volume_today_vs_126d": np.log(v / v.rolling(126, min_periods=60).median().shift(1)),
}
# The score must not depend on whether tonight's gap exists (unknown at the close), so ranks are
# taken over the names eligible at the close. (a1_model.py ranked over names whose gap exists, a
# mild lookahead; the CHECK sanity line below shows what that changed.)
ranks = np.stack([(feats[k].where(elig).rank(axis=1, pct=True) * s).to_numpy() for k, s in FACTORS.items()])
present = np.isfinite(ranks).sum(axis=0)
with np.errstate(all="ignore"):
    score = pd.DataFrame(np.where(present >= 7, np.nanmean(ranks, axis=0), np.nan), index=c.index, columns=c.columns)
sp = score.rank(axis=1, pct=True)
bins = np.minimum((sp * 20).fillna(-1).astype(int), 19)
Yd0 = Y + div_bps.where(valid)
calib = np.array([Yd0.loc[BUILD].where(bins.loc[BUILD] == b).stack().mean() for b in range(20)])
exp_gross = pd.DataFrame(calib[bins.clip(lower=0).to_numpy()], index=c.index, columns=c.columns).where(sp.notna())
bm_day, bm_eve = board_meeting_flags(c, d["isin_key"])
tick = TICK / px * 1e4
rank_by = exp_gross + bm_eve.astype(float) * EVE_UPLIFT - 0.5 * tick
mkt_intraday = feats["intraday_today"].where(elig).mean(axis=1)
weak_cut = mkt_intraday.loc[BUILD].quantile(1 / 3)
weak_day = mkt_intraday < weak_cut

r = rank_by.where(elig & ~bm_day)
pick = (r.rank(axis=1, ascending=False, method="first") <= K) & ~weak_day.values[:, None]
ret = (Y + div_bps * (1 - TAX)).where(pick)
n = pick.sum(axis=1)
traded = (n > 0) & ret.notna().any(axis=1)
import os
# Broker for the DP charge: the cost model charges Flattrade's Rs 20 + GST (Rs 23.60) per scrip sold.
# A1_DP_RS=15.34 swaps in Zerodha's (Rs 3.5 CDSL + Rs 9.5 + GST). Delivery brokerage is nil at both.
DP_MODEL, DP_RS = 20.0 * 1.18, float(os.environ.get("A1_DP_RS", 20.0 * 1.18))
stat = (BOOK / n[traded]).map(lambda x: round_trip_bps(round(x, -2), InstrumentClass.EQUITY_DELIVERY)
                              + (DP_RS - DP_MODEL) / round(x, -2) * 1e4)
print(f"DP per scrip sold: Rs {DP_RS:.2f}")
net = (ret - 0.5 * tick - 2 * IMPACT_SIDE).mean(axis=1)[traded] - stat
gross = ret.mean(axis=1)[traded]
full = net.reindex(c.index).fillna(0.0)
tstat = lambda x: x.mean() / (x.std() / np.sqrt(len(x)))


def report(label, sl):
    nt, f = net.loc[sl], full.loc[sl]
    eq = (f / 1e4 * BOOK).cumsum()
    dd = (eq - eq.cummax()).min()
    print(f"{label:<26} nights {len(f):4d} traded {100 * traded.loc[sl].mean():5.1f}%  gross {gross.loc[sl].mean():6.1f}  "
          f"net {nt.mean():6.1f} bps  t {tstat(nt):5.2f}  Rs/yr {f.mean() * 252 * BOOK / 1e4 / 1e5:5.2f}L  "
          f"maxDD Rs {dd / 1e5:5.2f}L ({100 * dd / BOOK:5.1f}% of book)")
    return nt.mean(), tstat(nt), dd


print(f"frozen cell a1sel_score_cost_k10_overnight | weak-day cut (BUILD) {weak_cut:.1f} bps | "
      f"calibration bins (BUILD) {calib.round(1).tolist()}")
print("\nsanity (must match exploration, ~18.5 bps net at 36% tax):")
report("CHECK 2021-2023", CHECK)
print("\n=== HOLDOUT (opened once, 2026-10-10) ===")
hn, ht, hdd = report("HOLDOUT 2024-01 -> 2026-08", HOLD)
for y in ("2024", "2025", "2026"):
    report(f"  {y}", slice(f"{y}-01-01", f"{y}-12-31"))
h1, h2 = net.loc["2024-01-01":"2024-12-31"].mean(), net.loc["2025-01-01":LAKE_END].mean()
print("\nagainst the approved prediction:")
print(f"  net in +5..+15 bps, t >= 2: {'YES' if 5 <= hn <= 15 and ht >= 2 else 'NO'} (net {hn:.1f}, t {ht:.2f})")
print(f"  max drawdown < 25% of book: {'YES' if -hdd < 0.25 * BOOK else 'NO'} ({100 * -hdd / BOOK:.1f}%)")
print(f"  2025-26 weaker than 2024:   {'YES' if h2 < h1 else 'NO'} (2024 {h1:.1f}, 2025-26 {h2:.1f})")
print(f"  FAIL condition (net < 10 or t < 2): {'FAILED -> drop, do not tune' if hn < 10 or ht < 2 else 'not triggered -> passes the screen'}")
