import json, sys
import numpy as np, pandas as pd
sys.path.append("research")
sys.argv=[sys.argv[0], sys.argv[1]]
exec(open(sys.argv[1].replace("rel.json","a2mom_drawdown_calibration.py")).read().split("def main()")[0])
from data.research.momentum_slippage_sweep import CAPITAL
# rebuild net/universe exactly as the calibration does
notional = pit_notional_panel(PIT_PANEL_ROOT).loc[:PARENT_LAST_SESSION]
membership = select_universe(notional, UniverseParams(target_size=TARGET_SIZE))
rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index) if bool(membership.loc[d].any())])
closes, _ = load_closes_pit(PIT_PANEL_ROOT); closes = closes.loc[:PARENT_LAST_SESSION]; closes = closes.loc[:, closes.notna().any()]
membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
positions = momentum_positions(closes, membership, rebalances, DECLARED)
dates = [d for d in rebalances if d in positions.index and d in closes.index]
weights = {d: positions.loc[d][positions.loc[d] != 0.0] for d in dates}; weights = {d: w for d, w in weights.items() if not w.empty}
dates = [d for d in dates if d in weights]
uni_w = {d: pd.Series(1.0, index=membership.columns[membership.loc[d].to_numpy()]) for d in dates}
book = drift_returns(closes, weights, dates); universe = drift_returns(closes, uni_w, dates).reindex(book.index).fillna(0.0)
full = run_backtest(closes, make_momentum_signal(membership, rebalances, DECLARED)(closes, closes), instrument_class=InstrumentClass.EQUITY_DELIVERY, slippage_bps=2.0)
net = book - (full.costs / CAPITAL).reindex(book.index).fillna(0.0)
ex = (net - universe).to_numpy()
def p_rel(x, level, horizon=756, n=4000, block=21, seed=11):
    rng = np.random.default_rng(seed); hits = 0
    for _ in range(n):
        idx = []
        while len(idx) < horizon:
            s = rng.integers(0, len(x) - block); idx.extend(range(s, s + block))
        path = np.cumprod(1 + x[idx[:horizon]])
        tr = path[252:] / path[:-252] - 1
        hits += bool((tr <= level).any())
    return hits / n
out = {"mean_daily_excess": float(ex.mean()), "rel": []}
for lvl in (-0.10, -0.125, -0.15):
    out["rel"].append({"level": lvl, "p3y_edge_real": p_rel(ex, lvl), "p3y_edge_zero": p_rel(ex - ex.mean(), lvl)})
dl = net.to_numpy()
out["days_loss_ge"] = {str(k): int((dl <= -k).sum()) for k in (0.05, 0.06, 0.07, 0.08, 0.10)}
print(json.dumps(out, indent=1)); open(sys.argv[1], "w").write(json.dumps(out, indent=1))
