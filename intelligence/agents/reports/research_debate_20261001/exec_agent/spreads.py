# Quoted half-spread and L5 sweep cost from the 2026-09-28 basket-replay live capture (scratch, read-only).
import json, sys, numpy as np, pandas as pd
sys.path[:0]=['research','intelligence']
from data.research.liquid_universe import load_panel
T='runtime/basket_replay_rehearsal/2026-08-31/sessions/20260928_093455/ticks/20260928/ticks.jsonl'
basket=json.load(open('runtime/basket_replay_rehearsal/2026-08-31/basket.json'))
leg_inr={l['instrument_key']:l['target_inr'] for l in basket['legs']}
rows=[]
for line in open(T):
    if '"snapshot"' not in line: continue
    d=json.loads(line); a=d.get('asks'); b=d.get('bids')
    if not a or not b or a[0][0]<=0 or b[0][0]<=0 or a[0][0]<=b[0][0]: continue
    mid=(a[0][0]+b[0][0])/2
    hs=(a[0][0]-b[0][0])/2/mid*1e4
    def sweep(book,notional,sign):
        rem=notional; cost=0.0
        for p,q in book:
            take=min(rem,p*q); cost+=take*sign*(p-mid)/mid; rem-=take
            if rem<=0: return cost/notional*1e4
        return np.nan
    L=leg_inr.get(d['symbol'],45238.1)
    rows.append((d['symbol'],d['ts_ns'],hs,sweep(a,L,1),sweep(a,2*L,1),a[0][0]*a[0][1]+0, b[0][0]*b[0][1]))
df=pd.DataFrame(rows,columns=['sym','ts','hs','buy1x','buy2x','ask1_inr','bid1_inr']); df.to_pickle('/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/exec_agent/snap.pkl')
t0,t1=df.ts.min(),df.ts.max(); print('span s',(t1-t0)/1e9,'snapshots',len(df),'symbols',df.sym.nunique())
# wall clock: session dir 09:34:55 start; assume first snapshot ~ feed start
df['clock']=pd.Timestamp('2026-09-28 09:34:55')+pd.to_timedelta(df.ts-t0,unit='ns')
df['late']=df.clock.dt.time>=pd.Timestamp('15:00').time()
g=df.groupby('sym').agg(hs=('hs','median'),hs_mean=('hs','mean'),buy1x=('buy1x','median'),buy2x=('buy2x','median'),nan1x=('buy1x',lambda s:s.isna().mean()),ask1=('ask1_inr','median'),n=('hs','size'))
gl=df[df.late].groupby('sym').hs.median().rename('hs_late')
g=g.join(gl)
# liquidity: median daily turnover over 60 sessions to 2026-08-31 from pit panel
turn=load_panel(__import__('pathlib').Path('research/data/lake/reference/pit_panel/turnover.npz'))
turn=turn[turn.index<=pd.Timestamp('2026-08-31')].tail(60).median()
rank=turn.rank(ascending=False)
ent={}
for l in open('research/data/lake/reference/pit_panel/entities.jsonl'):
    e=json.loads(l)
    for i in e['isins']: ent[i]=e['entity_id']
g['col']=[ent.get(s.split('|')[1]) for s in g.index]
g['adv_cr']=[turn.get(c,np.nan)/1e7 for c in g.col]; g['rank']=[rank.get(c,np.nan) for c in g.col]
g=g.dropna(subset=['rank'])
g['bucket']=pd.cut(g['rank'],[0,100,200,300,500,3000],labels=['1-100','101-200','201-300','301-500','>500'])
pd.set_option('display.width',200)
print(g.groupby('bucket',observed=True).agg(names=('hs','size'),hs_med=('hs','median'),hs_p90=('hs',lambda s:s.quantile(.9)),hs_late=('hs_late','median'),buy1x=('buy1x','median'),buy2x=('buy2x','median'),adv_cr=('adv_cr','median')).round(2))
print('ALL names: median hs %.2f mean-of-medians %.2f  p90 %.2f  max %.2f ; 1x sweep median %.2f mean %.2f; late hs median %.2f'%(g.hs.median(),g.hs.mean(),g.hs.quantile(.9),g.hs.max(),g.buy1x.median(),g.buy1x.mean(),g.hs_late.median()))
print('share of snapshots where L1 ask notional >= leg:', (df.ask1_inr>=45238).mean().round(3))
print(g.sort_values('hs',ascending=False).head(8)[['hs','hs_late','buy1x','adv_cr','rank','n']].round(2))
g.to_csv('/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/exec_agent/spreads_by_name.csv')
