"""MFT-200 probe: open(ex)/close(prev) on demerger/arrangement/rights ex-dates vs ordinary overnight gaps."""
import pickle, numpy as np, pandas as pd
from collections import defaultdict
from data.research import pit_panel as pp
from data.research.bhavcopy_backfill import TRADABLE_SERIES
from data.research.corporate_actions import load_actions
S="/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/mft200"
frame=pp.load_frame(pp.BHAVCOPY_ROOT, TRADABLE_SERIES)
mapping, entities = pp.build_identity_chains(frame)
ren=pp.link_renames(entities)
mapping={k: ren.get(v,v) for k,v in mapping.items()}
keys=list(zip(frame["symbol"].astype(str), frame["isin"].astype(str)))
frame["entity"]=[mapping.get(k,f"{k[0]}:{k[1]}") for k in keys]
o=frame.pivot_table(index="date",columns="entity",values="open",aggfunc="last").sort_index()
c=frame.pivot_table(index="date",columns="entity",values="close",aggfunc="last").sort_index()
t=frame.pivot_table(index="date",columns="entity",values="turnover",aggfunc="sum").sort_index()
pickle.dump((o,c,t),open(S+"/occ.pkl","wb"))
# ordinary overnight gaps for liquid names: top 500 by trailing turnover
rank=t.rolling(126,min_periods=60).median().rank(axis=1,ascending=False)
gap=(o/c.ffill().shift(1)) # open vs last close
liq=gap.where(rank.shift(1)<=500).stack()
print("liquid overnight gap quantiles:", liq.quantile([.0001,.001,.01,.05,.5]).round(4).to_dict(), "n",len(liq))
acts=[a for a in load_actions() if a.kind in("demerger","rights") or "scheme of arrangement" in (a.subject or "").lower()]
by_isin=defaultdict(list); by_sym=defaultdict(list)
surv={e.entity_id:e for e in entities}
for e in entities:
    for i in e.isins: by_isin[i].append(e)
    by_sym[e.symbol].append(e)
rows=[]
idx=c.index
for a in acts:
    own=[e for e in by_isin.get(a.isin,[]) if pp.trades_across(e,a.ex_date)] or [e for e in by_sym.get(a.symbol,[]) if pp.trades_across(e,a.ex_date)]
    for e in own:
        if e.entity_id not in c.columns: continue
        col=c[e.entity_id]; before=col[col.index<a.ex_date].dropna(); after=o[e.entity_id][o.index>=a.ex_date].dropna()
        if before.empty or after.empty: continue
        lr=rank[e.entity_id][rank.index<a.ex_date].dropna()
        rows.append(dict(kind=("arrangement" if a.kind=="other" else a.kind), sym=a.symbol, ex=a.ex_date, first=after.index[0], ratio=after.iloc[0]/before.iloc[-1], liq=(lr.iloc[-1] if len(lr) else np.nan), subject=a.subject[:50]))
r=pd.DataFrame(rows); r.to_csv(S+"/events.csv",index=False)
for k,g in r.groupby("kind"):
    print(k, len(g), "ratio q:", g.ratio.quantile([.1,.25,.5,.75,.9]).round(3).to_dict(), "<=0.9:", int((g.ratio<=0.9).sum()), "liquid500:", int((g.liq<=500).sum()))
