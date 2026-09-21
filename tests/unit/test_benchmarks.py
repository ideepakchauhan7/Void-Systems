from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.benchmarks import (
    equal_weight_universe_returns,
    held_period_returns,
    selection_excess,
)


def dates(n: int) -> pd.DatetimeIndex:
    return pd.bdate_range("2021-01-01", periods=n, freq="ME")


# --------------------------------------------------------------------------
# held-period returns
# --------------------------------------------------------------------------


def test_a_single_name_book_earns_that_name_s_return() -> None:
    index = dates(3)
    closes = pd.DataFrame({"a": [100.0, 110.0, 121.0]}, index=index)
    weights = {d: pd.Series({"a": 1.0}) for d in index}

    result = held_period_returns(closes, weights, list(index))

    assert result.loc[index[1]] == pytest.approx(0.10)
    assert result.loc[index[2]] == pytest.approx(0.10)


def test_weights_are_renormalised_so_a_half_weighted_book_is_not_half_invested() -> None:
    """The book's return is the return of what it HOLDS. A book split across two
    names at 0.5 each earns their average, not half of it."""
    index = dates(2)
    closes = pd.DataFrame({"a": [100.0, 120.0], "b": [100.0, 100.0]}, index=index)
    weights = {index[0]: pd.Series({"a": 0.5, "b": 0.5})}

    result = held_period_returns(closes, weights, list(index))

    assert result.loc[index[1]] == pytest.approx(0.10)


def test_a_name_missing_a_price_is_excluded_rather_than_counted_as_flat() -> None:
    """Treating a missing price as a zero return would invent a result the panel
    does not contain -- in either direction."""
    index = dates(2)
    closes = pd.DataFrame({"a": [100.0, 120.0], "gone": [100.0, np.nan]}, index=index)
    weights = {index[0]: pd.Series({"a": 0.5, "gone": 0.5})}

    result = held_period_returns(closes, weights, list(index))

    # The surviving name carries the whole book, not half of it.
    assert result.loc[index[1]] == pytest.approx(0.20)


def test_a_period_with_no_usable_names_is_dropped_not_zeroed() -> None:
    index = dates(2)
    closes = pd.DataFrame({"a": [100.0, np.nan]}, index=index)
    assert held_period_returns(closes, {index[0]: pd.Series({"a": 1.0})}, list(index)).empty


def test_the_final_rebalance_has_no_period_to_earn() -> None:
    """Positions set on the last date are never held, so they must not produce a
    return out of nothing."""
    index = dates(3)
    closes = pd.DataFrame({"a": [100.0, 110.0, 121.0]}, index=index)
    result = held_period_returns(closes, {d: pd.Series({"a": 1.0}) for d in index}, list(index))
    assert index[0] not in result.index and len(result) == 2


# --------------------------------------------------------------------------
# the equal-weight universe benchmark
# --------------------------------------------------------------------------


def test_the_benchmark_holds_every_member_equally() -> None:
    index = dates(2)
    closes = pd.DataFrame({"a": [100.0, 120.0], "b": [100.0, 100.0], "c": [100.0, 80.0]},
                          index=index)
    membership = pd.DataFrame(True, index=index, columns=closes.columns)

    result = equal_weight_universe_returns(closes, membership, list(index))

    assert result.loc[index[1]] == pytest.approx((0.20 + 0.0 - 0.20) / 3.0)


def test_a_non_member_is_not_in_the_benchmark() -> None:
    index = dates(2)
    closes = pd.DataFrame({"a": [100.0, 120.0], "excluded": [100.0, 300.0]}, index=index)
    membership = pd.DataFrame({"a": [True, True], "excluded": [False, False]}, index=index)

    result = equal_weight_universe_returns(closes, membership, list(index))

    assert result.loc[index[1]] == pytest.approx(0.20)


def test_the_benchmark_uses_the_strategy_s_own_rebalance_calendar() -> None:
    """A benchmark measured over different windows is not a benchmark. Skipping a
    date must compound the two periods, not drop one."""
    index = dates(3)
    closes = pd.DataFrame({"a": [100.0, 110.0, 121.0]}, index=index)
    membership = pd.DataFrame(True, index=index, columns=["a"])

    every = equal_weight_universe_returns(closes, membership, list(index))
    skipped = equal_weight_universe_returns(closes, membership, [index[0], index[2]])

    assert len(every) == 2 and len(skipped) == 1
    assert float(skipped.iloc[0]) == pytest.approx(0.21)


# --------------------------------------------------------------------------
# selection excess -- the number A2c was missing
# --------------------------------------------------------------------------


def test_a_book_that_matches_its_universe_shows_no_selection_value() -> None:
    series = pd.Series(np.linspace(0.01, 0.02, 24), index=dates(24))
    result = selection_excess(series, series.copy(), years=2.0)

    assert result.excess_annual == pytest.approx(0.0, abs=1e-12)
    assert result.mean_period_excess == pytest.approx(0.0)
    assert not result.significant


def test_a_book_beating_its_universe_every_period_is_significant() -> None:
    benchmark = pd.Series(np.full(36, 0.01), index=dates(36))
    book = benchmark + 0.005

    result = selection_excess(book, benchmark, years=3.0)

    assert result.excess_annual > 0.0
    assert result.mean_period_excess == pytest.approx(0.005)
    assert result.significant


def test_a_large_but_erratic_excess_is_not_significant() -> None:
    """The A2c case in miniature: a big average gap carried by a few periods is
    not evidence, and reporting only the annualised number would hide that."""
    rng = np.random.default_rng(4)
    benchmark = pd.Series(rng.normal(0.01, 0.05, 36), index=dates(36))
    excess = np.zeros(36)
    excess[:2] = 0.35                      # the whole gap lives in two months
    book = benchmark + excess

    result = selection_excess(book, benchmark, years=3.0)

    assert result.excess_annual > 0.05
    assert not result.significant


def test_only_periods_present_in_both_series_are_compared() -> None:
    book = pd.Series([0.02, 0.03, 0.04], index=dates(3))
    benchmark = pd.Series([0.01, 0.01], index=dates(3)[:2])

    result = selection_excess(book, benchmark, years=1.0)

    assert result.n_periods == 2


def test_degenerate_input_returns_zeros_rather_than_nonsense() -> None:
    empty = pd.Series(dtype=float)
    assert selection_excess(empty, empty, years=1.0).n_periods == 0
    assert selection_excess(pd.Series([0.1]), pd.Series([0.05]), years=0.0).excess_annual == 0.0


def test_annualisation_compounds_rather_than_scales() -> None:
    """Twelve months of +1% is +12.68% a year, not +12%."""
    monthly = pd.Series(np.full(12, 0.01), index=dates(12))
    flat = pd.Series(np.zeros(12), index=dates(12))

    result = selection_excess(monthly, flat, years=1.0)

    assert result.book_annual == pytest.approx(1.01 ** 12 - 1.0)
