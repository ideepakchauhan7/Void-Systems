from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.pairs_signal import (
    ENGLE_GRANGER_CRITICAL,
    PairsParams,
    engle_granger_tstat,
    hedge_ratio,
    is_cointegrated,
    positions_from_zscore,
    screen_cointegrated_pairs,
    spread_series,
    zscore,
)


def cointegrated_pair(n: int = 800, seed: int = 1) -> tuple[pd.Series, pd.Series]:
    """B is a random walk; A tracks it with a stationary AR(1) deviation, so the
    two share a genuine long-run relationship."""
    rng = np.random.default_rng(seed)
    base = np.cumsum(rng.normal(0, 0.01, n)) + 5.0
    deviation = np.zeros(n)
    for i in range(1, n):
        deviation[i] = 0.85 * deviation[i - 1] + rng.normal(0, 0.01)
    return pd.Series(np.exp(base + deviation)), pd.Series(np.exp(base))


def independent_walks(n: int = 800, seed: int = 2) -> tuple[pd.Series, pd.Series]:
    rng = np.random.default_rng(seed)
    return (
        pd.Series(np.exp(np.cumsum(rng.normal(0, 0.01, n)) + 5.0)),
        pd.Series(np.exp(np.cumsum(rng.normal(0, 0.01, n)) + 5.0)),
    )


def test_hedge_ratio_recovers_a_known_beta() -> None:
    rng = np.random.default_rng(4)
    x = np.cumsum(rng.normal(0, 0.01, 2000)) + 5.0
    y = 1.7 * x + rng.normal(0, 0.001, 2000)
    assert hedge_ratio(pd.Series(np.exp(y)), pd.Series(np.exp(x))) == pytest.approx(1.7, rel=0.02)


def test_hedge_ratio_degenerate_inputs_fall_back_to_one() -> None:
    assert hedge_ratio(pd.Series([100.0]), pd.Series([100.0])) == 1.0
    assert hedge_ratio(pd.Series([100.0] * 50), pd.Series([100.0] * 50)) == 1.0


def test_engle_granger_rejects_unit_root_for_a_cointegrated_pair() -> None:
    left, right = cointegrated_pair()
    tstat = engle_granger_tstat(left, right)
    assert tstat is not None
    assert tstat < ENGLE_GRANGER_CRITICAL[0.05]
    assert is_cointegrated(left, right)


def test_engle_granger_false_positive_rate_is_near_its_significance_level() -> None:
    # The trap this screen exists to avoid: two unrelated random walks are often
    # highly CORRELATED in levels while sharing no long-run relationship at all.
    # A 5% test rejects 5% of the time under the null BY CONSTRUCTION, so the
    # property worth asserting is the rate, not the absence of any false
    # positive. Demanding zero would be demanding a broken test.
    trials = 60
    false_positives = sum(
        1 for seed in range(100, 100 + trials) if is_cointegrated(*independent_walks(seed=seed))
    )
    rate = false_positives / trials
    assert rate < 0.20, f"false-positive rate {rate:.2%} far above the 5% significance level"
    # And it must actually reject sometimes, or the screen admits everything.
    assert is_cointegrated(*cointegrated_pair(seed=11))


def test_engle_granger_critical_value_is_stricter_than_plain_dickey_fuller() -> None:
    # The residual comes from an ESTIMATED regression, which biases the statistic
    # toward rejection. Using the plain DF value (-2.86) would admit pairs that
    # are not cointegrated.
    assert ENGLE_GRANGER_CRITICAL[0.05] < -2.86
    assert ENGLE_GRANGER_CRITICAL[0.01] < ENGLE_GRANGER_CRITICAL[0.05] < ENGLE_GRANGER_CRITICAL[0.10]


def test_engle_granger_handles_short_and_degenerate_input() -> None:
    assert engle_granger_tstat(pd.Series([100.0] * 10), pd.Series([100.0] * 10)) is None
    assert engle_granger_tstat(pd.Series([100.0] * 100), pd.Series([100.0] * 100)) is None
    assert not is_cointegrated(pd.Series([100.0] * 10), pd.Series([100.0] * 10))


def test_screen_selects_only_cointegrated_pairs() -> None:
    coint_left, coint_right = cointegrated_pair(seed=11)
    walk_left, walk_right = independent_walks(seed=12)
    frame = pd.DataFrame({
        "GOOD_A": coint_left.to_numpy(),
        "GOOD_B": coint_right.to_numpy(),
        "BAD_A": walk_left.to_numpy(),
        "BAD_B": walk_right.to_numpy(),
    })
    selected = screen_cointegrated_pairs(frame, [("GOOD_A", "GOOD_B"), ("BAD_A", "BAD_B")])
    assert selected == [("GOOD_A", "GOOD_B")]


def test_screen_handles_empty_frame_and_missing_columns() -> None:
    assert screen_cointegrated_pairs(pd.DataFrame(), [("A", "B")]) == []
    frame = pd.DataFrame({"A": [1.0] * 100})
    assert screen_cointegrated_pairs(frame, [("A", "MISSING")]) == []


def test_zscore_uses_only_trailing_bars() -> None:
    values = pd.Series([1.0] * 10 + [100.0] * 10)
    z = zscore(values, 5)
    # The window is strictly trailing, so bars before it fills are undefined and
    # the spike cannot influence any bar that precedes it. A flat window has zero
    # dispersion and yields NaN rather than a fabricated z-score.
    assert z.iloc[:4].isna().all()
    assert pd.isna(z.iloc[8])
    # The first bar whose trailing window spans the jump is the first to react.
    assert z.iloc[10:].notna().any()


def test_positions_hold_until_exit_band_not_re_entering_each_bar() -> None:
    params = PairsParams(entry_z=2.0, exit_z=0.5, stop_z=4.0)
    z = pd.Series([0.0, 2.5, 2.2, 1.8, 0.4, 0.3])
    positions = positions_from_zscore(z, params)
    # Enters short at the 2.5 crossing, HOLDS through 2.2 and 1.8 (a vectorized
    # threshold rule would re-enter or exit here), exits when |z| <= 0.5.
    assert list(positions) == [0.0, -1.0, -1.0, -1.0, 0.0, 0.0]


def test_positions_stop_out_beyond_stop_band() -> None:
    params = PairsParams(entry_z=2.0, exit_z=0.5, stop_z=4.0)
    positions = positions_from_zscore(pd.Series([0.0, -2.5, -3.0, -4.5, -4.6]), params)
    # Long the spread, then the spread breaks rather than reverting: abandon it,
    # and stay out at -4.6 rather than immediately re-entering the same losing
    # trade just because |z| still exceeds the entry band.
    assert list(positions) == [0.0, 1.0, 1.0, 0.0, 0.0]


def test_stop_out_lock_releases_once_the_spread_normalises() -> None:
    params = PairsParams(entry_z=2.0, exit_z=0.5, stop_z=4.0)
    # Stop out at -4.5, stay locked while still wide, unlock when |z| < entry,
    # then take a fresh entry on the next genuine signal.
    z = pd.Series([0.0, -2.5, -4.5, -4.2, -3.0, -1.0, -2.5])
    assert list(positions_from_zscore(z, params)) == [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def test_positions_flatten_on_undefined_zscore() -> None:
    params = PairsParams(entry_z=2.0, exit_z=0.5)
    positions = positions_from_zscore(pd.Series([0.0, -2.5, float("nan"), -2.5]), params)
    assert positions.iloc[2] == 0.0


def test_spread_series_is_scale_invariant() -> None:
    # The signal must not reference absolute price levels: Upstox candles are
    # back-adjusted, so levels are rewritten with hindsight while returns are not.
    closes = pd.DataFrame({"A": [100.0, 110.0, 120.0], "B": [50.0, 55.0, 60.0]})
    scaled = closes * 7.0
    base = spread_series(closes, "A", "B", 1.0)
    shifted = spread_series(scaled, "A", "B", 1.0)
    # A uniform rescale shifts the log spread by a constant, leaving its
    # z-score -- and therefore every trading decision -- unchanged.
    assert (shifted - base).std() == pytest.approx(0.0, abs=1e-12)
