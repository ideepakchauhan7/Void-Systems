"""A1 overnight exploration: factor score -> top-K stocks per night (SCRATCH research, not evidence).

Rules fixed before any result of this script was seen (2026-10-09):
* factors = every stock factor with |IC t| >= 5 on BUILD (2016-2020) only; sign from BUILD.
* score = equal-weight mean of signed percentile ranks (>= 7 of the factors present).
* cost-aware score = BUILD-calibrated expected gap (20 score bins) - half tick - impact.
* execution: buy at the close paying half a tick (no closing auction before 2026-08), sell in
  the pre-open call auction (no spread); impact per side; delivery statutory + DP at the leg size.
* dividends added back on ex-dividend nights at tax 0% and 36% (rate unknown, both reported).
* compared on CHECK (2021-2023) against the plain trailing-12m-gap ranking.
"""
import numpy as np
import pandas as pd

from a1_data import load
from data.research.india_costs import InstrumentClass, round_trip_bps

BUILD, CHECK = slice("2016-01-01", "2020-12-31"), slice("2021-01-01", "2023-12-31")
BOOK, TICK = 1_000_000.0, 0.05

d = load()
c, o, h, l, v, elig, gap = (d[k] for k in ("c", "o", "h", "l", "v", "elig", "gap"))
px = d["rawpx"].fillna(c)
g = gap.where(elig.shift(1, fill_value=False))
Y = g.shift(-1)                                            # row d: the night that starts at the close of d
div_bps = (d["div_rs"] / d["rawpx"] * 1e4).where(d["rawpx"].notna(), 0.0).fillna(0.0)
feats = {
    "trail_gap_12m": g.rolling(252, min_periods=200).mean(),
    "trail_gap_std_12m": g.rolling(252, min_periods=200).std(),
    "gap_today": gap,
    "intraday_today": (c / o - 1) * 1e4,
    "ret_today_cc": (c / c.shift(1) - 1) * 1e4,
    "ret_5d": (c / c.shift(5) - 1) * 1e4,
    "ret_21d": (c / c.shift(21) - 1) * 1e4,
    "close_in_day_range": ((c - l) / (h - l)).where(h > l),
    "price_raw": px,
    "turnover_126d": np.log((c * v).rolling(126, min_periods=60).median()),
    "volume_today_vs_126d": np.log(v / v.rolling(126, min_periods=60).median().shift(1)),
    "delivery_pct_prev": d["deliv"].shift(1),
}
valid = Y.notna()
Yd0 = Y + div_bps.where(valid)                             # dividend added back, gross


def rank_ic(X, Yv):
    m = X.notna() & Yv.notna()
    xr, yr = X.where(m).rank(axis=1), Yv.where(m).rank(axis=1)
    xd, yd = xr.sub(xr.mean(axis=1), axis=0), yr.sub(yr.mean(axis=1), axis=0)
    r = (xd * yd).sum(axis=1) / np.sqrt((xd ** 2).sum(axis=1) * (yd ** 2).sum(axis=1))
    return r[m.sum(axis=1) >= 50]


tstat = lambda x: x.mean() / (x.std() / np.sqrt(len(x)))
chosen = {}
for k, X in feats.items():
    ic = rank_ic(X.where(valid), Yd0).loc[BUILD]
    if abs(tstat(ic)) >= 5:
        chosen[k] = np.sign(ic.mean())
print("factors chosen on BUILD (sign):", {k: int(s) for k, s in chosen.items()})

ranks = [feats[k].where(valid).rank(axis=1, pct=True) * s for k, s in chosen.items()]
stack = np.stack([r.to_numpy() for r in ranks])
present = np.isfinite(stack).sum(axis=0)
score = pd.DataFrame(np.where(present >= 7, np.nanmean(stack, axis=0), np.nan), index=Y.index, columns=Y.columns)
sp = score.rank(axis=1, pct=True)
bins = np.minimum((sp * 20).fillna(-1).astype(int), 19)
calib = {b: Yd0.loc[BUILD].where(bins.loc[BUILD] == b).stack().mean() for b in range(20)}
lut = np.array([calib[b] for b in range(20)])
exp_gross = pd.DataFrame(lut[bins.clip(lower=0).to_numpy()], index=Y.index, columns=Y.columns).where(sp.notna())
tick = TICK / px * 1e4
mkt_intraday = feats["intraday_today"].where(elig).mean(axis=1)
weak_day = mkt_intraday < mkt_intraday.loc[BUILD].quantile(1 / 3)
print("ex-dividend check (BUILD+CHECK): excess gap on ex-div nights, before/after add-back:",
      f"{(Y - Y.mean(axis=1).values[:, None]).where(div_bps > 0).stack().mean():.1f} -> "
      f"{(Yd0 - Yd0.mean(axis=1).values[:, None]).where(div_bps > 0).stack().mean():.1f} bps")


def run(K, rank_by, skip_results, skip_weak, impact_side=2.0, tax=0.0, skip_mask=None):
    r = rank_by.where(valid & elig)
    if skip_results:
        r = r.where(~d["res_tonight"])
    if skip_mask is not None:
        r = r.where(~skip_mask)
    pick = r.rank(axis=1, ascending=False, method="first") <= K
    if skip_weak:
        pick = pick & ~weak_day.values[:, None]
    ret = (Y + div_bps * (1 - tax)).where(pick)
    n = pick.sum(axis=1)
    traded = n > 0
    stat = (BOOK / n[traded]).map(lambda x: round_trip_bps(round(x, -2), InstrumentClass.EQUITY_DELIVERY))
    net = ((ret - 0.5 * tick - 2 * impact_side).mean(axis=1))[traded] - stat
    gross = ret.mean(axis=1)[traded]
    full = net.reindex(Y.index).fillna(0.0)               # a skipped night earns 0
    return gross, net, full, traded


def summarise(K, label, **kw):
    gross, net, full, traded = run(K, **kw)
    out = {"K": K, "variant": label}
    for name, sl in (("build", BUILD), ("check", CHECK)):
        nt, f = net.loc[sl], full.loc[sl]
        eq = (f / 1e4 * BOOK).cumsum()
        out.update({f"{name}_gross": gross.loc[sl].mean(), f"{name}_net": nt.mean(), f"{name}_t": tstat(nt),
                    f"{name}_traded%": 100 * traded.loc[sl].mean(),
                    f"{name}_rs_per_yr_L": f.mean() * 252 * BOOK / 1e4 / 1e5,
                    f"{name}_maxDD_L": (eq - eq.cummax()).min() / 1e5})
    return out


from a1_events import board_meeting_flags
bm_day, bm_eve = board_meeting_flags(c, d["isin_key"])
bm_any = bm_day | bm_eve
exc = Yd0.sub(Yd0.mean(axis=1), axis=0)
print("\nresults board meetings known in advance: tonight's gap minus that night's average, and |gap|")
for name, F in (("meeting today (night after)", bm_day), ("meeting next session (night before)", bm_eve),
                ("old proxy: results timestamp tonight", d["res_tonight"])):
    F = F & valid
    for lab, sl in (("build", BUILD), ("check", CHECK)):
        e = exc.where(F).loc[sl].stack().dropna()
        print(f"  {name:<38}{lab:<6} n {len(e):6d} excess {e.mean():6.1f} t {tstat(e):5.1f} "
              f"|gap| {Yd0.where(F).loc[sl].abs().stack().mean():6.1f} vs {Yd0.where(~F & valid).loc[sl].abs().stack().mean():5.1f}")
d["res_tonight_proxy"] = d["res_tonight"]
d["res_tonight"] = bm_any                                  # skip-results variants now use the advance-known dates
eve_uplift = exc.where(bm_eve & valid).loc[BUILD].stack().mean()   # BUILD-only estimate
print(f"eve uplift estimated on BUILD: {eve_uplift:.1f} bps")
exp_eve = exp_gross + bm_eve.astype(float) * eve_uplift

variants = {
    "trail_gap only": dict(rank_by=feats["trail_gap_12m"], skip_results=False, skip_weak=False),
    "score": dict(rank_by=score, skip_results=False, skip_weak=False),
    "score - cost": dict(rank_by=exp_gross - 0.5 * tick, skip_results=False, skip_weak=False),
    "score - cost, skip results": dict(rank_by=exp_gross - 0.5 * tick, skip_results=True, skip_weak=False),
    "score - cost, skip results+weak": dict(rank_by=exp_gross - 0.5 * tick, skip_results=True, skip_weak=True),
    "trail_gap, skip results+weak": dict(rank_by=feats["trail_gap_12m"], skip_results=True, skip_weak=True),
    "score-cost+eve, skip mtg day": dict(rank_by=exp_eve - 0.5 * tick, skip_results=False, skip_weak=False, skip_mask=bm_day),
    "score-cost+eve, skip mtg day+weak": dict(rank_by=exp_eve - 0.5 * tick, skip_results=False, skip_weak=True, skip_mask=bm_day),
}
rows = [summarise(K, lab, **kw) for K in (5, 10, 20) for lab, kw in variants.items()]
pd.set_option("display.width", 250)
tab = pd.DataFrame(rows).set_index(["K", "variant"])
print("\nimpact 2 bps/side, dividends gross (tax 0%). net = bps per traded night; Rs/yr and maxDD in lakh on a Rs 10L book")
print(tab.round(1).to_string())
print("\nsame, dividends taxed at 36% (check period only):")
rows36 = [summarise(K, lab, tax=0.36, **kw) for K in (5, 10, 20) for lab, kw in variants.items()]
print(pd.DataFrame(rows36).set_index(["K", "variant"])[["check_net", "check_t", "check_rs_per_yr_L"]].round(1).to_string())
print("\nimpact sensitivity (check period, 'score - cost, skip results'):")
for imp in (0.0, 2.0, 5.0):
    for K in (5, 10, 20):
        s = summarise(K, "x", impact_side=imp, **variants["score - cost, skip results"])
        print(f"  impact {imp:.0f}/side K={K:<3} net {s['check_net']:6.1f}  t {s['check_t']:5.1f}  Rs/yr {s['check_rs_per_yr_L']:5.1f}L  maxDD {s['check_maxDD_L']:6.1f}L")
