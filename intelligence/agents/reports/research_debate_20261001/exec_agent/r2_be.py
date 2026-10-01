# Round 2: could the book exit BE names at the corrected backtest's price? (scratch, bhavcopy only)
import json, io, csv, zipfile, numpy as np, pandas as pd
from pathlib import Path
h3=pd.read_csv('/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/data_agent/h3_missing_end.csv',parse_dates=['end'])
be=h3[h3.series_at_end=='BE'].copy()
col2isins={}
for l in open('research/data/lake/reference/pit_panel/entities.jsonl'):
    e=json.loads(l); col2isins.setdefault('NSE_EQ_'+e['isins'][0],set()).update(e['isins'])
BH=Path('research/data/lake/reference/bhavcopy/raw'); days=sorted(BH.glob('*/bhav_*.zip')); dates=[pd.Timestamp(p.stem[5:]) for p in days]
cache={}
def bhav(i):
    if i in cache: return cache[i]
    z=zipfile.ZipFile(days[i]); t=z.read(z.namelist()[0]).decode('utf-8','replace'); out={}
    for r in csv.DictReader(io.StringIO(t)):
        if 'TckrSymb' in r: k=(r['ISIN'].strip(),r['SctySrs'].strip()); v=(r['OpnPric'],r['HghPric'],r['LwPric'],r['ClsPric'],r['PrvsClsgPric'],r['TtlTrfVal'])
        else: k=(r.get('ISIN','').strip(),r.get('SERIES','').strip()); v=(r.get('OPEN'),r.get('HIGH'),r.get('LOW'),r.get('CLOSE'),r.get('PREVCLOSE'),r.get('TOTTRDVAL'))
        try: out[k]=tuple(float(a) for a in v)
        except (TypeError,ValueError): pass
    cache[i]=out; return out
rows=[]
for r in be.itertuples():
    isins=col2isins.get(r.name,{r.name.replace('NSE_EQ_','')})
    i=next(k for k,d in enumerate(dates) if d>=r.end)
    def get(j): 
        b=bhav(j); return next((b[(s,'BE')] for s in isins if (s,'BE') in b),None)
    v=get(i)
    if v is None: continue
    o,h,l,c,pc,val=v; c_end=c
    locked=lambda v: v[1]==v[2] and v[3]<v[4]       # one price all day and down: sellers only
    k=0; j=i
    while v is not None and locked(v) and k<30:
        j+=1; k+=1; v=get(j)
    exit_c=v[3] if v is not None else np.nan
    rows.append(dict(name=r.name,end=r.end.date(),w=r.w,locked_end=k>0,locked_days=k,day_chg=c_end/pc-1,val_inr=val,
                     leg_inr=r.w*5e6,extra=(exit_c/c_end-1) if k else 0.0))
x=pd.DataFrame(rows)
print('BE name-periods checked',len(x),' locked at lower band on exit day:',int(x.locked_end.sum()),' mean locked days if locked: %.1f'%x[x.locked_end].locked_days.mean())
print('exit-day traded value: median Rs %.0f, share of days where leg > 10%% of day value: %.2f'%(x.val_inr.median(),(x.leg_inr>0.1*x.val_inr).mean()))
print('extra loss from waiting out locks: mean over all BE periods %.2f%%, over locked ones %.2f%%'%(x.extra.mean()*100,x[x.locked_end].extra.mean()*100))
print('extra drag on book: %.3f%% of book total over sample, per year %.3f%%'%((x.w*x.extra).sum()*100,(x.w*x.extra).sum()*100/10.1))
print('exit-day change: median %.2f%%; |chg| within 0.1%% of 2/5/10/20%% band: %d'%(x.day_chg.median()*100,sum(any(abs(abs(c)-b)<0.001 for b in (.02,.05,.1,.2)) for c in x.day_chg)))
