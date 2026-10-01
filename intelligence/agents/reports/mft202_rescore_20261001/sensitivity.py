"""MFT-202 section 3-5: a2mom's cell at the 10 MFT-197 end dates, scored against the
pinned 2026-09-04 pool, at the executing broker's (Upstox) rates. Not documents.

    run    <end_date>       one cell, written to cells/<end_date>.json
    score  <pinned_ranking> the kill-criterion table from cells/*.json

Protocol: docs/mft_readiness/evidence/mft-202-rescore-protocol-2026-10-01.md.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from agents.research.alpha_statistics import deflated_sharpe_ratio
from data.research.liquid_universe import UniverseParams, select_universe
from data.research.momentum_signal import MomentumParams
from data.research.momentum_study import (
    book_diagnostics, information_coefficients, load_closes_pit, pit_notional_panel,
    rebalance_dates, run_cell, N_SPLITS)
from data.research.bar_backtester import DEFAULT_SLIPPAGE_BPS

OUT = Path(__file__).resolve().parent
END_DATES = ("2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30", "2026-05-31",
             "2026-06-30", "2026-07-31", "2026-08-31", "2026-09-04", "2026-09-16")
CAPITAL = 5_000_000.0
STRESS_BPS = 10.0
UPSTOX_PER_ORDER_INR = 20.0 * 1.18   # Rs 20 delivery brokerage + 18% GST, each side


def run(end: str) -> None:
    notional = pit_notional_panel(end=end)
    membership = select_universe(notional, UniverseParams(target_size=500))
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index) if bool(membership.loc[d].any())])
    closes, frames = load_closes_pit(end=end)
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    params = MomentumParams(formation_months=12, skip_months=1, construction="quintile",
                            leg="longonly", gross_notional=CAPITAL)
    document = run_cell(
        params, closes=closes, frames=frames, membership=membership, rebalances=rebalances,
        capital=CAPITAL, slippage_bps=DEFAULT_SLIPPAGE_BPS, n_splits=N_SPLITS,
        coefficients=information_coefficients(closes, membership, params, rebalances),
        diagnostics=book_diagnostics(params, closes=closes, membership=membership, rebalances=rebalances),
        point_in_time=True)
    keep = {k: document.get(k) for k in ("alpha_name", "deflation_series", "cost_sensitivity",
                                          "instruments_held", "sharpe_ratio", "rebalances")}
    (OUT / "cells").mkdir(exist_ok=True)
    (OUT / "cells" / f"{end}.json").write_text(json.dumps(keep, indent=1, default=str) + "\n")
    print(end, keep["deflation_series"]["sharpe_per_observation"], keep["deflation_series"]["n"])


def stressed(series: dict, cost: dict, benchmark: float, extra_bps: float) -> float:
    """The ranker's cost-stress shift (risk_cost_gates), at 10 bps + `extra_bps` a side."""
    shift = (max(0.0, STRESS_BPS + extra_bps - cost["slippage_bps_per_side"])
             * cost["fill_turnover_per_observation"] / 1e4 / series["std_per_observation"])
    return deflated_sharpe_ratio(series["sharpe_per_observation"] - shift, benchmark,
                                 series["n"], series["skewness"], series["kurtosis"])


def score(pinned: Path) -> dict:
    row = next(r for r in json.loads(pinned.read_text()) if r["alpha_name"] == "a2mom_12m1_quintile_longonly")
    benchmark = row["deflated_sharpe"]["benchmark_sharpe_from_selection_bias"]
    rows = []
    for end in END_DATES:
        cell = json.loads((OUT / "cells" / f"{end}.json").read_text())
        series, cost = cell["deflation_series"], cell["cost_sensitivity"]
        upstox = UPSTOX_PER_ORDER_INR / (CAPITAL / cell["instruments_held"]) * 1e4
        rows.append({
            "end_date": end, "n": series["n"], "sharpe_per_observation": round(series["sharpe_per_observation"], 4),
            "P": round(deflated_sharpe_ratio(series["sharpe_per_observation"], benchmark, series["n"],
                                             series["skewness"], series["kurtosis"]), 4),
            "P_stressed_flattrade": round(stressed(series, cost, benchmark, 0.0), 4),
            "upstox_bps_per_side": round(upstox, 2),
            "P_stressed_upstox": round(stressed(series, cost, benchmark, upstox), 4),
        })
    pinned_row = next(r for r in rows if r["end_date"] == "2026-09-04")
    below_087 = sum(r["P_stressed_upstox"] < 0.87 for r in rows)
    verdict = {
        "benchmark_sharpe": benchmark,
        "n_trials": row["deflated_sharpe"].get("n_trials_screened"),
        "n_trials_effective": row["deflated_sharpe"].get("n_trials_effective"),
        "pinned_P_stressed_upstox": pinned_row["P_stressed_upstox"],
        "end_dates_below_0_87": below_087,
        "kill": pinned_row["P_stressed_upstox"] < 0.90 or below_087 >= 6,
        "rows": rows,
    }
    (OUT / "kill_criterion.json").write_text(json.dumps(verdict, indent=1) + "\n")
    return verdict


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        print(json.dumps(score(Path(sys.argv[2])), indent=1))
