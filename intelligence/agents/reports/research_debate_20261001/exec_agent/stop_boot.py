# Block-bootstrap false-trigger probability of the -12.5% relative stop (scratch; nothing written to repo).
import sys, numpy as np, pandas as pd
from types import SimpleNamespace
sys.path[:0]=['research','intelligence']
from data.research import a2mom_fragility as fr
from data.research.bar_backtester import run_backtest, DEFAULT_SLIPPAGE_BPS, InstrumentClass
from data.research.momentum_signal import momentum_positions
S='/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/exec_agent/'
closes, mem, reb = fr.inputs("2026-09-04")
base = momentum_positions(closes, mem, reb, fr.PARAMS)
pnl = run_backtest(closes, base, instrument_class=InstrumentClass.EQUITY_DELIVERY, slippage_bps=DEFAULT_SLIPPAGE_BPS).net_pnl
ex = fr.daily_selection_excess(SimpleNamespace(test_net_pnl=pnl, test_rebalance_dates=list(reb)), fr.CAPITAL, closes, mem)
first = base.index[(base.abs().sum(axis=1) > 0).to_numpy()][0]
ex = ex[ex.index > first].dropna(); ex.to_pickle(S+'excess_daily.pkl')
print('daily excess', ex.index[0].date(), ex.index[-1].date(), len(ex), 'mean bps/day %.2f  ann %.2f%%  sd/day %.3f%%' % (ex.mean()*1e4, ex.mean()*252*100, ex.std()*100))
