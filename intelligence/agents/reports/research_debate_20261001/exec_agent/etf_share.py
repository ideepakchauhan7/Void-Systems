import sys, numpy as np, pandas as pd
sys.path[:0]=['research','intelligence']
from data.research import a2mom_fragility as fr
from data.research.momentum_signal import momentum_positions
closes, mem, reb = fr.inputs("2026-09-04")
base = momentum_positions(closes, mem, reb, fr.PARAMS)
P = base.loc[base.index.isin(reb)]; P = P[P.abs().sum(axis=1) > 0]
inf = [c for c in P.columns if '_INF' in c]
share = P[inf].sum(axis=1) / P.sum(axis=1); names=(P>0).sum(axis=1)
# orders per rebalance: names entering + exiting
held=(P>0).astype(int); chg=held.diff().abs().sum(axis=1).iloc[1:]
print('rebalances',len(P),'names/book median',int(names.median()))
print('ETF/MF weight share: mean %.3f median %.3f max %.3f; rebalances with >10%%: %d' % (share.mean(), share.median(), share.max(), (share>0.10).sum()))
print(share[share>0.10].round(3).to_string())
print('name changes per rebalance: median %d mean %.1f max %d' % (chg.median(), chg.mean(), chg.max()))
print('universe ETF/MF members (latest):', int(mem.iloc[-1][[c for c in mem.columns if '_INF' in c]].sum()), 'of', int(mem.iloc[-1].sum()))
# post-hoc diagnostic (scratch only): gross per-period selection excess with and without ETF/MF legs, 2025-06 onward
d=list(P.index)
rows=[]
for a,b in zip(d[:-1],d[1:]):
    if a < pd.Timestamp('2025-06-01'): continue
    r=(closes.loc[b]/closes.loc[a]-1)
    w=P.loc[a]; w=w[w>0]; u=mem.loc[a]; u=u[u].index
    nonetf=[c for c in w.index if '_INF' not in c]; unon=[c for c in u if '_INF' not in c]
    rows.append((a.date(), r[w.index].mean()-r[u].mean(), r[nonetf].mean()-r[unon].mean(), r[[c for c in w.index if '_INF' in c]].mean() if len(w.index.difference(nonetf)) else np.nan))
x=pd.DataFrame(rows,columns=['start','excess_all','excess_exETF','etf_leg_ret']).set_index('start')
print((x*1e4).round(0).to_string()); print('mean bps: all %.0f exETF %.0f'%(x.excess_all.mean()*1e4, x.excess_exETF.mean()*1e4))
