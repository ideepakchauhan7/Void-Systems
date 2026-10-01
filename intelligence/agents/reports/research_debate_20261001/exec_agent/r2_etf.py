import sys, json, numpy as np, pandas as pd
sys.path[:0]=['research']
from pathlib import Path
from data.research.liquid_universe import load_panel
t=load_panel(Path('research/data/lake/reference/pit_panel/turnover.npz'))
want=['NIFTYBEES','JUNIORBEES','BANKBEES','GOLDBEES','LIQUIDBEES']
ents=[json.loads(l) for l in open('research/data/lake/reference/pit_panel/entities.jsonl')]
cols={e['symbol']:e['entity_id'] for e in ents if e['symbol'] in want}
print('found',cols.keys())
out={}
for s,c in cols.items():
    x=t[c]; x=x[x>0]
    out[s]=x.groupby(x.index.year).median()/1e7   # Rs crore
y=pd.DataFrame(out).round(1); print('median daily traded value, Rs crore'); print(y.to_string())
print('Rs 2.5M leg as % of median day:'); print((0.25/y*100).round(2).to_string())
print('first trading date in panel:', {s:str(t[c][t[c]>0].index[0].date()) for s,c in cols.items()})
# measured L5 sweep at 2.5M on any of these present in the 2026-09-28 capture
isin={i:e['symbol'] for e in ents for i in e['isins'] if e['symbol'] in want+['SILVERBEES']}
T='runtime/basket_replay_rehearsal/2026-08-31/sessions/20260928_093455/ticks/20260928/ticks.jsonl'
res={}
for line in open(T):
    if '"snapshot"' not in line: continue
    d=json.loads(line); sym=isin.get(d['symbol'].split('|')[1])
    if not sym or not d.get('asks') or not d.get('bids'): continue
    a,b=d['asks'],d['bids']; mid=(a[0][0]+b[0][0])/2; depth=sum(p*q for p,q in a)
    rem,cost=2.5e6,0.0
    for p,q in a:
        tk=min(rem,p*q); cost+=tk*(p-mid)/mid; rem-=tk
        if rem<=0: break
    res.setdefault(sym,[]).append(((a[0][0]-b[0][0])/2/mid*1e4, depth, cost/2.5e6*1e4 if rem<=0 else np.nan))
for s,v in res.items():
    v=np.array(v); print(s,'snapshots',len(v),'half-spread med %.2f bps; L5 ask depth med Rs %.0f; 2.5M fills within L5 in %.0f%% of snapshots, cost med %.2f bps'%(np.median(v[:,0]),np.median(v[:,1]),100*np.mean(~np.isnan(v[:,2])),np.nanmedian(v[:,2]) if np.any(~np.isnan(v[:,2])) else np.nan))
