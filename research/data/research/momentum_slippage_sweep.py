#!/usr/bin/env python3
"""MFT-132 -- slippage sensitivity of `a2mom_12m1_quintile_longonly`.

A MEASUREMENT MODULE. No candidate documents, no trial budget, same contract as
`earnings_forensics.py`: it prints, and writes one JSON only where `--out` says,
which must not be `research/data/analytics/` (the ranker reads that directory,
and a post-hoc slice there would be scored as a trial).

WHAT IS RE-RUN. The parent's declared cell exactly as A2d ran it
(`momentum_study.py --price-source pit --capital 5000000`): 12-1 quintile
long-only, PIT liquid-500, monthly rebalance, EQUITY_DELIVERY statutory costs.
Only `slippage_bps` moves, over 2 / 5 / 10 / 20 bps per side. 2.0 is the
parent's own value, so that row must reproduce the parent document.

WHY A SECOND "NET" EXCESS IS NEEDED. The parent's +1006.2 bps/yr selection
excess (`universe_benchmark`) is computed by `benchmarks.held_period_returns`,
which charges NO cost at all -- neither statutory nor slippage. Re-running the
cell at higher slippage leaves it exactly where it was. So each period's book
return is also charged the costs the backtester books for that period's
rebalance (statutory + slippage, per fill, at the real per-leg notional, over
capital), and the excess is recomputed on that. The equal-weighted universe
benchmark is still charged nothing, so the net excess is a LOWER bound: a real
passive hold also pays to follow membership changes.

PREDICTION, written before the first run. Turnover is ~3-4x capital a year, so
each bp of slippage per side costs ~3-7 bps/yr of excess. Net excess stays above
+8%/yr at 20 bps with t > 2.5; break-even slippage on the net excess is above
100 bps per side; net_edge_bps falls by ~2 bps per round trip per bp of
slippage and still clears the 178.48 bps hurdle at 20 bps.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import TRADING_DAYS_PER_YEAR, run_backtest  # noqa: E402
from data.research.benchmarks import (  # noqa: E402
    equal_weight_universe_returns,
    held_period_returns,
    selection_excess,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe  # noqa: E402
from data.research.momentum_signal import (  # noqa: E402
    MomentumParams,
    information_coefficients,
    make_momentum_signal,
    momentum_positions,
)
from data.research.momentum_study import (  # noqa: E402
    PIT_PANEL_ROOT,
    book_diagnostics,
    load_closes_pit,
    pit_notional_panel,
    run_cell,
)

CAPITAL = 5_000_000.0
TARGET_SIZE = 500
SLIPPAGE_LEVELS = (2.0, 5.0, 10.0, 20.0)
PARENT = "a2mom_12m1_quintile_longonly"
PARENT_FINGERPRINT = "03fd1c3ebf16"
PARENT_LAST_SESSION = pd.Timestamp("2026-09-04")
# Gate 1 hurdle at the parent's 69.2-session hold (evidence pack, Section 1).
NET_EDGE_HURDLE_BPS = 178.48
DECLARED = MomentumParams(formation_months=12, skip_months=1, construction="quintile",
                          leg="longonly", gross_notional=CAPITAL)


def period_costs(costs: pd.Series, dates: list[pd.Timestamp]) -> pd.Series:
    """Cost booked on bars [current, following), keyed by `following` like
    `held_period_returns`: the rebalance at `current` pays for the period it opens."""
    out = {following: float(costs[(costs.index >= current) & (costs.index < following)].sum())
           for current, following in zip(dates[:-1], dates[1:])}
    return pd.Series(out, dtype=float)


def break_even(levels: list[float], values: list[float], target: float = 0.0) -> float | None:
    """Slippage where a quantity linear in slippage reaches `target`, fitted on
    the measured levels. Beyond the swept range it is an extrapolation."""
    slope, intercept = np.polyfit(levels, values, 1)
    return None if slope >= 0.0 else float((target - intercept) / slope)


def sweep(pit_root: Path) -> dict[str, Any]:
    # The PIT panel was rebuilt 2026-09-19 through 2026-09-18, adding sessions and
    # newly listed entities. Cut both panels at the parent's last session and keep
    # only entities with a price by then, or the universe is not the parent's.
    notional = pit_notional_panel(pit_root).loc[:PARENT_LAST_SESSION]
    membership = select_universe(notional, UniverseParams(target_size=TARGET_SIZE))
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])
    closes, frames = load_closes_pit(pit_root)
    closes = closes.loc[:PARENT_LAST_SESSION]
    closes = closes.loc[:, closes.notna().any()]
    frames = {name: frames[name].loc[:PARENT_LAST_SESSION] for name in closes.columns
              if name in frames}
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)

    coefficients = information_coefficients(closes, membership, DECLARED, rebalances)
    diagnostics = book_diagnostics(DECLARED, closes=closes, membership=membership,
                                   rebalances=rebalances)

    # The gross book and universe series behind `universe_benchmark`, rebuilt the
    # way `book_diagnostics` builds them so the costs can be charged against them.
    positions = momentum_positions(closes, membership, rebalances, DECLARED)
    dates = [d for d in rebalances if d in positions.index and d in closes.index]
    weights = {d: positions.loc[d][positions.loc[d] != 0.0] for d in dates}
    weights = {d: w for d, w in weights.items() if not w.empty}
    dates = [d for d in dates if d in weights]
    book = held_period_returns(closes, weights, dates)
    universe = equal_weight_universe_returns(closes, membership, dates)
    years = (dates[-1] - dates[0]).days / 365.25
    gross = selection_excess(book, universe, years=years)
    full_positions = make_momentum_signal(membership, rebalances, DECLARED)(closes, closes)

    rows: list[dict[str, Any]] = []
    for slippage in SLIPPAGE_LEVELS:
        document = run_cell(
            DECLARED, closes=closes, frames=frames, membership=membership,
            rebalances=rebalances, capital=CAPITAL, slippage_bps=slippage, n_splits=5,
            coefficients=coefficients, diagnostics=diagnostics, point_in_time=True,
        )
        full = run_backtest(closes, full_positions,
                            instrument_class=InstrumentClass.EQUITY_DELIVERY,
                            slippage_bps=slippage)
        charged = period_costs(full.costs, dates) / CAPITAL
        net = selection_excess(book - charged.reindex(book.index).fillna(0.0), universe,
                               years=years)
        turnover_per_year = float(full.turnover.sum()) / CAPITAL / (
            (closes.index[-1] - closes.index[0]).days / 365.25)
        rows.append({
            "slippage_bps_per_side": slippage,
            "universe_fingerprint": document["study"]["universe_fingerprint"],
            "net_edge_bps_per_round_trip": round(float(document["net_edge_bps"]), 2),
            "clears_net_edge_hurdle": float(document["net_edge_bps"]) > NET_EDGE_HURDLE_BPS,
            "test_sharpe": round(float(document["walk_forward"]["test_sharpe"]), 3),
            "train_sharpe": round(float(document["walk_forward"]["train_sharpe"]), 3),
            "round_trips": document.get("round_trips"),
            "total_test_pnl_inr": round(float(document["total_pnl"]), 0),
            "cost_drag_bps_per_year": round(float(charged.mean()) * 12.0 * 1e4, 1),
            "net_excess_bps_per_year": round(net.excess_annual * 1e4, 1),
            "net_mean_monthly_excess_bps": round(net.mean_period_excess * 1e4, 2),
            "net_t_stat": round(net.t_stat, 3),
            "n_periods": net.n_periods,
            "one_way_turnover_x_capital_per_year": round(turnover_per_year, 2),
        })

    levels = [r["slippage_bps_per_side"] for r in rows]
    monthly = [r["net_mean_monthly_excess_bps"] for r in rows]
    t_stats = [r["net_t_stat"] for r in rows]
    edges = [r["net_edge_bps_per_round_trip"] for r in rows]
    return {
        "alpha_name": PARENT,
        "measurement": "MFT-132 slippage sensitivity; not a candidate, spends no trial budget",
        "generated_at": pd.Timestamp.now(tz="Asia/Kolkata").isoformat(timespec="seconds"),
        "capital_inr": CAPITAL,
        "parent_fingerprint": PARENT_FINGERPRINT,
        "gross_selection_excess": {
            "excess_bps_per_year": round(gross.excess_annual * 1e4, 1),
            "t_stat": round(gross.t_stat, 3),
            "n_periods": gross.n_periods,
            "note": "benchmarks.selection_excess as in the parent: no cost charged",
        },
        "levels": rows,
        "break_even_slippage_bps_per_side": {
            "net_excess_zero": break_even(levels, monthly),
            "net_excess_t_2": break_even(levels, t_stats, target=2.0),
            "net_edge_hurdle": break_even(levels, edges, target=NET_EDGE_HURDLE_BPS),
            "net_edge_zero": break_even(levels, edges),
            "basis": "linear fit over the four swept levels; values beyond 20 bps are extrapolated",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--out", type=Path, default=None,
                        help="JSON output path; never under research/data/analytics/")
    args = parser.parse_args(argv)
    if args.out is not None and "data/analytics" in args.out.resolve().as_posix():
        parser.error("a sensitivity sweep must not be written where the ranker reads candidates")

    result = sweep(args.pit_root)
    for row in result["levels"]:
        if row["universe_fingerprint"] != PARENT_FINGERPRINT:
            print(f"FINGERPRINT MISMATCH {row['universe_fingerprint']} != {PARENT_FINGERPRINT}",
                  file=sys.stderr)
            return 1

    gross = result["gross_selection_excess"]
    print(f"{PARENT} at INR {CAPITAL:,.0f}, fingerprint {PARENT_FINGERPRINT}")
    print(f"gross selection excess (parent basis): {gross['excess_bps_per_year']:+.1f} bps/yr "
          f"t={gross['t_stat']:+.3f} n={gross['n_periods']}")
    header = (f"{'slip':>6}{'edge/RT':>10}{'test SR':>9}{'drag/yr':>10}"
              f"{'net xs/yr':>11}{'net t':>8}{'turn/yr':>9}")
    print(header + "\n" + "-" * len(header))
    for r in result["levels"]:
        print(f"{r['slippage_bps_per_side']:>6.1f}{r['net_edge_bps_per_round_trip']:>10.2f}"
              f"{r['test_sharpe']:>9.3f}{r['cost_drag_bps_per_year']:>10.1f}"
              f"{r['net_excess_bps_per_year']:>11.1f}{r['net_t_stat']:>8.3f}"
              f"{r['one_way_turnover_x_capital_per_year']:>9.2f}")
    print("break-even slippage (bps/side):",
          json.dumps({k: (round(v, 1) if isinstance(v, float) else v)
                      for k, v in result["break_even_slippage_bps_per_side"].items()}))
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
