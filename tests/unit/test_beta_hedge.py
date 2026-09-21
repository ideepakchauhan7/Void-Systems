from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.bar_backtester import resolve_instrument_classes, run_backtest
from data.research.beta_hedge import (
    DEFAULT_BETA,
    HEDGE_COLUMNS,
    MAX_ABS_BETA,
    book_beta,
    hedge_notional_schedule,
    hedge_positions,
    trailing_betas,
)
from data.research.india_costs import InstrumentClass, round_trip_bps


def sessions(n: int) -> pd.DatetimeIndex:
    return pd.bdate_range("2020-01-01", periods=n)


def index_walk(n: int, seed: int = 7, vol: float = 0.01) -> pd.Series:
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0, vol, n)
    return pd.Series(1000.0 * np.exp(np.cumsum(returns)), index=sessions(n))


# --------------------------------------------------------------------------
# beta estimation
# --------------------------------------------------------------------------


def test_a_name_that_is_exactly_the_index_has_beta_one() -> None:
    index = index_walk(400)
    closes = pd.DataFrame({"same": index.to_numpy()}, index=index.index)

    betas = trailing_betas(closes, index)

    assert betas["same"].dropna().to_numpy() == pytest.approx(1.0, abs=1e-9)


def test_a_levered_name_has_the_leverage_as_its_beta() -> None:
    """Built in return space rather than price space: doubling a price series does
    not double its beta, doubling its RETURNS does."""
    index = index_walk(400)
    doubled = pd.Series(
        1000.0 * np.exp(np.cumsum(2.0 * np.log(index / index.shift(1)).fillna(0.0))),
        index=index.index,
    )
    betas = trailing_betas(pd.DataFrame({"levered": doubled}), index)

    assert float(betas["levered"].dropna().iloc[-1]) == pytest.approx(2.0, rel=0.05)


def test_a_name_uncorrelated_with_the_index_has_beta_near_zero() -> None:
    index = index_walk(500, seed=1)
    independent = index_walk(500, seed=99)
    independent.index = index.index

    betas = trailing_betas(pd.DataFrame({"other": independent}), index)

    assert abs(float(betas["other"].dropna().mean())) < 0.25


def test_beta_uses_no_information_from_its_own_date_or_later() -> None:
    """The estimate applied on date t must not move when everything from t onward
    is replaced. This is the whole lookahead question for the hedge leg."""
    index = index_walk(400)
    closes = pd.DataFrame({"a": index_walk(400, seed=3).to_numpy()}, index=index.index)

    cut = 300
    tampered_index = index.copy()
    tampered_closes = closes.copy()
    tampered_index.iloc[cut:] *= 3.0
    tampered_closes.iloc[cut:] *= 0.2

    before = trailing_betas(closes, index)["a"].iloc[:cut]
    after = trailing_betas(tampered_closes, tampered_index)["a"].iloc[:cut]

    pd.testing.assert_series_equal(before, after)


def test_too_little_history_yields_no_estimate_rather_than_a_noisy_one() -> None:
    index = index_walk(40)
    betas = trailing_betas(pd.DataFrame({"a": index_walk(40, seed=5).to_numpy()}, index=index.index), index)
    assert betas["a"].notna().sum() == 0


def test_a_name_absent_for_much_of_the_window_gets_no_estimate() -> None:
    """The failure this bound exists for. Masking the index to a name's own
    sessions is what makes the regression well posed, and it is also what breaks
    when the name barely trades: the denominator is then the index's variance over
    a handful of quiet days."""
    index = index_walk(500)
    sparse = index.copy()
    keep = np.zeros(len(index), dtype=bool)
    keep[::3] = True                     # present one session in three
    sparse[~keep] = np.nan

    betas = trailing_betas(pd.DataFrame({"sparse": sparse}), index)

    assert betas["sparse"].notna().sum() == 0


def test_an_implausible_beta_is_discarded_rather_than_clipped() -> None:
    """Clipping would keep asserting the name is extreme; the truth is that the
    measurement failed and the caller should fall back to its default."""
    index = index_walk(400)
    wild = pd.Series(
        1000.0 * np.exp(np.cumsum(9.0 * np.log(index / index.shift(1)).fillna(0.0))),
        index=index.index,
    )

    betas = trailing_betas(pd.DataFrame({"wild": wild}), index)

    assert betas["wild"].notna().sum() == 0
    # And the bound is a bound, not a cap: nothing comes back sitting on it.
    assert not (betas["wild"].dropna().abs() == MAX_ABS_BETA).any()


def test_an_ordinary_high_beta_name_survives_the_bound() -> None:
    index = index_walk(400)
    aggressive = pd.Series(
        1000.0 * np.exp(np.cumsum(1.8 * np.log(index / index.shift(1)).fillna(0.0))),
        index=index.index,
    )
    betas = trailing_betas(pd.DataFrame({"aggressive": aggressive}), index)
    assert float(betas["aggressive"].dropna().iloc[-1]) == pytest.approx(1.8, rel=0.05)


def test_a_name_with_gaps_is_scored_against_the_index_on_its_own_sessions() -> None:
    """A name that did not trade on some sessions must not have its own moments
    taken over one set of dates and the index's over a larger one -- the ratio of
    those is not a beta of anything."""
    index = index_walk(500)
    gappy = index.copy()
    gappy.iloc[::20] = np.nan   # occasionally absent, but still inside MIN_BETA_SESSIONS

    betas = trailing_betas(pd.DataFrame({"gappy": gappy}), index)

    # Still a beta of one, because on the sessions it did trade it IS the index.
    assert float(betas["gappy"].dropna().iloc[-1]) == pytest.approx(1.0, abs=0.05)


# --------------------------------------------------------------------------
# book beta
# --------------------------------------------------------------------------


def test_book_beta_is_the_weighted_average() -> None:
    weights = pd.Series({"a": 0.5, "b": 0.5})
    betas = pd.Series({"a": 0.8, "b": 1.4})
    assert book_beta(weights, betas) == pytest.approx(1.1)


def test_an_unestimable_name_is_assumed_to_carry_full_market_exposure() -> None:
    """Dropping it would treat an unmeasured name as having NO market exposure,
    which under-hedges precisely the names least understood."""
    weights = pd.Series({"a": 0.5, "unknown": 0.5})
    betas = pd.Series({"a": 1.0, "unknown": float("nan")})
    assert book_beta(weights, betas) == pytest.approx(0.5 * 1.0 + 0.5 * DEFAULT_BETA)


def test_a_flat_book_has_no_beta_to_hedge() -> None:
    assert book_beta(pd.Series({"a": 0.0, "b": 0.0}), pd.Series({"a": 1.0, "b": 1.0})) == 0.0


# --------------------------------------------------------------------------
# hedge sizing
# --------------------------------------------------------------------------


def test_the_hedge_is_short_against_a_long_book() -> None:
    index = sessions(10)
    positions = pd.DataFrame(0.0, index=index, columns=["a", "b"])
    positions.loc[index[0]] = [500_000.0, 500_000.0]
    betas = pd.DataFrame(1.2, index=index, columns=["a", "b"])

    schedule = hedge_notional_schedule(positions, betas, pd.DatetimeIndex([index[0]]), mode="beta")

    assert schedule[index[0]] == pytest.approx(-1.2 * 1_000_000.0)


def test_unit_mode_ignores_beta_entirely() -> None:
    index = sessions(10)
    positions = pd.DataFrame(0.0, index=index, columns=["a"])
    positions.loc[index[0]] = [1_000_000.0]
    betas = pd.DataFrame(1.9, index=index, columns=["a"])

    schedule = hedge_notional_schedule(positions, betas, pd.DatetimeIndex([index[0]]), mode="unit")

    assert schedule[index[0]] == pytest.approx(-1_000_000.0)


def test_an_unknown_hedge_mode_is_refused() -> None:
    with pytest.raises(ValueError):
        hedge_notional_schedule(pd.DataFrame(), pd.DataFrame(), pd.DatetimeIndex([]), mode="whatever")


# --------------------------------------------------------------------------
# the roll: the reason there are two hedge columns
# --------------------------------------------------------------------------


def test_the_hedge_alternates_columns_so_a_roll_is_visible_as_turnover() -> None:
    index = sessions(30)
    dates = [index[0], index[10], index[20]]
    schedule = {date: -1_000_000.0 for date in dates}

    frame = hedge_positions(index, schedule)

    front, back = HEDGE_COLUMNS
    assert frame.loc[index[5], front] == pytest.approx(-1_000_000.0)
    assert frame.loc[index[5], back] == 0.0
    # After the first roll the exposure has moved to the other contract entirely.
    assert frame.loc[index[15], front] == 0.0
    assert frame.loc[index[15], back] == pytest.approx(-1_000_000.0)
    assert frame.loc[index[25], front] == pytest.approx(-1_000_000.0)


def test_net_hedge_exposure_is_continuous_across_a_roll() -> None:
    """The roll must cost money without changing the position -- if total exposure
    jumped at the swap, the alternation would be creating PnL rather than cost."""
    index = sessions(30)
    schedule = {index[0]: -1_000_000.0, index[10]: -1_000_000.0, index[20]: -1_000_000.0}

    total = hedge_positions(index, schedule).sum(axis=1)

    assert total.iloc[1:].to_numpy() == pytest.approx(-1_000_000.0)


def test_a_roll_is_charged_a_full_futures_round_trip() -> None:
    """The whole justification for two columns: modelled as one, a hedge of
    constant size shows zero turnover and rolls for free."""
    index = sessions(30)
    prices = pd.Series(1000.0, index=index)
    panel = pd.DataFrame({column: prices for column in HEDGE_COLUMNS})
    schedule = {index[0]: -1_000_000.0, index[10]: -1_000_000.0, index[20]: -1_000_000.0}

    positions = hedge_positions(index, schedule)
    result = run_backtest(
        panel, positions,
        instrument_class=InstrumentClass.EQUITY_FUTURES,
        slippage_bps=0.0,
    )

    # Two rolls after the initial open, each a close plus an open of the full
    # notional -- so two round trips beyond the entry.
    one_round_trip = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_FUTURES) / 10000.0 * 1_000_000.0
    rolls_only = float(result.costs.iloc[1:].sum())
    assert rolls_only == pytest.approx(2.0 * one_round_trip, rel=1e-6)


def test_a_single_column_hedge_would_have_rolled_for_free() -> None:
    """Pins the bug the two-column construction exists to avoid, so nobody
    'simplifies' it back."""
    index = sessions(30)
    prices = pd.Series(1000.0, index=index)
    single = pd.DataFrame({"hedge": [-1_000_000.0] * len(index)}, index=index)

    result = run_backtest(
        pd.DataFrame({"hedge": prices}), single,
        instrument_class=InstrumentClass.EQUITY_FUTURES, slippage_bps=0.0,
    )

    assert float(result.costs.iloc[1:].sum()) == 0.0


# --------------------------------------------------------------------------
# per-column cost classes
# --------------------------------------------------------------------------


def test_a_mixed_book_charges_each_leg_at_its_own_statutory_rate() -> None:
    index = sessions(5)
    panel = pd.DataFrame({"cash": 100.0, "hedge": 100.0}, index=index)
    positions = pd.DataFrame(0.0, index=index, columns=["cash", "hedge"])
    positions.iloc[0] = [1_000_000.0, -1_000_000.0]

    mixed = run_backtest(
        panel, positions,
        instrument_class={"cash": InstrumentClass.EQUITY_DELIVERY,
                          "hedge": InstrumentClass.EQUITY_FUTURES},
        slippage_bps=0.0,
    )
    all_delivery = run_backtest(
        panel, positions, instrument_class=InstrumentClass.EQUITY_DELIVERY, slippage_bps=0.0
    )

    # Futures are far cheaper than delivery, so pricing the hedge correctly must
    # come out strictly below charging the whole book at delivery rates.
    assert 0.0 < float(mixed.costs.sum()) < float(all_delivery.costs.sum())


def test_a_single_class_still_applies_to_every_column() -> None:
    resolved = resolve_instrument_classes(["a", "b", "c"], InstrumentClass.EQUITY_FUTURES)
    assert resolved == [InstrumentClass.EQUITY_FUTURES] * 3


def test_a_mapping_that_omits_a_column_is_refused_rather_than_defaulted() -> None:
    """Guessing would silently charge a futures hedge at cash-delivery rates, and
    the resulting number would look entirely plausible."""
    with pytest.raises(ValueError, match="missing"):
        resolve_instrument_classes(["a", "b"], {"a": InstrumentClass.EQUITY_DELIVERY})
