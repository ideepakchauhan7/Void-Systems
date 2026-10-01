#!/usr/bin/env python3
"""MFT-197: a2mom fragility, as pre-registered in
docs/mft_readiness/evidence/mft-197-2026-10-01.md (committed before any run).

A. The whole end-date distribution of the scored series (no endpoint selected),
   and the 2026-09-04 -> 2026-09-16 change split into window mechanics vs data.
B. The executable path: the whole book under the engine's portfolio locks
   (25% of capital below the persisted peak, 7% below the day's baseline;
   acknowledging re-bases both) and the -12.5% relative stop, under the declared
   post-freeze policies U / A1 / A5 / E1 / R.

Sensitivity only: writes intelligence/agents/reports/a2mom_fragility_20261001/.
Every a2mom piece is imported; no frozen source is edited.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "intelligence"))

from agents.research.alpha_statistics import deflated_sharpe_ratio, sample_kurtosis, sample_skewness  # noqa: E402
from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_SLIPPAGE_BPS, InstrumentClass, run_backtest, run_purged_walk_forward)
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_signal import MomentumParams, make_momentum_signal, momentum_positions  # noqa: E402
from data.research.momentum_study import (  # noqa: E402
    EMBARGO_BARS, HOLDING_BARS, N_SPLITS, TRADING_DAYS_PER_YEAR,
    daily_selection_excess, load_closes_pit, oos_selection_excess, pit_notional_panel, rebalance_dates)

# The MFT-197 study as pre-registered: the pre-MFT-202 warmup, unaligned folds, so
# its recorded outputs still reproduce. Not a measurement rule for new work.
WARMUP_SESSIONS = (12 + 1) * 21 + 5

OUT = Path("intelligence/agents/reports/a2mom_fragility_20261001")
CAPITAL = 5_000_000.0
PARAMS = MomentumParams(12, 1, "quintile", "longonly", gross_notional=CAPITAL)
END_DATES = ("2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30", "2026-05-31",
             "2026-06-30", "2026-07-31", "2026-08-31", "2026-09-04", "2026-09-16")
SR0 = 0.1445
DD_LOCK, DAY_LOCK, REL_STOP = 0.25, 0.07, -0.125
OOS_START = pd.Timestamp("2021-01-18")


def inputs(end: str):
    notional = pit_notional_panel(end=end)
    membership = select_universe(notional, UniverseParams(target_size=500))
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index) if bool(membership.loc[d].any())])
    closes, _ = load_closes_pit(end=end)
    return closes, membership.reindex(index=closes.index, columns=closes.columns).fillna(False), rebalances


def part_a() -> dict:
    rows, series = [], {}
    for end in END_DATES:
        closes, membership, rebalances = inputs(end)
        outcome = run_purged_walk_forward(
            closes, make_momentum_signal(membership, rebalances, PARAMS), capital=CAPITAL,
            n_splits=N_SPLITS, holding_bars=HOLDING_BARS, embargo_bars=EMBARGO_BARS,
            instrument_class=InstrumentClass.EQUITY_DELIVERY, slippage_bps=DEFAULT_SLIPPAGE_BPS,
            bars_per_year=TRADING_DAYS_PER_YEAR, warmup_bars=WARMUP_SESSIONS, per_instrument_trades=True)
        x = oos_selection_excess(outcome, CAPITAL, closes, membership).sort_index()
        v = x.to_numpy()
        sr = float(v.mean() / v.std(ddof=1))
        p = deflated_sharpe_ratio(sr, SR0, len(v), sample_skewness(list(v)), sample_kurtosis(list(v)))
        rows.append({"end": end, "n": len(v), "first_oos": str(x.index[0].date()), "last_oos": str(x.index[-1].date()),
                     "mean_bps": round(v.mean() * 1e4, 2), "t": round(sr * np.sqrt(len(v)), 3),
                     "sharpe_per_obs": round(sr, 4), "deflated_p": round(p, 4)})
        series[end] = x
        print(rows[-1], flush=True)
    a, b = series["2026-09-04"], series["2026-09-16"]
    shared = a.index.intersection(b.index)
    decomposition = {
        "dropped_at_start": {str(d.date()): round(float(a[d]) * 1e4, 2) for d in a.index.difference(b.index)},
        "added_at_end": {str(d.date()): round(float(b[d]) * 1e4, 2) for d in b.index.difference(a.index)},
        "shared_periods": len(shared),
        "shared_max_abs_change_bps": round(float((a[shared] - b[shared]).abs().max()) * 1e4, 6),
        "mean_bps_0904": round(a.mean() * 1e4, 2), "mean_bps_0916": round(b.mean() * 1e4, 2),
        "mean_bps_shared": round(a[shared].mean() * 1e4, 2),
    }
    return {"rows": rows, "decomposition_0904_to_0916": decomposition}


def lock_scan(pnl: pd.Series, start_after: pd.Timestamp, peak0: float) -> pd.Timestamp | None:
    """First close after `start_after` that breaches a lock, with the peak re-based to
    the equity at `start_after` (an acknowledgement) or `peak0` at the window start."""
    equity = CAPITAL + pnl.cumsum()
    after = equity[equity.index > start_after]
    peak, prev = peak0, (equity[equity.index <= start_after].iloc[-1] if (equity.index <= start_after).any() else CAPITAL)
    for day, value in after.items():
        if peak - value >= DD_LOCK * CAPITAL or prev - value >= DAY_LOCK * CAPITAL:
            return day
        peak, prev = max(peak, value), value
    return None


def simulate(closes, base: pd.DataFrame, rebalances, policy: str, window_start: pd.Timestamp):
    positions = base.copy()
    positions.loc[positions.index < window_start] = 0.0
    idx = positions.index
    locks, frozen, cursor, peak = [], 0, window_start - pd.Timedelta(days=1), CAPITAL

    def pnl_of(pos):
        return run_backtest(closes, pos, instrument_class=InstrumentClass.EQUITY_DELIVERY,
                            slippage_bps=DEFAULT_SLIPPAGE_BPS).net_pnl

    pnl = pnl_of(positions)
    while policy != "U":
        lock = lock_scan(pnl, cursor, peak)
        if lock is None:
            break
        locks.append(str(lock.date()))
        i = idx.get_loc(lock)
        if policy in ("A1", "A5", "R"):
            k = 5 if policy == "A5" else 1
            j = min(i + k, len(idx) - 1)
            positions.iloc[i + 1:j + 1] = positions.iloc[i].to_numpy()   # frozen: no trade
            frozen += j - i
        else:                                                           # E1: out until the next rebalance
            nxt = rebalances[rebalances > lock]
            j = idx.get_loc(nxt[0]) - 1 if len(nxt) else len(idx) - 1
            positions.iloc[i:j + 1] = 0.0
            frozen += j - i + 1
        pnl = pnl_of(positions)
        cursor = idx[j]
        peak = float(CAPITAL + pnl.cumsum().loc[cursor])                # acknowledgement re-bases the peak
    stop = None
    if policy == "R":
        excess = daily_selection_excess(SimpleNamespace(test_net_pnl=pnl, test_rebalance_dates=list(rebalances)),
                                        CAPITAL, closes, MEMBERSHIP)
        excess = excess[excess.index >= window_start]
        trailing = excess.rolling(252, min_periods=252).sum()
        breach = trailing[trailing < REL_STOP]
        if not breach.empty:
            stop = breach.index[0]
            positions.loc[positions.index >= stop] = 0.0
            pnl = pnl_of(positions)
    return pnl, positions, locks, frozen, stop


def metrics(pnl: pd.Series, universe_daily: pd.Series, window_start, positions) -> dict:
    p = pnl[pnl.index >= window_start]
    book = p / CAPITAL
    u = universe_daily.reindex(book.index).fillna(0.0)
    equity = book.cumsum()
    live = (positions.loc[book.index].abs().sum(axis=1) > 0)
    return {"annual_return_pct": round(book.mean() * TRADING_DAYS_PER_YEAR * 100, 2),
            "annual_selection_excess_pct": round((book - u).mean() * TRADING_DAYS_PER_YEAR * 100, 2),
            "max_drawdown_pct": round(float((equity.cummax() - equity).max()) * 100, 2),
            "worst_session_pct": round(float(book.min()) * 100, 2),
            "sessions": int(len(book)), "sessions_flat": int((~live).sum())}


def part_b() -> dict:
    global MEMBERSHIP
    closes, MEMBERSHIP, rebalances = inputs("2026-09-04")
    base = momentum_positions(closes, MEMBERSHIP, rebalances, PARAMS)
    u_pnl = run_backtest(closes, base, instrument_class=InstrumentClass.EQUITY_DELIVERY,
                         slippage_bps=DEFAULT_SLIPPAGE_BPS).net_pnl
    excess_u = daily_selection_excess(SimpleNamespace(test_net_pnl=u_pnl, test_rebalance_dates=list(rebalances)),
                                      CAPITAL, closes, MEMBERSHIP)
    universe_daily = (u_pnl / CAPITAL).reindex(excess_u.index) - excess_u
    first_signal = base.index[(base.abs().sum(axis=1) > 0).to_numpy()][0]
    out = {}
    for label, start in (("oos_2021_01_18", OOS_START), ("full_from_first_signal", first_signal)):
        out[label] = {"window_start": str(start.date())}
        for policy in ("U", "A1", "A5", "E1", "R"):
            pnl, pos, locks, frozen, stop = simulate(closes, base, rebalances, policy, start)
            out[label][policy] = {**metrics(pnl, universe_daily, start, pos), "locks": locks,
                                  "lock_count": len(locks), "sessions_frozen_or_out": frozen,
                                  "relative_stop_date": str(stop.date()) if stop is not None else None}
            print(label, policy, out[label][policy], flush=True)
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result = {"pre_registration": "docs/mft_readiness/evidence/mft-197-2026-10-01.md (commit a8d3f9144)",
              "part_a": part_a(), "part_b": part_b()}
    (OUT / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"wrote {OUT / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
