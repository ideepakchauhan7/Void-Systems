import sys
sys.path.insert(0, "/home/deepak/void-systems/research"); sys.path.insert(0, "/home/deepak/void-systems/intelligence")
import os; os.chdir("/home/deepak/void-systems")
import pandas as pd, numpy as np
from data.research import a2mom_fragility as F
from data.research.momentum_study import oos_selection_excess, daily_selection_excess
from agents.research.alpha_statistics import deflated_sharpe_ratio, sample_kurtosis, sample_skewness
from types import SimpleNamespace
for end in ("2026-09-04", "2026-09-16", "2026-03-31"):
    closes, mem, reb = F.inputs(end)
    o = F.run_purged_walk_forward(closes, F.make_momentum_signal(mem, reb, F.PARAMS), capital=F.CAPITAL,
        n_splits=F.N_SPLITS, holding_bars=F.HOLDING_BARS, embargo_bars=F.EMBARGO_BARS,
        instrument_class=F.InstrumentClass.EQUITY_DELIVERY, slippage_bps=F.DEFAULT_SLIPPAGE_BPS,
        bars_per_year=F.TRADING_DAYS_PER_YEAR, warmup_bars=F.WARMUP_SESSIONS, per_instrument_trades=False)
    pos = F.momentum_positions(closes, mem, reb, F.PARAMS)
    res = F.run_backtest(closes, pos, instrument_class=F.InstrumentClass.EQUITY_DELIVERY, slippage_bps=F.DEFAULT_SLIPPAGE_BPS)
    cont = res.net_pnl.reindex(o.test_net_pnl.index)
    diff = o.test_net_pnl - cont
    flat = o.test_net_pnl[diff.abs() > 1]
    print(end, "differing days", len(flat), "WF pnl on them (INR, sum abs)", round(float(flat.abs().sum()),0),
          "continuous pnl on them (bps of capital)", round(float(cont[diff.abs()>1].sum()/F.CAPITAL*1e4),1))
    # month-end-aligned scoring of the SAME OOS window, continuous book (repair candidate)
    first = o.test_rebalance_dates[0]
    starts = [d for d in reb if d >= first and d < o.test_net_pnl.index[-1]]
    fake = SimpleNamespace(test_net_pnl=cont, test_rebalance_dates=starts)
    def score(x):
        v = x.to_numpy(); sr = v.mean()/v.std(ddof=1)
        return len(v), round(v.mean()*1e4,1), round(sr,4), round(deflated_sharpe_ratio(sr, F.SR0, len(v), sample_skewness(list(v)), sample_kurtosis(list(v))),4)
    print("  WF as scored:", score(oos_selection_excess(o, F.CAPITAL, closes, mem)))
    print("  aligned, same window, continuous book:", score(oos_selection_excess(fake, F.CAPITAL, closes, mem)))
    # WF book but month-end partition only (isolates partition vs flat days)
    fake2 = SimpleNamespace(test_net_pnl=o.test_net_pnl, test_rebalance_dates=starts)
    print("  WF book, month-end partition:", score(oos_selection_excess(fake2, F.CAPITAL, closes, mem)))
