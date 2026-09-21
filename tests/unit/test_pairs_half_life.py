from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.bar_backtester import run_portfolio_walk_forward, signal_half_life_bars
from data.research.pairs_signal import (
    MIN_STATIONARY_FRACTION,
    PairsParams,
    make_pairs_signal,
    portfolio_half_life_bars,
)

N = 600
RNG = np.random.default_rng(11)


def sessions(n: int = N) -> pd.DatetimeIndex:
    return pd.bdate_range("2018-01-01", periods=n)


def random_walk(seed: int, n: int = N, vol: float = 0.012) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 100.0 * np.exp(np.cumsum(rng.normal(0.0, vol, n)))


def ou(seed: int, n: int = N, phi: float = 0.90, sigma: float = 0.02) -> np.ndarray:
    """A stationary AR(1) series -- the thing a cointegrated spread looks like."""
    rng = np.random.default_rng(seed)
    out = np.zeros(n)
    for i in range(1, n):
        out[i] = phi * out[i - 1] + rng.normal(0.0, sigma)
    return out


def cointegrated_pair(seed: int, phi: float = 0.90) -> tuple[np.ndarray, np.ndarray]:
    """left/right whose LOG SPREAD is a stationary AR(1), so the pair genuinely
    reverts and its half-life is -ln2/ln(phi)."""
    right = random_walk(seed)
    left = right * np.exp(ou(seed + 500, phi=phi))
    return left, right


def frame(columns: dict[str, np.ndarray]) -> pd.DataFrame:
    return pd.DataFrame(columns, index=sessions())


# --------------------------------------------------------------------------
# a single pair
# --------------------------------------------------------------------------


def test_a_cointegrated_pair_reports_a_half_life_near_the_truth() -> None:
    left, right = cointegrated_pair(1, phi=0.90)
    closes = frame({"L": left, "R": right})

    half_life, detail = portfolio_half_life_bars(closes, [("L", "R")])

    expected = -np.log(2.0) / np.log(0.90)   # ~6.6 bars
    assert half_life == pytest.approx(expected, rel=0.35)
    assert detail["pairs_with_demonstrable_half_life"] == 1


def test_a_slower_pair_reports_a_longer_half_life() -> None:
    fast, _ = portfolio_half_life_bars(frame(dict(zip(("L", "R"), cointegrated_pair(2, phi=0.85)))),
                                       [("L", "R")])
    slow, _ = portfolio_half_life_bars(frame(dict(zip(("L", "R"), cointegrated_pair(2, phi=0.97)))),
                                       [("L", "R")])
    assert fast is not None and slow is not None and slow > fast


def test_two_independent_random_walks_have_no_half_life() -> None:
    """The failure the Dickey-Fuller guard exists for: a random-walk spread
    samples phi just inside (0,1) and would otherwise report a confident
    half-life for a series with no mean to revert to."""
    closes = frame({"L": random_walk(3), "R": random_walk(4)})

    half_life, detail = portfolio_half_life_bars(closes, [("L", "R")])

    assert half_life is None
    assert detail["pairs_with_demonstrable_half_life"] == 0
    assert "no reversion horizon" in str(detail["half_life_basis"])


# --------------------------------------------------------------------------
# the book: the rule that stops a stationary minority carrying the gate
# --------------------------------------------------------------------------


def test_a_book_that_mostly_reverts_reports_the_median() -> None:
    columns, pairs = {}, []
    for i in range(4):
        left, right = cointegrated_pair(10 + i, phi=0.90)
        columns[f"L{i}"], columns[f"R{i}"] = left, right
        pairs.append((f"L{i}", f"R{i}"))
    closes = frame(columns)

    half_life, detail = portfolio_half_life_bars(closes, pairs)

    per_pair = [v for v in detail["per_pair_half_life_bars"].values() if v is not None]
    # The detail dict rounds to two places; the returned figure does not.
    assert half_life == pytest.approx(float(np.median(per_pair)), abs=0.01)
    assert detail["stationary_fraction"] >= MIN_STATIONARY_FRACTION


def test_a_book_that_mostly_does_not_revert_reports_nothing() -> None:
    """A median over the stationary minority would describe a fraction of the
    book and let the gate pass on a collection of random walks."""
    columns, pairs = {}, []
    left, right = cointegrated_pair(20, phi=0.90)
    columns["L0"], columns["R0"] = left, right
    pairs.append(("L0", "R0"))
    for i in range(1, 5):                       # four random-walk pairs
        columns[f"L{i}"], columns[f"R{i}"] = random_walk(30 + i), random_walk(60 + i)
        pairs.append((f"L{i}", f"R{i}"))
    closes = frame(columns)

    half_life, detail = portfolio_half_life_bars(closes, pairs)

    assert detail["pairs_with_demonstrable_half_life"] >= 1   # one really does revert
    assert detail["stationary_fraction"] < MIN_STATIONARY_FRACTION
    assert half_life is None


def test_the_stationary_threshold_is_what_decides_it() -> None:
    """Same book, two thresholds: the rule is doing the work, not the data.

    Calibrated off the book's own measured fraction rather than an assumed one.
    A Dickey-Fuller test at 5% rejects a genuine random walk about once in
    twenty, so hard-coding which pairs 'should' revert makes the test depend on
    the seed rather than on the rule under test."""
    columns, pairs = {}, []
    for i in range(4):
        left, right = cointegrated_pair(40 + i, phi=0.90)
        columns[f"L{i}"], columns[f"R{i}"] = left, right
        pairs.append((f"L{i}", f"R{i}"))
    for i in range(4, 8):
        columns[f"L{i}"], columns[f"R{i}"] = random_walk(200 + i), random_walk(300 + i)
        pairs.append((f"L{i}", f"R{i}"))
    closes = frame(columns)

    _, detail = portfolio_half_life_bars(closes, pairs)
    fraction = float(detail["stationary_fraction"])
    assert 0.0 < fraction < 1.0, "fixture must contain both kinds of pair"

    strict, _ = portfolio_half_life_bars(closes, pairs, min_stationary_fraction=fraction + 0.01)
    loose, _ = portfolio_half_life_bars(closes, pairs, min_stationary_fraction=fraction - 0.01)

    assert strict is None
    assert loose is not None


def test_a_pair_absent_from_the_panel_is_skipped_not_counted() -> None:
    left, right = cointegrated_pair(50)
    closes = frame({"L": left, "R": right})

    _, detail = portfolio_half_life_bars(closes, [("L", "R"), ("MISSING", "ALSO_MISSING")])

    assert detail["pairs_tested"] == 1


def test_a_zero_close_is_treated_as_missing_not_as_a_price_of_zero() -> None:
    """The lake carries pre-listing placeholder rows with a zero close. log(0) is
    -inf, which would propagate through the spread into the z-score."""
    from data.research.pairs_signal import spread_series

    left, right = cointegrated_pair(60)
    left = left.copy()
    left[:5] = 0.0
    closes = frame({"L": left, "R": right})

    spread = spread_series(closes, "L", "R", 1.0)

    assert spread.iloc[:5].isna().all()
    assert np.isfinite(spread.iloc[5:]).all()
    # And the pair still measures the same as one that never had the bad rows.
    half_life, _ = portfolio_half_life_bars(closes, [("L", "R")])
    assert half_life is not None


def test_an_empty_book_reports_nothing_rather_than_raising() -> None:
    closes = frame({"L": random_walk(70), "R": random_walk(71)})
    half_life, detail = portfolio_half_life_bars(closes, [])
    assert half_life is None and detail["pairs_tested"] == 0


def test_the_book_figure_agrees_with_the_single_pair_path() -> None:
    """The portfolio path must not be a second, differently-behaved
    implementation of the same measurement."""
    left, right = cointegrated_pair(80, phi=0.92)
    closes = frame({"L": left, "R": right})

    book, detail = portfolio_half_life_bars(closes, [("L", "R")])
    direct = signal_half_life_bars(
        pd.Series(np.log(left) - np.log(right), index=closes.index)
    )

    assert direct is not None
    # The book path fits a hedge ratio rather than assuming 1.0, so allow for
    # that; they must be the same measurement, not the same float.
    assert book == pytest.approx(direct, rel=0.25)
    assert detail["per_pair_half_life_bars"]["L|R"] == pytest.approx(book, abs=0.01)


# --------------------------------------------------------------------------
# the portfolio harness must say what it traded
# --------------------------------------------------------------------------


def test_the_walk_forward_records_which_pairs_were_active() -> None:
    columns, pairs = {}, []
    for i in range(3):
        left, right = cointegrated_pair(90 + i)
        columns[f"L{i}"], columns[f"R{i}"] = left, right
        pairs.append((f"L{i}", f"R{i}"))
    closes = frame(columns)

    outcome = run_portfolio_walk_forward(
        closes, pairs, lambda l, r: make_pairs_signal(l, r, PairsParams(lookback_bars=20)),
        capital=1_000_000.0, n_splits=3, holding_bars=5, embargo_bars=2,
    )

    assert set(outcome.active_units) == {"L0|R0", "L1|R1", "L2|R2"}


def test_a_screen_that_admits_a_subset_records_only_that_subset() -> None:
    """The reason active_units exists: a diagnostic computed over the DECLARED
    universe describes a book that was never run."""
    columns, pairs = {}, []
    for i in range(3):
        left, right = cointegrated_pair(95 + i)
        columns[f"L{i}"], columns[f"R{i}"] = left, right
        pairs.append((f"L{i}", f"R{i}"))
    closes = frame(columns)

    outcome = run_portfolio_walk_forward(
        closes, pairs, lambda l, r: make_pairs_signal(l, r, PairsParams(lookback_bars=20)),
        capital=1_000_000.0, n_splits=3, holding_bars=5, embargo_bars=2,
        screen_fn=lambda train: [("L1", "R1")],
    )

    assert outcome.active_units == ["L1|R1"]
