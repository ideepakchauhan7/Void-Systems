# Round 2: warmup-fixed a2mom P vs slippage, BE shift (inferred), ETF re-cost (scratch only).
import sys, numpy as np
sys.path[:0]=['research','intelligence']
from data.research import a2mom_fragility as F
from data.research.momentum_study import oos_selection_excess
from data.research.india_costs import InstrumentClass as IC
from agents.research.alpha_statistics import deflated_sharpe_ratio, sample_skewness, sample_kurtosis
closes, mem, reb = F.inputs("2026-09-04")
def run(cls, slip=F.DEFAULT_SLIPPAGE_BPS):
    o=F.run_purged_walk_forward(closes, F.make_momentum_signal(mem, reb, F.PARAMS), capital=F.CAPITAL,
        n_splits=F.N_SPLITS, holding_bars=F.HOLDING_BARS, embargo_bars=F.EMBARGO_BARS, instrument_class=cls,
        slippage_bps=slip, bars_per_year=F.TRADING_DAYS_PER_YEAR, warmup_bars=F.WARMUP_SESSIONS+21, per_instrument_trades=False)
    x=oos_selection_excess(o, F.CAPITAL, closes, mem).to_numpy(float)
    return o,x
def stats(x): return len(x), x.mean()/x.std(ddof=1), sample_skewness(list(x)), sample_kurtosis(list(x)), x.std(ddof=1)
o,x=run(IC.EQUITY_DELIVERY); n,sr,sk,ku,sd=stats(x); F_=o.test_fill_notional/F.CAPITAL/n
print('fixed warmup: n',n,'SR %.4f mean %.1f bps sd %.4f F %.4f'%(sr,x.mean()*1e4,sd,F_))
SR0=0.1544
P=lambda s,shift=0.0: deflated_sharpe_ratio(sr-(s-2)*F_/1e4/sd+shift,SR0,n,sk,ku)
def cross(shift,t=0.90):
    a,b=-20,80
    for _ in range(60):
        m=(a+b)/2; a,b=(m,b) if P(m,shift)>t else (a,m)
    return a
print('P@2 %.4f  P@10(stress) %.4f  crosses 0.90 at %.1f bps/side, 0.95 at %.1f'%(P(2),P(10),cross(0),cross(0,0.95)))
be=-0.0045/12.4/sd   # inferred: BE correction as a pure mean shift per observation
print('with BE -0.45%%/yr: P@2 %.4f P@10 %.4f crosses 0.90 at %.1f bps/side'%(P(2,be),P(10,be),cross(be)))
cls={c:(IC.EQUITY_ETF_DELIVERY if '_INF' in c else IC.EQUITY_DELIVERY) for c in closes.columns}
o2,x2=run(cls); n2,sr2,sk2,ku2,sd2=stats(x2)
print('ETF legs at ETF class: mean %.1f bps (delta %+.2f bps/obs) SR %.4f P %.4f vs %.4f'%(x2.mean()*1e4,(x2.mean()-x.mean())*1e4,sr2,deflated_sharpe_ratio(sr2,SR0,n2,sk2,ku2),P(2)))
