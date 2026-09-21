from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.beta_hedge import HEDGE_COLUMNS
from data.research.beta_hedged_momentum_study import (
    GRID,
    PRIOR_TRIALS,
    annualized_net_alpha_bps,
    label_for,
    make_hedged_signal,
)
from data.research.momentum_signal import MomentumParams

GROSS = 50_000_000.0
N_SESSIONS = 400
N_NAMES = 40


def panel_and_inputs(beta: float = 1.0) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DatetimeIndex]:
    """A panel of `N_NAMES` cash names plus the two hedge columns, with every name
    carrying a known beta against the index."""
    dates = pd.bdate_range("2020-01-01", periods=N_SESSIONS)
    rng = np.random.default_rng(11)

    index_returns = rng.normal(0.0004, 0.01, N_SESSIONS)
    index = pd.Series(1000.0 * np.exp(np.cumsum(index_returns)), index=dates)

    closes = pd.DataFrame(index=dates)
    for i in range(N_NAMES):
        idiosyncratic = rng.normal(0.0, 0.004, N_SESSIONS)
        # A deterministic drift per name so the cross-section has something to rank.
        drift = (i - N_NAMES / 2) * 0.0002
        returns = beta * index_returns + idiosyncratic + drift
        closes[f"name{i:02d}"] = 100.0 * np.exp(np.cumsum(returns))

    frame = closes.copy()
    for column in HEDGE_COLUMNS:
        frame[column] = index

    membership = pd.DataFrame(True, index=dates, columns=closes.columns)
    betas = pd.DataFrame(beta, index=dates, columns=closes.columns)
    rebalances = pd.DatetimeIndex(dates[120::21])
    return frame, membership, betas, rebalances


def positions_for(mode: str, beta: float = 1.0) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    frame, membership, betas, rebalances = panel_and_inputs(beta)
    params = MomentumParams(formation_months=3, skip_months=1,
                            construction="quintile", leg="longonly", gross_notional=GROSS)
    signal_fn = make_hedged_signal(membership, betas, rebalances, params, mode)
    return signal_fn(frame), rebalances


# --------------------------------------------------------------------------
# the book the composed signal actually builds
# --------------------------------------------------------------------------


def test_the_cash_leg_is_fully_long_and_the_hedge_is_short() -> None:
    positions, rebalances = positions_for("unit")
    row = positions.loc[rebalances[-1]]

    cash = row.drop(list(HEDGE_COLUMNS))
    hedge = row[list(HEDGE_COLUMNS)].sum()

    assert (cash >= 0.0).all()
    assert float(cash.sum()) == pytest.approx(GROSS, rel=1e-9)
    assert float(hedge) == pytest.approx(-GROSS, rel=1e-9)


def test_a_beta_of_one_and_a_unit_hedge_agree() -> None:
    """They should: `unit` is the special case `beta` collapses to when the book's
    beta really is one, so a difference here would mean one of them is wrong."""
    unit, rebalances = positions_for("unit", beta=1.0)
    estimated, _ = positions_for("beta", beta=1.0)

    date = rebalances[-1]
    assert float(estimated.loc[date, list(HEDGE_COLUMNS)].sum()) == pytest.approx(
        float(unit.loc[date, list(HEDGE_COLUMNS)].sum()), rel=1e-9
    )


def test_a_high_beta_book_is_hedged_proportionally_harder() -> None:
    low, rebalances = positions_for("beta", beta=0.6)
    high, _ = positions_for("beta", beta=1.5)

    date = rebalances[-1]
    assert float(low.loc[date, list(HEDGE_COLUMNS)].sum()) == pytest.approx(-0.6 * GROSS, rel=1e-6)
    assert float(high.loc[date, list(HEDGE_COLUMNS)].sum()) == pytest.approx(-1.5 * GROSS, rel=1e-6)


def test_unit_mode_hedges_the_same_amount_whatever_the_beta() -> None:
    """The point of carrying both modes: `unit` is deliberately blind to the
    estimate, so the grid can ask whether estimating is worth its own error."""
    positions, rebalances = positions_for("unit", beta=1.5)
    assert float(positions.loc[rebalances[-1], list(HEDGE_COLUMNS)].sum()) == pytest.approx(-GROSS, rel=1e-9)


def test_the_hedge_columns_never_receive_a_momentum_position() -> None:
    """They carry the index level, which would otherwise be ranked alongside the
    cash names and could be bought as a 'winner' by the momentum leg itself."""
    positions, _ = positions_for("beta")
    # Momentum sets only cash names; the hedge columns are short at every held
    # bar and never long.
    assert (positions[list(HEDGE_COLUMNS)] <= 0.0).all().all()


def test_the_hedge_rolls_between_the_two_columns_across_rebalances() -> None:
    positions, rebalances = positions_for("unit")
    front, back = HEDGE_COLUMNS

    live = [front if positions.loc[date, front] != 0.0 else back for date in rebalances]

    assert live[0] != live[1]
    assert len(set(live)) == 2


def test_net_hedge_exposure_does_not_jump_when_the_contract_rolls() -> None:
    positions, rebalances = positions_for("unit")
    total = positions[list(HEDGE_COLUMNS)].sum(axis=1)

    held = total.loc[rebalances[0]:]
    assert float(held.min()) == pytest.approx(-GROSS, rel=1e-9)
    assert float(held.max()) == pytest.approx(-GROSS, rel=1e-9)


def test_the_signal_returns_every_column_of_the_frame_it_was_given() -> None:
    """run_backtest reindexes onto the price frame's columns, so a signal that
    silently dropped one would have that name's exposure become zero rather than
    raise."""
    frame, membership, betas, rebalances = panel_and_inputs()
    params = MomentumParams(formation_months=3, skip_months=1,
                            construction="zscore", leg="longonly", gross_notional=GROSS)
    positions = make_hedged_signal(membership, betas, rebalances, params, "beta")(frame)

    assert list(positions.columns) == list(frame.columns)
    assert not positions.isna().any().any()


# --------------------------------------------------------------------------
# the figure this study is read on
# --------------------------------------------------------------------------


def test_annualized_alpha_is_per_year_not_per_sample() -> None:
    """A 1% return earned over exactly one year is 100 bps a year; the same rupees
    earned over two years is 50."""
    one_year = pd.Series(0.01 * GROSS / 252.0, index=pd.RangeIndex(252))
    two_years = pd.Series(0.01 * GROSS / 504.0, index=pd.RangeIndex(504))

    assert annualized_net_alpha_bps(one_year, GROSS) == pytest.approx(100.0, rel=1e-9)
    assert annualized_net_alpha_bps(two_years, GROSS) == pytest.approx(50.0, rel=1e-9)


def test_annualized_alpha_is_signed_and_guards_degenerate_input() -> None:
    assert annualized_net_alpha_bps(pd.Series([-1000.0] * 252), GROSS) < 0.0
    assert annualized_net_alpha_bps(pd.Series(dtype=float), GROSS) == 0.0
    assert annualized_net_alpha_bps(pd.Series([1.0]), 0.0) == 0.0


# --------------------------------------------------------------------------
# the declared grid
# --------------------------------------------------------------------------


def test_the_grid_is_declared_distinct_and_uniquely_labelled() -> None:
    assert len(GRID) == 12
    assert len(set(GRID)) == 12

    labels = {
        label_for(MomentumParams(formation_months=lookback[0], skip_months=lookback[1],
                                 construction=construction, leg="longonly"), mode)
        for lookback, construction, mode in GRID
    }
    assert len(labels) == 12


def test_the_prior_trial_count_covers_every_earlier_cell() -> None:
    """31 across A1/A3/A3b, 12 for A2, 6 for A1b, 9 each for A11 and A11b. If a
    study is added without updating this, every deflated Sharpe here is
    overstated."""
    assert PRIOR_TRIALS == 31 + 12 + 6 + 9 + 9
