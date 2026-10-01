import pickle, sys, json
from pathlib import Path
import numpy as np, pandas as pd
from data.research.benchmarks import held_period_returns, equal_weight_universe_returns
from data.research import delivery_study as ds

S = Path(sys.argv[1])
st = pickle.load(open(S / "state.pkl", "rb"))
closes, membership, rebs, pos = st["closes"], st["membership"], st["rebalances"], st["pos"]
dates = list(rebs)
U = equal_weight_universe_returns(closes, membership, dates)

# ---- H6: A19 vs a2mom excess, controlling for the universe return
traded, delivered = ds.delivery_panels(closes)
a19 = ds.delivery_positions(closes, membership, rebs, 1.0, traded, delivered)
ex19 = ds.period_excess(closes, membership, rebs, a19)
ex2 = ds.period_excess(closes, membership, rebs, pos)
j = pd.concat({"a19": ex19, "a2": ex2, "U": U}, axis=1).dropna()
print("H6 n", len(j), "corr(a19,a2) %.3f" % j.a19.corr(j.a2))
print("  corr with U: a19 %.3f  a2 %.3f" % (j.a19.corr(j.U), j.a2.corr(j.U)))
def resid(y, x):
    b = np.polyfit(x, y, 1); return y - np.polyval(b, x), b[0]
r19, b19 = resid(j.a19.values, j.U.values); r2, b2 = resid(j.a2.values, j.U.values)
print("  excess beta on U: a19 %+.3f  a2 %+.3f ; partial corr after U: %.3f" % (b19, b2, np.corrcoef(r19, r2)[0, 1]))
# overlap-driven component: drop periods where shared names exist? report share of common names' weight
ov = []
for d in dates:
    if d in a19.index:
        A, B = set(a19.columns[a19.loc[d] > 0]), set(pos.columns[pos.loc[d] > 0])
        if A and B: ov.append(len(A & B) / len(B))
print("  mean name overlap (share of a2mom names) %.3f" % np.mean(ov))
# rank-scale: delivery share vs past 12m return at a2mom formation -- sign of cross-sectional correlation
from data.research.momentum_signal import formation_returns
f = formation_returns(closes, 12, 1)
sig = ds.delivery_signal(closes, membership, rebs, traded, delivered)
cs = [f.loc[d].corr(sig.loc[d], method="spearman") for d in sig.index if d in f.index]
print("  mean cross-sectional rank corr(a19 score, 12-1 momentum) %.3f" % np.nanmean(cs))
