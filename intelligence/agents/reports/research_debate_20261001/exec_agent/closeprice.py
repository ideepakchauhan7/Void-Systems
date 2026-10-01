# Is NSE's official close (ClsPric) the last-30-min VWAP? Compare against Upstox 1-minute bars (scratch).
import glob, json, zipfile, io, numpy as np, pandas as pd
basket=json.load(open('runtime/basket_replay_rehearsal/2026-08-31/basket.json'))
isins=[l['instrument_key'].split('|')[1] for l in basket['legs'] if l['instrument_key'].split('|')[1].startswith('INE')]
bh=[]
for z in sorted(glob.glob('research/data/lake/reference/bhavcopy/raw/2026/bhav_202608*.zip')):
    with zipfile.ZipFile(z) as f:
        d=pd.read_csv(f.open(f.namelist()[0])); d=d[(d.SctySrs=='EQ')&d.ISIN.isin(isins)]
        bh.append(d[['TradDt','ISIN','ClsPric','LastPric']])
bh=pd.concat(bh); bh['date']=pd.to_datetime(bh.TradDt).dt.date
out=[]
for isin in isins:
    fs=glob.glob(f'research/data/lake/normalized/market_data/intraday_minutes_1/NSE_EQ_{isin}/*/2026-08.parquet')
    if not fs: continue
    m=pd.concat(pd.read_parquet(f) for f in fs).drop_duplicates('ts')
    t=pd.to_datetime(m.ts); t=t.dt.tz_convert('Asia/Kolkata') if t.dt.tz is not None else t
    m=m.assign(date=t.dt.date, hm=t.dt.strftime('%H:%M'))
    for dt,g in m.groupby('date'):
        w=g[(g.hm>='15:00')&(g.hm<='15:29')]
        if w.volume.sum()<=0: continue
        tp=(w.high+w.low+w.close)/3
        out.append((isin,dt,(tp*w.volume).sum()/w.volume.sum(), (w.close*w.volume).sum()/w.volume.sum(), g.sort_values('hm').close.iloc[-1], w.close.mean()))
o=pd.DataFrame(out,columns=['ISIN','date','vwap30_tp','vwap30_c','last_bar','twap30']).merge(bh,on=['ISIN','date'])
for c in ['vwap30_tp','vwap30_c','last_bar','twap30','LastPric']:
    e=(o[c]/o.ClsPric-1)*1e4
    print(f'{c:10s} vs official close: median |diff| {e.abs().median():6.2f} bps  mean |diff| {e.abs().mean():6.2f}  p90 {e.abs().quantile(.9):6.2f}  mean signed {e.mean():+.2f}  n {len(e)}')
o['e']=(o.vwap30_tp/o.ClsPric-1)*1e4; o['eL']=(o.LastPric/o.ClsPric-1)*1e4
pn=o.groupby('ISIN').e.agg(lambda s:s.abs().median()); bad=pn[pn>15].index
print('names with per-name median |diff|>15bps (likely adjusted candles):',len(bad),'of',pn.size)
c=o[~o.ISIN.isin(bad)]
print('clean names: vwap30 median |diff| %.2f p90 %.2f mean signed %+.2f ; LastPric vs close median |diff| %.2f p90 %.2f'%(c.e.abs().median(),c.e.abs().quantile(.9),c.e.mean(),c.eL.abs().median(),c.eL.abs().quantile(.9)))
