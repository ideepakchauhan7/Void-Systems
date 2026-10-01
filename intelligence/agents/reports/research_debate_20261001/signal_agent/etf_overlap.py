import pickle, pandas as pd, numpy as np
s = pickle.load(open('/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/data_agent/state.pkl','rb'))
pos, mem, reb = s['pos'], s['membership'], s['rebalances']
P = pos.loc[pos.index.isin(reb)]; P = P[P.abs().sum(axis=1) > 0]
inf = [c for c in P.columns if '_INF' in c]
w = P[inf].div(P.sum(axis=1), axis=0)
share = w.sum(axis=1)
print('periods', len(P), 'ETF/MF share by year (mean):'); print(share.groupby(share.index.year).mean().round(3).to_string())
held = (w > 0).sum()
top = held[held > 0].sort_values(ascending=False)
print('ETF/MF columns ever held:', len(top)); print(top.head(25).to_string())
r1 = {'NIFTYBEES':'INF204KB14I2','GOLDBEES':'INF204KB17I5','JUNIORBEES':'INF732E01045'}
for n,i in r1.items():
    cols=[c for c in P.columns if i in c]; print(n, cols, int((P[cols]>0).any(axis=1).sum()) if cols else 'not in panel')
mi = [c for c in mem.columns if '_INF' in c]
print('universe ETF/MF members, last date:', int(mem.iloc[-1][mi].sum()), 'first rebalance:', int(mem.loc[reb[0]][mi].sum()))
