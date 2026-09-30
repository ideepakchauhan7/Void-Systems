"""MFT-023 -- stage-1 (research) vs stage-2 (paper / same-path) cost parity.

The desk has exactly one cost model. `void-systems/markets/strategies/costs/india_transaction_costs.h`
is the source of truth; `void-systems/research/data/research/india_costs.py` mirrors it
(`void-systems/tests/unit/test_india_costs.py` pins the mirror to the C++ binary); the paper
gateway charges it through `BacktestCostModel` (MFT-047), and
`prod_core_tests.cpp::test_paper_gateway_fee_model_matches_backtest_cost_model`
(MFT-056) locks the paper equity-intraday round trip to 3.54812 bps (4.02012 on Upstox brokerage, 3.99652 before MFT-183).

What nothing asserted until now is the OTHER end of the chain: that
`void-systems/research/data/research/bar_backtester.py::run_backtest` -- the stage-1 engine that
actually produces the evidence `alpha_candidate_ranker.py` gates on -- charges
the same round-trip bps as the paper gateway. `test_india_costs.py` exercises the
`india_costs` primitives directly; it never drives `run_backtest`, so a refactor
of `_cost_of_turnover` (its own docstring warns against vectorising the rupee
amounts, which would misprice per-order brokerage) could break parity while that
test stays green. If stage 1 and stage 2 disagree on cost, a research edge cannot
be compared to a paper session -- which is the whole point of the two-stage split.

These assertions are on the STATUTORY stack only. Slippage is passed as 0: the
paper gateway's fee model charges no slippage on a limit fill
(`paper_market_slippage_bps` is a separate and, for limit orders, inert knob --
CLAUDE.md 2026-09-05), and candles carry no quote to measure a spread from.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from data.research.bar_backtester import run_backtest
from data.research.india_costs import InstrumentClass, one_side, round_trip_bps


CPP_BINARY = Path("build/test_india_transaction_costs")
# Rs 10L per leg -- the notional the C++ binary prints and the one MFT-056's
# 3.54812 bps reference is computed at (4.02012 with Upstox brokerage; 3.99652 until MFT-183).
LEG_NOTIONAL = 1_000_000.0


def _bar_backtester_round_trip(
    notional: float, instrument_class: InstrumentClass
) -> pd.Series:
    """Drive a real flat -> long -> flat round trip through
    ``bar_backtester.run_backtest`` and return its per-bar cost series.

    Constant price => zero gross PnL, so ``net_pnl`` is exactly minus the
    statutory cost. Bar 1 is the buy leg, bar 2 the sell leg.
    """
    index = pd.RangeIndex(3)
    closes = pd.DataFrame({"SIM": [100.0, 100.0, 100.0]}, index=index)
    target = pd.DataFrame({"SIM": [0.0, notional, 0.0]}, index=index)

    result = run_backtest(
        closes, target, instrument_class=instrument_class, slippage_bps=0.0
    )
    assert result.gross_pnl.sum() == pytest.approx(0.0)
    assert float(result.net_pnl.sum()) == pytest.approx(-float(result.costs.sum()))
    return result.costs


def _round_trip_bps(notional: float, instrument_class: InstrumentClass) -> float:
    total_cost = float(_bar_backtester_round_trip(notional, instrument_class).sum())
    return total_cost / notional * 10_000.0


def test_bar_backtester_round_trip_matches_the_cost_mirror() -> None:
    """An identical synthetic round trip through ``run_backtest`` is charged the
    same bps as ``india_costs.round_trip_bps`` -- across every instrument class
    and at three notionals spanning the flat-fee brokerage crossover (the
    small-book regime where the 2026-09-06 brokerage correction bit)."""
    for cls in InstrumentClass:
        for notional in (LEG_NOTIONAL, 37_000.0, 10_000.0):
            got = _round_trip_bps(notional, cls)
            expected = round_trip_bps(notional, cls)
            assert got == pytest.approx(expected, abs=1e-3), (
                f"{cls.value} @ {notional:,.0f}: bar_backtester={got} "
                f"india_costs={expected}"
            )


def test_bar_backtester_charges_the_correct_side_per_leg() -> None:
    """Round-trip totals are symmetric in buy/sell, so a side flip in
    ``_cost_of_turnover`` would pass every total-cost check. This pins each leg:
    stamp duty is buy-side only, STT is sell-side only for intraday."""
    for cls in (InstrumentClass.EQUITY_INTRADAY, InstrumentClass.EQUITY_DELIVERY):
        costs = _bar_backtester_round_trip(LEG_NOTIONAL, cls)
        buy_leg, sell_leg = float(costs.iloc[1]), float(costs.iloc[2])
        assert buy_leg == pytest.approx(one_side(LEG_NOTIONAL, False, cls).total, abs=1e-6)
        assert sell_leg == pytest.approx(one_side(LEG_NOTIONAL, True, cls).total, abs=1e-6)


def test_bar_backtester_matches_the_mft056_paper_gateway_reference() -> None:
    """MFT-056 locked the paper gateway's equity-intraday round trip, now 3.54812 (Flattrade nil brokerage, MFT-186; 4.02012 on Upstox, 3.99652 before MFT-183)
    bps. Stage 1 must charge the same, or a stage-1 edge cannot be compared to a
    paper session."""
    assert _round_trip_bps(
        LEG_NOTIONAL, InstrumentClass.EQUITY_INTRADAY
    ) == pytest.approx(3.54812, abs=1e-4)


@pytest.mark.skipif(not CPP_BINARY.exists(), reason="C++ cost test binary not built")
def test_bar_backtester_round_trip_matches_the_cpp_source_of_truth() -> None:
    """Close the loop to ``void-systems/markets/strategies/costs/india_transaction_costs.h`` itself:
    an identical synthetic round trip through ``bar_backtester`` and through the
    C++ canonical schedule (which ``BacktestCostModel`` and the paper gateway
    both charge) agrees per class, within a rupee-rounding tolerance."""
    output = subprocess.run(
        [str(CPP_BINARY)], capture_output=True, text=True, timeout=60, check=True
    ).stdout
    match = re.search(
        r"round_trip_bps @ 10L/leg\s+intraday=([\d.]+)\s+futures=([\d.]+)\s+options=([\d.]+)"
        r"\s+delivery=([\d.]+)\s+comm_fut=([\d.]+)\s+comm_opt=([\d.]+)"
        r"\s+curr_fut=([\d.]+)\s+curr_opt=([\d.]+)",
        output,
    )
    assert match, f"could not parse C++ cost output:\n{output}"

    cpp = {
        InstrumentClass.EQUITY_INTRADAY: float(match.group(1)),
        InstrumentClass.EQUITY_FUTURES: float(match.group(2)),
        InstrumentClass.EQUITY_OPTIONS: float(match.group(3)),
        InstrumentClass.EQUITY_DELIVERY: float(match.group(4)),
        InstrumentClass.COMMODITY_FUTURES: float(match.group(5)),
        InstrumentClass.COMMODITY_OPTIONS: float(match.group(6)),
        InstrumentClass.CURRENCY_FUTURES: float(match.group(7)),
        InstrumentClass.CURRENCY_OPTIONS: float(match.group(8)),
    }
    for cls, cpp_bps in cpp.items():
        got = _round_trip_bps(LEG_NOTIONAL, cls)
        assert got == pytest.approx(cpp_bps, abs=1e-3), (
            f"{cls.value}: bar_backtester={got} cpp={cpp_bps} -- stage 1 has "
            "drifted from void-systems/markets/strategies/costs/india_transaction_costs.h"
        )
