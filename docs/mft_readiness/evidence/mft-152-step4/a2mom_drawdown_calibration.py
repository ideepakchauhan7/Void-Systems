"""Risk calibration for the a2mom portfolio profile (MFT-152 step 4 / MFT-153).

A measurement, not a study: no document, no trial. Rebuilds the parent's declared
cell exactly (the MFT-132 sweep's construction, cut at the parent's last session),
then derives DAILY book and universe returns with weights drifting between monthly
rebalances, charges each rebalance's statutory + 2 bps slippage cost on its day,
and measures what candidate stop levels would have done.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append("research")
from data.research.bar_backtester import run_backtest  # noqa: E402
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe  # noqa: E402
from data.research.momentum_signal import make_momentum_signal, momentum_positions  # noqa: E402
from data.research.momentum_slippage_sweep import CAPITAL, DECLARED, PARENT_LAST_SESSION, TARGET_SIZE  # noqa: E402
from data.research.momentum_study import PIT_PANEL_ROOT, load_closes_pit, pit_notional_panel  # noqa: E402

OUT = Path(sys.argv[1])


def drift_returns(closes: pd.DataFrame, weights: dict, dates: list) -> pd.Series:
    """Daily returns of a book set to `weights[d]` at each rebalance close d and left
    to drift until the next. A name with no price mid-period keeps its last value."""
    out = []
    for k, d in enumerate(dates):
        end = dates[k + 1] if k + 1 < len(dates) else closes.index[-1]
        w = weights[d]
        window = closes.loc[d:end, w.index].ffill()
        rel = window / window.iloc[0]
        value = (rel * w.values).sum(axis=1) / float(w.sum())
        out.append(value.pct_change().iloc[1:])
    return pd.concat(out)


def max_drawdown(r: pd.Series) -> tuple[float, pd.Timestamp, pd.Timestamp]:
    equity = (1 + r).cumprod()
    dd = equity / equity.cummax() - 1
    trough = dd.idxmin()
    peak = equity.loc[:trough].idxmax()
    return float(dd.min()), peak, trough


def first_breach(r: pd.Series, level: float) -> pd.Timestamp | None:
    equity = (1 + r).cumprod()
    dd = equity / equity.cummax() - 1
    hit = dd[dd <= -level]
    return None if hit.empty else hit.index[0]


def block_bootstrap_hit_prob(r: np.ndarray, level: float, horizon: int, n: int = 4000,
                             block: int = 21, seed: int = 7) -> float:
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(n):
        idx = []
        while len(idx) < horizon:
            s = rng.integers(0, len(r) - block)
            idx.extend(range(s, s + block))
        path = np.cumprod(1 + r[idx[:horizon]])
        if (path / np.maximum.accumulate(path) - 1).min() <= -level:
            hits += 1
    return hits / n


def main() -> None:
    notional = pit_notional_panel(PIT_PANEL_ROOT).loc[:PARENT_LAST_SESSION]
    membership = select_universe(notional, UniverseParams(target_size=TARGET_SIZE))
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index) if bool(membership.loc[d].any())])
    closes, _ = load_closes_pit(PIT_PANEL_ROOT)
    closes = closes.loc[:PARENT_LAST_SESSION]
    closes = closes.loc[:, closes.notna().any()]
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)

    positions = momentum_positions(closes, membership, rebalances, DECLARED)
    dates = [d for d in rebalances if d in positions.index and d in closes.index]
    weights = {d: positions.loc[d][positions.loc[d] != 0.0] for d in dates}
    weights = {d: w for d, w in weights.items() if not w.empty}
    dates = [d for d in dates if d in weights]
    uni_w = {d: pd.Series(1.0, index=membership.columns[membership.loc[d].to_numpy()]) for d in dates}

    book = drift_returns(closes, weights, dates)
    universe = drift_returns(closes, uni_w, dates).reindex(book.index).fillna(0.0)
    full = run_backtest(closes, make_momentum_signal(membership, rebalances, DECLARED)(closes, closes),
                        instrument_class=InstrumentClass.EQUITY_DELIVERY, slippage_bps=2.0)
    cost = (full.costs / CAPITAL).reindex(book.index).fillna(0.0)
    net = book - cost
    excess = net - universe
    years = (net.index[-1] - net.index[0]).days / 365.25

    res: dict = {"sessions": len(net), "first": str(net.index[0].date()), "last": str(net.index[-1].date()),
                 "years": round(years, 2)}
    ann = lambda s: float((1 + s).prod() ** (1 / years) - 1)
    res["cagr_book_net"] = round(ann(net), 4)
    res["cagr_universe"] = round(ann(universe), 4)
    res["daily_vol_book"] = round(float(net.std()), 5)
    res["daily_vol_universe"] = round(float(universe.std()), 5)
    res["ann_tracking_error"] = round(float(excess.std() * np.sqrt(252)), 4)
    mdd, p, t = max_drawdown(net)
    umdd, up, ut = max_drawdown(universe)
    res["max_drawdown_book"] = {"dd": round(mdd, 4), "peak": str(p.date()), "trough": str(t.date())}
    res["max_drawdown_universe"] = {"dd": round(umdd, 4), "peak": str(up.date()), "trough": str(ut.date())}
    res["max_drawdown_excess_curve"] = round(max_drawdown(excess)[0], 4)
    # universe drawdown over the book's worst episode: how much of it was the market
    res["universe_move_in_book_worst_episode"] = round(float((1 + universe.loc[p:t]).prod() - 1), 4)

    # Drawdown episodes deeper than 10%, with the universe over the same window.
    equity = (1 + net).cumprod()
    dd = equity / equity.cummax() - 1
    episodes, in_ep, start = [], False, None
    for d, v in dd.items():
        if not in_ep and v <= -0.10:
            in_ep, start = True, equity.loc[:d].idxmax()
        if in_ep and v == 0.0:
            seg = dd.loc[start:d]
            episodes.append({"peak": str(start.date()), "trough": str(seg.idxmin().date()),
                             "recovered": str(d.date()), "dd": round(float(seg.min()), 4),
                             "universe_same_window": round(float((1 + universe.loc[start:seg.idxmin()]).prod() - 1), 4)})
            in_ep = False
    if in_ep:
        seg = dd.loc[start:]
        episodes.append({"peak": str(start.date()), "trough": str(seg.idxmin().date()), "recovered": None,
                         "dd": round(float(seg.min()), 4),
                         "universe_same_window": round(float((1 + universe.loc[start:seg.idxmin()]).prod() - 1), 4)})
    res["episodes_over_10pct"] = episodes

    # Candidate absolute stops: historical first breach, and bootstrap odds of a
    # breach within 1 and 3 years if the edge is real (net) or zero (net minus its
    # mean excess, i.e. the universe path plus the book's own tracking noise).
    zero_edge = (net - float(excess.mean())).to_numpy()
    stops = []
    for level in (0.10, 0.15, 0.20, 0.25, 0.30, 0.35):
        fb = first_breach(net, level)
        stops.append({
            "level": level,
            "first_historical_breach": None if fb is None else str(fb.date()),
            "cagr_if_stopped_and_never_reentered": None if fb is None else round(
                float((1 + net.loc[:fb]).prod() ** (1 / years) - 1), 4),
            "p_breach_1y_edge_real": round(block_bootstrap_hit_prob(net.to_numpy(), level, 252), 3),
            "p_breach_3y_edge_real": round(block_bootstrap_hit_prob(net.to_numpy(), level, 756), 3),
            "p_breach_1y_edge_zero": round(block_bootstrap_hit_prob(zero_edge, level, 252), 3),
            "p_breach_3y_edge_zero": round(block_bootstrap_hit_prob(zero_edge, level, 756), 3),
        })
    res["absolute_stops"] = stops

    # Single-day loss distribution for the malfunction circuit.
    q = net.quantile([0.001, 0.005, 0.01])
    res["daily_loss_quantiles"] = {str(k): round(float(v), 4) for k, v in q.items()}
    res["worst_days"] = [{"date": str(d.date()), "ret": round(float(v), 4),
                          "universe": round(float(universe.loc[d]), 4)} for d, v in net.nsmallest(5).items()]
    for k in (4, 5, 6):
        thr = k * float(net.std())
        res[f"days_beyond_{k}sigma"] = {"threshold": round(thr, 4), "count": int((net <= -thr).sum())}

    # Relative stop already proposed (MFT-153): trailing-252-session excess < -10%.
    trailing = (1 + excess).rolling(252).apply(np.prod, raw=True) - 1
    res["relative_stop_minus10_historical_breaches"] = [str(d.date()) for d in trailing[trailing <= -0.10].index[:1]]
    res["worst_trailing_12m_excess"] = round(float(trailing.min()), 4)
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
