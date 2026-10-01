import sys, time
sys.path.insert(0, "/home/deepak/void-systems/research"); sys.path.insert(0, "/home/deepak/void-systems/intelligence")
import os; os.chdir("/home/deepak/void-systems")
import pandas as pd, numpy as np
from data.research import a2mom_fragility as F
from data.research.bar_backtester import purged_walk_forward_splits, period_returns
from data.research.momentum_study import oos_selection_excess
from data.research.benchmarks import equal_weight_universe_returns
out = {}
for end in ("2026-09-04", "2026-09-16"):
    t=time.time()
    closes, mem, reb = F.inputs(end)
    sp = purged_walk_forward_splits(len(closes), n_splits=F.N_SPLITS, holding_bars=F.HOLDING_BARS, embargo_bars=F.EMBARGO_BARS)
    edges = [closes.index[s.test_start] for s in sp]
    o = F.run_purged_walk_forward(closes, F.make_momentum_signal(mem, reb, F.PARAMS), capital=F.CAPITAL,
        n_splits=F.N_SPLITS, holding_bars=F.HOLDING_BARS, embargo_bars=F.EMBARGO_BARS,
        instrument_class=F.InstrumentClass.EQUITY_DELIVERY, slippage_bps=F.DEFAULT_SLIPPAGE_BPS,
        bars_per_year=F.TRADING_DAYS_PER_YEAR, warmup_bars=F.WARMUP_SESSIONS, per_instrument_trades=False)
    # sessions after previous month-end for each edge
    info=[]
    for e in edges:
        prev = reb[reb < e]
        k = closes.index.get_loc(e) - closes.index.get_loc(prev[-1]) if len(prev) else None
        info.append((str(e.date()), k))
    print(end, "edges(test_start, sessions after month-end):", info, "secs", round(time.time()-t))
    out[end] = (closes, mem, o)
    # continuous book
    pos = F.momentum_positions(closes, mem, reb, F.PARAMS)
    cont = F.run_backtest(closes, pos, instrument_class=F.InstrumentClass.EQUITY_DELIVERY, slippage_bps=F.DEFAULT_SLIPPAGE_BPS).net_pnl
    d = (o.test_net_pnl - cont.reindex(o.test_net_pnl.index)).abs()
    print("  WF vs continuous book daily pnl: max abs diff INR", round(float(d.max()),1), "days differing >1 INR:", int((d>1).sum()))
    bad = d[d>1]
    if len(bad): print("  first/last differing days", bad.index.min().date(), bad.index.max().date())
    pr = period_returns(o.test_net_pnl, F.CAPITAL, o.test_rebalance_dates)
    lens = [closes.index.get_loc(r.end)-closes.index.get_loc(r.start) for r in pr.itertuples()]
    print("  period lengths (sessions) <15:", [(str(r.start.date()), l) for r,l in zip(pr.itertuples(), lens) if l < 15])
