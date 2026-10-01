import json, glob, math, sys
sys.path.insert(0, 'intelligence')
from agents.research.alpha_statistics import (expected_max_sharpe, sharpe_variance_across_trials,
    deflated_sharpe_ratio)
POOL = "A2 cross-sectional momentum, monthly rebalance"
best = {}
for f in glob.glob('research/data/analytics/**/backtest_*.json', recursive=True):
    try: d = json.load(open(f))
    except Exception: continue
    st = d.get('study') or {}
    lab = st.get('strategy') or st.get('hypothesis_family') or st.get('study') if isinstance(st, dict) else None
    if lab != POOL: continue
    a = d['alpha_name']; g = d.get('generated_at') or ''
    if a not in best or g > best[a][0]: best[a] = (g, f, d)
rows = []
for a, (g, f, d) in sorted(best.items()):
    ds = d.get('deflation_series') or {}
    rows.append((a, ds.get('sharpe_per_observation'), ds.get('n'), g[:10]))
for r in rows: print(r)
sh = [r[1] for r in rows if r[1] is not None]
N = len(sh); var = sharpe_variance_across_trials(sh); sr0 = expected_max_sharpe(N, var)
print('N', N, 'sd', round(math.sqrt(var),4), 'SR0', round(sr0,4))
ds = best['a2mom_12m1_quintile_longonly'][2]['deflation_series']
obs, n, sk, ku = ds['sharpe_per_observation'], ds['n'], ds['skewness'], ds['kurtosis']
print('a2mom P', round(deflated_sharpe_ratio(obs, sr0, n, sk, ku),4))
for x in (-0.1, 0.0, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.45):
    s2 = sh + [x]; v2 = sharpe_variance_across_trials(s2); b2 = expected_max_sharpe(len(s2), v2)
    print(f'add trial SR/obs {x:+.2f}: SR0 {b2:.4f}  a2mom P {deflated_sharpe_ratio(obs,b2,n,sk,ku):.4f}')
