"""A1 morning designs (exploration approved by the Head of Trading, 2026-10-10; reopens the A3 gap idea
executed in the NSE pre-open call auction). SCRATCH research, not evidence. 2016-2023 only.

Decision at the pre-open auction of day t (09:00-09:08), using what is known by then:
  this morning's gap (the auction price ~ the official open; in reality only the INDICATIVE price is
  seen while orders are taken, and our own order moves it -- the main optimism here), overnight
  filings (15:30 on t-1 -> 09:00 on t) by category, results released overnight, the US close and the
  stock's own history. Outcome: open -> close of day t (intraday, long or short).

Design B: rank stocks on a BUILD-fitted score; long the top K and short the bottom K at the auction,
  flat at the close. Intraday statutory cost per leg + half a tick on the exit + impact each side.
Design A: the frozen overnight cell's 10 stocks, bought at the close of t-1, are normally sold in the
  auction of t; hold one into the day instead when the score's predicted open -> close beats the
  extra exit cost (half a tick).
BUILD 2016-2020 picks factors (|IC t| >= 5) and signs; CHECK 2021-2023 judges. Holdout untouched.
"""
import numpy as np
import pandas as pd

from a1_data import load
from a1_events import board_meeting_flags, read_platform
from data.research.india_costs import InstrumentClass, round_trip_bps

BUILD, CHECK = slice("2016-01-01", "2020-12-31"), slice("2021-01-01", "2023-12-31")
BOOK, TICK, IMPACT_SIDE = 1_000_000.0, 0.05, 2.0
tstat = lambda x: x.mean() / (x.std() / np.sqrt(len(x)))

d = load()
c, o, h, l, v, elig, gap = (d[k] for k in ("c", "o", "h", "l", "v", "elig", "gap"))
px = d["rawpx"].fillna(c)
el = elig.shift(1, fill_value=False)                       # eligible at the close of t-1
Yi = ((c / o - 1) * 1e4).where(el)                         # outcome: open -> close of day t
g_on = gap.where(el)                                       # overnight gap into t (= the auction move)

# ---- overnight filings by category (filed after 15:30 on t-1, before 09:00 on t) -> row t
an = read_platform("announcements_raw")
an["ts"] = pd.to_datetime(an["an_dt"], format="%d-%b-%Y %H:%M:%S", errors="coerce")
an["key"] = an["sm_isin"].map(d["isin_key"])
an = an.dropna(subset=["ts", "key"])
an = an[an.key.isin(c.columns) & (an.ts <= pd.Timestamp("2023-12-31 23:59"))].drop_duplicates(["key", "ts", "desc"])
idx = c.index
mins = an.ts.dt.hour * 60 + an.ts.dt.minute
pos = np.where(mins < 540, idx.searchsorted(an.ts.dt.normalize(), side="left"),       # before 09:00 -> that day
               np.where(mins >= 930, idx.searchsorted(an.ts.dt.normalize(), side="right"), -1))  # after 15:30 -> next
an = an.assign(row=pos)[(pos >= 0) & (pos < len(idx))]
cats = an["desc"].value_counts().head(12).index
flags = {}
for cat in ["(any)"] + list(cats):
    s = an if cat == "(any)" else an[an["desc"] == cat]
    f = pd.DataFrame(False, index=idx, columns=c.columns)
    for r, k in zip(s.row, s.key):
        f.iat[int(r), c.columns.get_loc(k)] = True
    flags[f"overnight filing: {cat[:40]}"] = f
res_overnight = d["res_tonight"].shift(1, fill_value=False)           # results released after t-1 close / pre-open t
bm_day, _ = board_meeting_flags(c, d["isin_key"])
flags["results released overnight (timestamp)"] = res_overnight
flags["results meeting today"] = bm_day

# ---- stock and market features known before the auction
sp = pd.read_csv("research/data/lake/reference/fred/fred_SP500.csv")
sp.columns = ["date", "v"]
sp["date"] = pd.to_datetime(sp["date"])
spr = pd.to_numeric(sp.set_index("date")["v"], errors="coerce").dropna().pct_change() * 1e4
p = spr.index.searchsorted(idx, side="left") - 1                     # last US session strictly before day t
us = pd.Series(np.where(p >= 0, spr.to_numpy()[np.clip(p, 0, None)], np.nan), index=idx)
intr = (c / o - 1) * 1e4
feats = {
    "gap_this_morning": g_on,
    "gap_vs_market_gap": g_on.sub(g_on.mean(axis=1), axis=0),
    "yesterday_intraday": intr.shift(1),
    "yesterday_close_in_range": ((c - l) / (h - l)).where(h > l).shift(1),
    "trail_intraday_12m": intr.where(el).rolling(252, min_periods=200).mean().shift(1),
    "trail_gap_12m": g_on.rolling(252, min_periods=200).mean().shift(1),
    "ret_5d_to_yday": (c / c.shift(5) - 1).shift(1) * 1e4,
    "price_raw": px.shift(1),
    "turnover_126d": np.log((c * v).rolling(126, min_periods=60).median()).shift(1),
    "volume_yday_vs_126d": np.log(v / v.rolling(126, min_periods=60).median().shift(1)).shift(1),
}
night = {"market gap this morning": g_on.mean(axis=1), "US close last session": us,
         "market intraday yesterday": intr.where(el).mean(axis=1).shift(1)}

valid = Yi.notna()


def rank_ic(X, Yv):
    m = X.notna() & Yv.notna()
    xr, yr = X.where(m).rank(axis=1), Yv.where(m).rank(axis=1)
    xd, yd = xr.sub(xr.mean(axis=1), axis=0), yr.sub(yr.mean(axis=1), axis=0)
    r = (xd * yd).sum(axis=1) / np.sqrt((xd ** 2).sum(axis=1) * (yd ** 2).sum(axis=1))
    return r[m.sum(axis=1) >= 50]


print(f"basket open->close: BUILD {Yi.loc[BUILD].mean(axis=1).mean():.1f} bps, CHECK {Yi.loc[CHECK].mean(axis=1).mean():.1f} bps")
print("\n[1] stock features vs open->close (rank IC per day; top-minus-bottom decile, bps)")
print(f"{'feature':<28}{'IC build':>9}{'t':>6}{'IC check':>9}{'t':>6}{'D10-D1 b':>10}{'D10-D1 c':>10}")
chosen = {}
for k, X in feats.items():
    ic = rank_ic(X.where(valid), Yi)
    q = X.where(valid).rank(axis=1, pct=True)
    spread = (Yi.where(q > 0.9).mean(axis=1) - Yi.where(q <= 0.1).mean(axis=1)).dropna()
    a, b = ic.loc[BUILD], ic.loc[CHECK]
    print(f"{k:<28}{a.mean():9.3f}{tstat(a):6.1f}{b.mean():9.3f}{tstat(b):6.1f}{spread.loc[BUILD].mean():10.1f}{spread.loc[CHECK].mean():10.1f}")
    if abs(tstat(a)) >= 5:
        chosen[k] = np.sign(a.mean())
exc = Yi.sub(Yi.mean(axis=1), axis=0)
print("\n[2] overnight events: open->close minus that day's average (bps)")
for k, F in flags.items():
    F = F & valid
    a, b = exc.where(F).loc[BUILD].stack().dropna(), exc.where(F).loc[CHECK].stack().dropna()
    print(f"  {k:<52} n {len(a):6d}/{len(b):6d}  build {a.mean():6.1f} (t {tstat(a):5.1f})  check {b.mean():6.1f} (t {tstat(b):5.1f})")
print("\n[3] market-level: basket open->close by tercile of the factor (bps)")
bY = Yi.mean(axis=1)
for k, x in night.items():
    for lab, sl in (("build", BUILD), ("check", CHECK)):
        xs, ys = x.loc[sl], bY.loc[sl]
        m = xs.notna() & ys.notna()
        tq = pd.qcut(xs[m].rank(method="first"), 3, labels=["low", "mid", "high"])
        print(f"  {k:<26}{lab:<6} corr {xs[m].corr(ys[m]):6.3f}  " + "  ".join(f"{t}:{ys[m][tq == t].mean():6.1f}" for t in ("low", "mid", "high")))

# ---- design B: long top K / short bottom K by the BUILD-chosen score
print("\nfactors chosen on BUILD for the score:", {k: int(s) for k, s in chosen.items()})
ranks = np.stack([(feats[k].where(el).rank(axis=1, pct=True) * s).to_numpy() for k, s in chosen.items()])
with np.errstate(all="ignore"):
    score = pd.DataFrame(np.nanmean(ranks, axis=0), index=idx, columns=c.columns)
score = score.where(np.isfinite(ranks).sum(axis=0) >= max(1, len(chosen) - 2))
tick = TICK / px * 1e4


def design_b(K):
    r = score.where(valid)
    longs = r.rank(axis=1, ascending=False, method="first") <= K
    shorts = r.rank(axis=1, ascending=True, method="first") <= K
    n = (longs | shorts).sum(axis=1)
    traded = n > 0
    stat = (BOOK / n[traded]).map(lambda x: round_trip_bps(round(x, -2), InstrumentClass.EQUITY_INTRADAY))
    leg = (Yi.where(longs).sub(0.5 * tick).sub(2 * IMPACT_SIDE)).stack().groupby(level=0).sum() \
        + (-Yi.where(shorts) - 0.5 * tick - 2 * IMPACT_SIDE).stack().groupby(level=0).sum()
    net = (leg / n)[traded] - stat
    lo = (Yi.where(longs).mean(axis=1) - Yi.mean(axis=1))[traded]
    sh = (Yi.mean(axis=1) - Yi.where(shorts).mean(axis=1))[traded]
    return net, lo, sh


print("\n[4] design B: long top K + short bottom K at the auction, flat at the close; net bps per leg per day")
for K in (5, 10, 20):
    net, lo, sh = design_b(K)
    out = [f"K={K:<3}"]
    for lab, sl in (("build", BUILD), ("check", CHECK)):
        eq = (net.loc[sl] / 1e4 * BOOK).cumsum()
        out.append(f"{lab}: net {net.loc[sl].mean():6.1f} (t {tstat(net.loc[sl]):5.1f}) long-excess {lo.loc[sl].mean():5.1f} "
                   f"short-excess {sh.loc[sl].mean():5.1f} Rs/yr {net.loc[sl].mean() * 252 * BOOK / 1e9:5.2f}L maxDD {(eq - eq.cummax()).min() / 1e5:5.2f}L")
    print("  " + " | ".join(out))

# ---- design A: overnight picks; hold into the day when the score says so
calib = {}
sb = score.rank(axis=1, pct=True)
bins = np.minimum((sb * 10).fillna(-1).astype(int), 9)
for b_ in range(10):
    calib[b_] = Yi.loc[BUILD].where(bins.loc[BUILD] == b_).stack().mean()
pred = pd.DataFrame(np.array([calib[b_] for b_ in range(10)])[bins.clip(lower=0).to_numpy()], index=idx, columns=c.columns).where(sb.notna())
print("\n[5] design A: of the stocks held overnight, extra open->close earned by holding the ones the score")
print("    predicts above half a tick (vs selling all in the auction); BUILD calibration, 10 score bins")
print(f"    calibration (bps by score decile, BUILD): {[round(calib[b_], 1) for b_ in range(10)]}")
for lab, sl in (("build", BUILD), ("check", CHECK)):
    hold = (pred > 0.5 * tick) & valid
    extra = (Yi - 0.5 * tick).where(hold).loc[sl].stack()
    print(f"  {lab}: hold on {100 * hold.loc[sl].sum().sum() / valid.loc[sl].sum().sum():4.1f}% of stock-days; "
          f"extra per held stock-day {extra.mean():6.1f} bps (t {tstat(extra):5.1f})")

# ---- profitability by year (2016-2023, holdout untouched): long-only / short-only / long-short, K=10
print("\n[6] design B by year, K=10, Rs 10L book: net bps per stock-day and Rs per year (impact per side)")
K = 10
r = score.where(valid)
longs = r.rank(axis=1, ascending=False, method="first") <= K
shorts = r.rank(axis=1, ascending=True, method="first") <= K
stat10 = round_trip_bps(BOOK / K, InstrumentClass.EQUITY_INTRADAY)
stat20 = round_trip_bps(BOOK / (2 * K), InstrumentClass.EQUITY_INTRADAY)
for imp in (0.0, 2.0, 5.0):
    lo = (Yi - 0.5 * tick - 2 * imp).where(longs).mean(axis=1) - stat10
    sh = (-Yi - 0.5 * tick - 2 * imp).where(shorts).mean(axis=1) - stat10
    ls = ((Yi - 0.5 * tick - 2 * imp).where(longs).sum(axis=1) + (-Yi - 0.5 * tick - 2 * imp).where(shorts).sum(axis=1)) \
        / (longs | shorts).sum(axis=1) - stat20
    print(f"  impact {imp:.0f} bps/side")
    for y in range(2016, 2024):
        sl = slice(f"{y}-01-01", f"{y}-12-31")
        cells = [f"{name} {s.loc[sl].mean():6.1f} bps = Rs {s.loc[sl].mean() * len(s.loc[sl].dropna()) * BOOK / 1e9:5.2f}L"
                 for name, s in (("long-only", lo), ("short-only", sh), ("long-short", ls))]
        print(f"    {y}: " + " | ".join(cells))
print(f"  intraday statutory round trip: {stat10:.2f} bps at Rs 1L legs, {stat20:.2f} at Rs 50k; basket open->close by year:",
      {y: round(Yi.loc[str(y)].mean(axis=1).mean(), 1) for y in range(2016, 2024)})
