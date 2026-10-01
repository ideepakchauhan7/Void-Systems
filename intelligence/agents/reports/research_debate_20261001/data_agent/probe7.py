"""POST HOC, scratch only: warmup fix x BE/EQ-only correction x ETF exclusion on a2mom's OOS excess."""
import sys, os, json, pickle
S = sys.argv[1]
sys.path[:0] = ["/home/deepak/void-systems/research", "/home/deepak/void-systems/intelligence"]
os.chdir("/home/deepak/void-systems")
import numpy as np, pandas as pd
from data.research import a2mom_fragility as F
from data.research.momentum_study import oos_selection_excess
from agents.research.alpha_statistics import deflated_sharpe_ratio, sample_skewness, sample_kurtosis

closes, mem, reb = F.inputs("2026-09-04")
st = pickle.load(open(f"{S}/state.pkl", "rb")); pos = st["pos"]
h3 = pd.read_csv(f"{S}/h3_missing_end.csv", parse_dates=["start"])
ok = h3[h3.series_at_end != "GONE"]
book_corr = (ok.w * ok.missed_ret).groupby(ok.start).sum()          # true - booked, per period start
inf = [c for c in closes.columns if "_INF" in c]

# ---- task 1: universe ETF/MF share and full-sample excess with/without INF legs (gross, B&H)
P = pos.loc[pos.index.isin(reb)]; P = P[P.abs().sum(axis=1) > 0]
rows = []
for a, b in zip(P.index[:-1], P.index[1:]):
    r = closes.loc[b] / closes.loc[a] - 1
    w = P.loc[a]; w = w[w > 0].index; u = mem.loc[a]; u = u[u].index
    wn = [c for c in w if "_INF" not in c]; un = [c for c in u if "_INF" not in c]
    rows.append((a, r[w].mean() - r[u].mean(), r[wn].mean() - r[un].mean(),
                 len(set(w) & set(inf)) / len(w), len(set(u) & set(inf))))
x = pd.DataFrame(rows, columns=["a", "all", "exINF", "inf_w", "inf_u"]).set_index("a")
print("INF members in universe: max %d, mean %.1f; INF share of a2mom names: mean %.3f, max %.3f, periods >0: %d/%d"
      % (x.inf_u.max(), x.inf_u.mean(), x.inf_w.mean(), x.inf_w.max(), (x.inf_w > 0).sum(), len(x)))
print("first period with INF in book:", x.index[x.inf_w > 0][0].date() if (x.inf_w > 0).any() else None)
for c in ("all", "exINF"):
    v = x[c]; print(f"  full-sample gross excess {c}: {v.mean()*1e4:+.1f} bps/period t {v.mean()/v.std(ddof=1)*np.sqrt(len(v)):.2f}")
v = x.loc["2024-01-01":]; print("  2024-> all %+.1f exINF %+.1f bps/period (n %d)" % (v["all"].mean()*1e4, v.exINF.mean()*1e4, len(v)))

# ---- task 2: OOS excess under warmup x slippage, then BE correction
def oos(warm, slip):
    o = F.run_purged_walk_forward(closes, F.make_momentum_signal(mem, reb, F.PARAMS), capital=F.CAPITAL,
        n_splits=F.N_SPLITS, holding_bars=F.HOLDING_BARS, embargo_bars=F.EMBARGO_BARS,
        instrument_class=F.InstrumentClass.EQUITY_DELIVERY, slippage_bps=slip,
        bars_per_year=F.TRADING_DAYS_PER_YEAR, warmup_bars=warm, per_instrument_trades=False)
    return oos_selection_excess(o, F.CAPITAL, closes, mem).sort_index()
def P_(v, sr0):
    v = np.asarray(v, float); sr = v.mean() / v.std(ddof=1)
    return deflated_sharpe_ratio(sr, sr0, len(v), sample_skewness(list(v)), sample_kurtosis(list(v)))
# book is flat (no positions) where the WF book was flat; only correct periods where the WF book held the rebalance book
for warm in (F.WARMUP_SESSIONS, F.WARMUP_SESSIONS + 21):
    for slip in (F.DEFAULT_SLIPPAGE_BPS, 10.0):
        e = oos(warm, slip)
        corr = book_corr.reindex(e.index).fillna(0.0)
        e_be = e + corr
        print(f"warmup {warm} slip {slip:>4}: n {len(e)} mean {e.mean()*1e4:+.1f} bps  P@0.1408 {P_(e,0.1408):.4f} P@0.1544 {P_(e,0.1544):.4f}"
              f" | +BE fix: mean {e_be.mean()*1e4:+.1f} P@0.1408 {P_(e_be,0.1408):.4f} P@0.1544 {P_(e_be,0.1544):.4f} (periods corrected {int((corr!=0).sum())})")
