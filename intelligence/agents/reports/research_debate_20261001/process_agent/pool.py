import sys, json, glob
sys.path.insert(0, "/home/deepak/void-systems/research"); sys.path.insert(0, "/home/deepak/void-systems/intelligence")
import os; os.chdir("/home/deepak/void-systems")
import numpy as np, pandas as pd
from data.research import a2mom_fragility as F
from data.research.momentum_signal import MomentumParams
from data.research.momentum_study import GRID, oos_selection_excess
from data.research.bar_backtester import period_returns
from agents.research.alpha_statistics import expected_max_sharpe, sharpe_variance_across_trials, deflated_sharpe_ratio, sample_skewness, sample_kurtosis
# current pool per-obs sharpes from newest docs
docs={}
for p in sorted(glob.glob("research/data/analytics/backtest_a2*.json")):
    d=json.load(open(p)); s=d.get("study",{}).get("strategy") or d.get("hypothesis_family")
    ds=d.get("deflation_series")
    if s and s.startswith("A2 cross-sectional") and ds: docs[d["alpha_name"]]=ds["sharpe"]
print(len(docs), "A2 pool docs with deflation_series")
closes, mem, reb = F.inputs("2026-09-04")
res={}
for warm in (F.WARMUP_SESSIONS, F.WARMUP_SESSIONS+21):
    for (fm, sk), cons, leg in GRID:
        p=MomentumParams(fm, sk, cons, leg, gross_notional=F.CAPITAL)
        o=F.run_purged_walk_forward(closes, F.make_momentum_signal(mem, reb, p), capital=F.CAPITAL,
            n_splits=F.N_SPLITS, holding_bars=F.HOLDING_BARS, embargo_bars=F.EMBARGO_BARS,
            instrument_class=F.InstrumentClass.EQUITY_DELIVERY, slippage_bps=F.DEFAULT_SLIPPAGE_BPS,
            bars_per_year=F.TRADING_DAYS_PER_YEAR, warmup_bars=warm, per_instrument_trades=False)
        x = (oos_selection_excess(o, F.CAPITAL, closes, mem) if leg=="longonly"
             else period_returns(o.test_net_pnl, F.CAPITAL, o.test_rebalance_dates)["ret"]).to_numpy(float)
        res[(warm, p.label)] = (len(x), x.mean()/x.std(ddof=1), sample_skewness(list(x)), sample_kurtosis(list(x)))
for lab in sorted({k[1] for k in res}):
    a=res[(F.WARMUP_SESSIONS,lab)]; b=res[(F.WARMUP_SESSIONS+21,lab)]
    print(f"{lab:40s} doc {docs.get(lab, float('nan')):.4f}  base {a[1]:.4f} n{a[0]}  fixed {b[1]:.4f} n{b[0]}")
for warm in (F.WARMUP_SESSIONS, F.WARMUP_SESSIONS+21):
    pool=dict(docs); 
    for (w,lab),v in res.items():
        if w==warm: pool[lab]=v[1]
    sr=list(pool.values()); sr0=expected_max_sharpe(len(sr), sharpe_variance_across_trials(sr))
    n,s,sk,ku=res[(warm,"a2mom_12m1_quintile_longonly")]
    print("warmup",warm,"trials",len(sr),"SR0",round(sr0,4),"a2mom SR",round(s,4),"P",round(deflated_sharpe_ratio(s,sr0,n,sk,ku),4))
