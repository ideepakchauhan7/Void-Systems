import json, glob, math, sys
sys.path.insert(0,'intelligence')
from agents.research.alpha_statistics import expected_max_sharpe, sharpe_variance_across_trials
pools=set(json.load(open('research/strategies/a8_pead/strategy.json'))['pools'])
best={}
for f in glob.glob('research/data/analytics/**/backtest_*.json', recursive=True):
    try: d=json.load(open(f))
    except Exception: continue
    st=d.get('study') or {}
    lab=(st.get('strategy') or st.get('hypothesis_family') or st.get('study')) if isinstance(st,dict) else None
    if lab not in pools: continue
    a=d['alpha_name']; g=d.get('generated_at') or ''
    if a not in best or g>best[a][0]: best[a]=(g,d)
sh=[d['sharpe_ratio'] for g,d in best.values() if isinstance(d.get('sharpe_ratio'),(int,float))]
print('A8 pool trials', len(sh), 'annual sharpes', sorted(round(x,2) for x in sh))
k=math.sqrt(12.4); s=[x/k for x in sh]
print('SR0 per monthly obs (annual/k fallback):', round(expected_max_sharpe(len(s), sharpe_variance_across_trials(s)),4))
