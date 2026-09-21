from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.momentum_signal import (
    SESSIONS_PER_MONTH,
    MomentumParams,
    drop_dust,
    formation_returns,
    ic_half_life_sessions,
    information_coefficients,
    longonly_weights,
    momentum_positions,
)
from data.research.reversal_signal import cross_sectional_weights


def closes_panel(n: int, names: int = 40, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2016-01-01", periods=n)
    return pd.DataFrame(
        {f"N{i:02d}": 100.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.012, n)) for i in range(names)},
        index=index,
    )


def all_members(closes: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(True, index=closes.index, columns=closes.columns)


# --------------------------------------------------------------------------
# formation window: what the signal may read
# --------------------------------------------------------------------------


def test_formation_return_skips_the_most_recent_month() -> None:
    """The skip is what stops A3's short-term reversal fighting the signal, so
    the most recent month must not enter the window."""
    n = 400
    index = pd.bdate_range("2016-01-01", periods=n)
    price = np.full(n, 100.0)
    price[-SESSIONS_PER_MONTH:] = 1_000.0   # a violent move inside the skipped month
    closes = pd.DataFrame({"A": price}, index=index)

    signal = formation_returns(closes, formation_months=6, skip_months=1)

    # The final signal reads prices up to one month ago, all of which are 100.
    assert signal["A"].iloc[-1] == pytest.approx(0.0)


def test_formation_return_measures_the_declared_window() -> None:
    n = 400
    index = pd.bdate_range("2016-01-01", periods=n)
    # Compounding 0.1% a session makes the window length checkable exactly.
    closes = pd.DataFrame({"A": 100.0 * np.cumprod(np.full(n, 1.001))}, index=index)

    signal = formation_returns(closes, formation_months=6, skip_months=1)
    expected = 1.001 ** (6 * SESSIONS_PER_MONTH) - 1.0

    assert signal["A"].iloc[-1] == pytest.approx(expected, rel=1e-9)


def test_formation_return_is_undefined_before_enough_history() -> None:
    closes = closes_panel(60, names=2)
    signal = formation_returns(closes, formation_months=12, skip_months=1)
    assert signal.isna().all().all()


# --------------------------------------------------------------------------
# direction: momentum buys winners
# --------------------------------------------------------------------------


@pytest.mark.parametrize("construction", ["zscore", "quintile"])
def test_momentum_buys_the_winner_and_sells_the_loser(construction: str) -> None:
    """The mirror of the reversal test. Getting this backwards would still
    produce a symmetric-looking backtest with the P&L inverted."""
    signal = pd.Series(np.linspace(-0.5, 0.5, 40), index=[f"N{i:02d}" for i in range(40)])

    momentum = cross_sectional_weights(signal, construction, min_names=10, direction=1.0)
    reversal = cross_sectional_weights(signal, construction, min_names=10, direction=-1.0)

    assert momentum.iloc[-1] > 0.0   # biggest winner: long
    assert momentum.iloc[0] < 0.0    # biggest loser: short
    assert np.allclose(momentum.to_numpy(), -reversal.to_numpy())


@pytest.mark.parametrize("construction", ["zscore", "quintile"])
def test_neutral_momentum_weights_stay_dollar_neutral(construction: str) -> None:
    rng = np.random.default_rng(5)
    signal = pd.Series(rng.normal(size=50), index=[f"N{i:02d}" for i in range(50)])

    weights = cross_sectional_weights(signal, construction, min_names=10, direction=1.0)

    assert weights.sum() == pytest.approx(0.0, abs=1e-12)
    assert weights.abs().sum() == pytest.approx(1.0)


def test_reversal_default_direction_is_unchanged() -> None:
    """A3's numbers depend on this default; adding the parameter must not have
    moved it."""
    signal = pd.Series(np.linspace(-0.05, 0.05, 20), index=[f"N{i:02d}" for i in range(20)])
    assert cross_sectional_weights(signal, "zscore").iloc[0] > 0.0   # loser bought


# --------------------------------------------------------------------------
# long-only leg
# --------------------------------------------------------------------------


def test_longonly_holds_the_top_tail_and_nothing_short() -> None:
    signal = pd.Series(np.linspace(-1.0, 1.0, 50), index=[f"N{i:02d}" for i in range(50)])

    weights = longonly_weights(signal, "quintile", min_names=10)

    assert (weights >= 0.0).all()
    assert (weights > 0).sum() == 10          # 20% of 50
    assert weights.sum() == pytest.approx(1.0)
    assert weights.iloc[-1] > 0.0 and weights.iloc[0] == 0.0


def test_longonly_sits_out_a_thin_cross_section() -> None:
    signal = pd.Series(np.arange(5.0))
    assert longonly_weights(signal, "quintile", min_names=30).abs().sum() == 0.0


# --------------------------------------------------------------------------
# positions: rebalance cadence and membership
# --------------------------------------------------------------------------


def test_positions_change_only_on_rebalance_dates() -> None:
    """Between rebalances the target is constant, so run_backtest sees no
    turnover and charges no cost -- which is the whole low-turnover premise."""
    closes = closes_panel(600, names=40)
    rebalances = pd.DatetimeIndex(closes.index[::SESSIONS_PER_MONTH])
    params = MomentumParams(formation_months=3, skip_months=1, min_names=10)

    positions = momentum_positions(closes, all_members(closes), rebalances, params)
    changed = positions.diff().abs().sum(axis=1) > 0.0

    assert changed.any()
    assert set(positions.index[changed]).issubset(set(rebalances))


def test_non_members_are_never_held() -> None:
    closes = closes_panel(600, names=40)
    rebalances = pd.DatetimeIndex(closes.index[::SESSIONS_PER_MONTH])
    membership = all_members(closes)
    membership["N00"] = False
    params = MomentumParams(formation_months=3, skip_months=1, min_names=10)

    positions = momentum_positions(closes, membership, rebalances, params)

    assert positions["N00"].abs().sum() == pytest.approx(0.0)
    assert positions.abs().to_numpy().sum() > 0.0


def test_longonly_book_is_fully_long_and_neutral_book_is_not() -> None:
    closes = closes_panel(600, names=40)
    rebalances = pd.DatetimeIndex(closes.index[::SESSIONS_PER_MONTH])
    base = dict(formation_months=3, skip_months=1, min_names=10, gross_notional=1_000.0)

    neutral = momentum_positions(closes, all_members(closes), rebalances,
                                 MomentumParams(**base, leg="neutral"))
    longonly = momentum_positions(closes, all_members(closes), rebalances,
                                  MomentumParams(**base, leg="longonly"))

    live_n = neutral[neutral.abs().sum(axis=1) > 0]
    live_l = longonly[longonly.abs().sum(axis=1) > 0]

    assert np.allclose(live_n.sum(axis=1).to_numpy(), 0.0, atol=1e-9)
    assert np.allclose(live_l.sum(axis=1).to_numpy(), 1_000.0)
    assert (live_l.to_numpy() >= -1e-12).all()


def test_longonly_constructions_are_distinct_hypotheses() -> None:
    """They were identical once, which made two declared grid cells secretly one
    and inflated the trial count with a duplicate."""
    signal = pd.Series(np.linspace(-1.0, 1.0, 50), index=[f"N{i:02d}" for i in range(50)])

    quintile = longonly_weights(signal, "quintile", min_names=10)
    zscore = longonly_weights(signal, "zscore", min_names=10)

    assert not np.allclose(quintile.to_numpy(), zscore.to_numpy())
    for w in (quintile, zscore):
        assert (w >= 0.0).all()
        assert w.sum() == pytest.approx(1.0)
    # zscore spreads across everything above average; quintile takes only the tail.
    assert (zscore > 0).sum() > (quintile > 0).sum()


def test_dust_is_dropped_and_the_book_keeps_its_shape() -> None:
    """A z-scored cross-section stakes effectively nothing on a name near the
    mean -- INR 0.26 on a INR 5 crore book. Nobody sends that order, and a round
    trip's bps is its PnL over its own entry notional, so leaving it in also
    wrecks the per-trade statistics."""
    weights = pd.Series({"A": 0.40, "B": 0.10, "C": 1e-9, "D": -0.30, "E": -0.20, "F": -1e-9})

    kept = drop_dust(weights, 1e-4)

    assert kept["C"] == 0.0 and kept["F"] == 0.0
    assert kept.sum() == pytest.approx(0.0, abs=1e-12)   # still neutral
    assert kept.abs().sum() == pytest.approx(1.0)        # still unit gross


def test_dust_dropping_keeps_a_long_only_book_fully_long() -> None:
    weights = pd.Series({"A": 0.5, "B": 0.5 - 1e-9, "C": 1e-9})
    kept = drop_dust(weights, 1e-4)
    assert kept["C"] == 0.0
    assert kept.sum() == pytest.approx(1.0)
    assert (kept >= 0.0).all()


def test_dust_filter_is_off_when_the_fraction_is_zero() -> None:
    weights = pd.Series({"A": 0.5, "B": -0.5, "C": 1e-12})
    pd.testing.assert_series_equal(drop_dust(weights, 0.0), weights)


def test_positions_carry_no_untradable_dust() -> None:
    closes = closes_panel(900, names=60)
    rebalances = pd.DatetimeIndex(closes.index[::SESSIONS_PER_MONTH])
    params = MomentumParams(formation_months=3, skip_months=1, construction="zscore",
                            leg="neutral", gross_notional=50_000_000.0, min_names=10)

    positions = momentum_positions(closes, all_members(closes), rebalances, params)
    nonzero = positions.to_numpy()[positions.to_numpy() != 0.0]

    assert nonzero.size > 0
    # Nothing smaller than the declared floor survives.
    assert np.abs(nonzero).min() >= 50_000_000.0 * params.min_position_fraction * 0.5


def test_invalid_params_are_rejected() -> None:
    with pytest.raises(ValueError):
        MomentumParams(formation_months=9, skip_months=1)
    with pytest.raises(ValueError):
        MomentumParams(construction="rank")
    with pytest.raises(ValueError):
        MomentumParams(leg="shortonly")


# --------------------------------------------------------------------------
# half-life: decay of predictive power, not of the signal's own autocorrelation
# --------------------------------------------------------------------------


def ic_frame(spec: dict[int, tuple[float, float]]) -> pd.DataFrame:
    """Build an IC table from {lag: (ic, t_stat)}."""
    return pd.DataFrame(
        [{"lag": k, "ic": v[0], "t_stat": v[1], "n_dates": 50} for k, v in spec.items()]
    ).set_index("lag")


def persistent_panel(n: int = 1600, names: int = 60, phi: float = 0.99, seed: int = 3):
    """Each name carries a slowly mean-reverting drift, so a past winner keeps
    winning for a while and then stops.

    phi = 0.99 gives the drift a half-life of ln(0.5)/ln(0.99) ~ 69 sessions, so
    a formation return that measures recent drift should predict a near-future
    month better than one three months away. That is the shape the diagnostic
    has to detect, and a fixture that merely decays to zero early would leave
    pure noise and prove nothing.
    """
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2016-01-01", periods=n)
    edge = np.zeros(names)
    rows = np.empty((n, names))
    for t in range(n):
        edge = phi * edge + rng.normal(0, 0.0003, names)
        rows[t] = edge + rng.normal(0, 0.008, names)
    closes = pd.DataFrame(
        100.0 * np.cumprod(1.0 + rows, axis=0),
        index=index, columns=[f"N{i:02d}" for i in range(names)],
    )
    return closes, pd.DataFrame(True, index=index, columns=closes.columns)


def test_ic_half_life_is_none_when_the_signal_never_predicted_anything() -> None:
    """A signal with no predictive power has no decay to measure, and reporting
    a half-life for it would let the gate pass something that never worked."""
    assert ic_half_life_sessions(ic_frame({0: (-0.02, -3.0), 21: (-0.01, -1.0)})) == (None, False)
    assert ic_half_life_sessions(ic_frame({0: (float("nan"), 0.0)})) == (None, False)
    assert ic_half_life_sessions(pd.DataFrame()) == (None, False)
    # Positive but insignificant: an IC of 0.001 has nothing to decay.
    assert ic_half_life_sessions(ic_frame({0: (0.001, 0.4), 21: (0.0005, 0.2)})) == (None, False)


def test_ic_half_life_interpolates_between_bracketing_horizons() -> None:
    half_life, bound = ic_half_life_sessions(
        ic_frame({0: (0.10, 6.0), 11: (0.06, 4.0), 21: (0.04, 3.0)}))
    assert not bound
    # Crosses 0.05 between 11 and 21, at 11 + (0.06-0.05)/(0.06-0.04)*10 = 16.
    assert half_life == pytest.approx(16.0)


def test_a_signal_that_has_not_halved_reports_a_lower_bound() -> None:
    """A slow signal is good news for a monthly strategy; failing it for being
    too persistent would be backwards."""
    half_life, bound = ic_half_life_sessions(
        ic_frame({0: (0.10, 6.0), 21: (0.09, 5.0), 126: (0.08, 4.0)}))
    assert bound and half_life == 126.0


def test_ic_decay_is_measured_on_a_panel_with_real_persistence() -> None:
    closes, members = persistent_panel()
    dates = pd.DatetimeIndex(closes.index[300::21])
    params = MomentumParams(formation_months=3, skip_months=1, min_names=10)

    coefficients = information_coefficients(closes, members, params, dates)

    assert coefficients["ic"].iloc[0] > 0.0                       # the signal predicts
    assert coefficients["ic"].iloc[0] >= coefficients["ic"].iloc[-1]  # and it goes stale
    half_life, _ = ic_half_life_sessions(coefficients)
    assert half_life is not None and half_life > 0.0


def test_overlapping_windows_do_not_manufacture_persistence() -> None:
    """The trap the old diagnostic fell into: a 12-month formation return sampled
    daily shares 251 of 252 sessions with the previous day's, so its OWN
    autocorrelation is ~1 by construction. IC decay must not inherit that."""
    rng = np.random.default_rng(9)
    n, names = 1400, 60
    index = pd.bdate_range("2016-01-01", periods=n)
    # Pure noise: no name has any persistent edge whatsoever.
    closes = pd.DataFrame(
        100.0 * np.cumprod(1.0 + rng.normal(0, 0.012, (n, names)), axis=0),
        index=index, columns=[f"N{i:02d}" for i in range(names)],
    )
    members = pd.DataFrame(True, index=index, columns=closes.columns)
    params = MomentumParams(formation_months=12, skip_months=1, min_names=10)

    signal = formation_returns(closes, 12, 1).dropna(how="all")
    own_autocorr = signal["N00"].dropna().autocorr(lag=1)
    coefficients = information_coefficients(
        closes, members, params, pd.DatetimeIndex(closes.index[400::21]))
    half_life, _ = ic_half_life_sessions(coefficients)

    # The signal looks near-perfectly persistent to an AR(1) fit...
    assert own_autocorr > 0.98
    # ...but carries no significant predictive power, so no half-life is claimed.
    assert abs(float(coefficients["t_stat"].iloc[0])) < 2.0
    assert half_life is None
