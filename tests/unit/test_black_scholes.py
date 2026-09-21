from __future__ import annotations

import math

import pytest

from data.research.black_scholes import (
    DEFAULT_RATE,
    call_delta,
    call_price,
    gamma,
    implied_vol_from_price,
    implied_vol_from_straddle,
    norm_cdf,
    put_delta,
    put_price,
    straddle_delta,
    straddle_price,
    theta_call,
    theta_put,
    vega,
)

SPOT, STRIKE, YEARS, VOL = 24_000.0, 24_000.0, 30.0 / 365.0, 0.13


def test_norm_cdf_matches_known_values() -> None:
    assert norm_cdf(0.0) == pytest.approx(0.5)
    assert norm_cdf(1.96) == pytest.approx(0.975, abs=1e-3)
    assert norm_cdf(-1.96) == pytest.approx(0.025, abs=1e-3)
    assert norm_cdf(8.0) == pytest.approx(1.0)


def test_put_call_parity_holds() -> None:
    """The cheapest possible check that the pricer is internally consistent:
    C - P must equal S - K discounted, whatever the volatility."""
    call = call_price(SPOT, STRIKE, YEARS, VOL)
    put = put_price(SPOT, STRIKE, YEARS, VOL)
    forward = SPOT - STRIKE * math.exp(-DEFAULT_RATE * YEARS)
    assert call - put == pytest.approx(forward, rel=1e-9)


def test_price_rises_with_volatility() -> None:
    prices = [straddle_price(SPOT, STRIKE, YEARS, v) for v in (0.05, 0.10, 0.20, 0.40)]
    assert prices == sorted(prices)


def test_at_expiry_the_price_is_intrinsic() -> None:
    assert call_price(25_000.0, 24_000.0, 0.0, 0.2) == pytest.approx(1_000.0)
    assert call_price(23_000.0, 24_000.0, 0.0, 0.2) == pytest.approx(0.0)
    assert put_price(23_000.0, 24_000.0, 0.0, 0.2) == pytest.approx(1_000.0)


# --------------------------------------------------------------------------
# delta
# --------------------------------------------------------------------------


def test_an_at_the_money_straddle_is_roughly_delta_neutral() -> None:
    """The whole premise of the position: it bets on movement, not direction, so
    the hedge only has to correct drift away from neutral."""
    assert abs(straddle_delta(SPOT, STRIKE, YEARS, VOL)) < 0.15


def test_straddle_delta_moves_with_spot() -> None:
    below = straddle_delta(22_000.0, STRIKE, YEARS, VOL)
    at = straddle_delta(SPOT, STRIKE, YEARS, VOL)
    above = straddle_delta(26_000.0, STRIKE, YEARS, VOL)
    assert below < at < above
    assert below == pytest.approx(-1.0, abs=0.05)   # deep ITM put
    assert above == pytest.approx(1.0, abs=0.05)    # deep ITM call


def test_call_delta_is_bounded() -> None:
    for spot in (100.0, 20_000.0, 24_000.0, 30_000.0, 1e6):
        assert 0.0 <= call_delta(spot, STRIKE, YEARS, VOL) <= 1.0


# --------------------------------------------------------------------------
# implied volatility
# --------------------------------------------------------------------------


def test_implied_vol_recovers_the_volatility_it_was_priced_at() -> None:
    for vol in (0.06, 0.12, 0.25, 0.60):
        price = straddle_price(SPOT, STRIKE, YEARS, vol)
        assert implied_vol_from_straddle(price, SPOT, STRIKE, YEARS) == pytest.approx(vol, abs=1e-4)


def test_a_price_below_intrinsic_returns_none_rather_than_a_clipped_bound() -> None:
    """A wrong delta is worse than no hedge: it turns a variance bet into a
    directional one. Better to skip the hedge leg than to guess."""
    floor = straddle_price(SPOT, STRIKE, YEARS, 1e-4)
    assert implied_vol_from_straddle(floor * 0.5, SPOT, STRIKE, YEARS) is None


def test_an_impossibly_rich_price_returns_none() -> None:
    cap = straddle_price(SPOT, STRIKE, YEARS, 5.0)
    assert implied_vol_from_straddle(cap * 1.5, SPOT, STRIKE, YEARS) is None


def test_no_time_left_means_no_solvable_volatility() -> None:
    """On the expiry session there is no time value, so vega collapses and the
    solve is meaningless -- which is why the hedge holds its last known delta
    into expiry rather than recomputing one."""
    assert implied_vol_from_straddle(100.0, SPOT, STRIKE, 0.0) is None


def test_degenerate_inputs_return_none() -> None:
    assert implied_vol_from_straddle(0.0, SPOT, STRIKE, YEARS) is None
    assert implied_vol_from_straddle(100.0, 0.0, STRIKE, YEARS) is None
    assert implied_vol_from_straddle(100.0, SPOT, 0.0, YEARS) is None


# --------------------------------------------------------------------------
# put_delta, gamma, vega, theta -- added for MFT-109 (options_strategy_agent
# needed all four Greeks; only delta/straddle_delta existed before this).
# Each is cross-checked against a central finite difference of the pricer
# it is the derivative of, rather than trusted on the closed-form algebra
# alone.
# --------------------------------------------------------------------------


def test_put_delta_matches_put_call_parity() -> None:
    assert put_delta(SPOT, STRIKE, YEARS, VOL) == pytest.approx(call_delta(SPOT, STRIKE, YEARS, VOL) - 1.0)


def test_put_delta_is_bounded() -> None:
    for spot in (100.0, 20_000.0, 24_000.0, 30_000.0, 1e6):
        assert -1.0 <= put_delta(spot, STRIKE, YEARS, VOL) <= 0.0


def test_put_delta_matches_a_finite_difference_of_put_price() -> None:
    eps = 1.0
    fd = (put_price(SPOT + eps, STRIKE, YEARS, VOL) - put_price(SPOT - eps, STRIKE, YEARS, VOL)) / (2.0 * eps)
    assert put_delta(SPOT, STRIKE, YEARS, VOL) == pytest.approx(fd, abs=1e-4)


def test_gamma_matches_a_finite_difference_of_delta() -> None:
    eps = 1.0
    fd = (call_delta(SPOT + eps, STRIKE, YEARS, VOL) - call_delta(SPOT - eps, STRIKE, YEARS, VOL)) / (2.0 * eps)
    assert gamma(SPOT, STRIKE, YEARS, VOL) == pytest.approx(fd, abs=1e-6)


def test_gamma_is_identical_for_a_call_and_a_put() -> None:
    # Both share the same d1 -- put-call parity's second derivative.
    call_gamma = gamma(SPOT, STRIKE, YEARS, VOL)
    fd_put = (put_delta(SPOT + 1.0, STRIKE, YEARS, VOL) - put_delta(SPOT - 1.0, STRIKE, YEARS, VOL)) / 2.0
    assert call_gamma == pytest.approx(fd_put, abs=1e-6)


def test_gamma_is_non_negative() -> None:
    for spot in (20_000.0, 24_000.0, 28_000.0):
        assert gamma(spot, STRIKE, YEARS, VOL) >= 0.0


def test_gamma_peaks_near_the_money() -> None:
    itm = gamma(30_000.0, STRIKE, YEARS, VOL)
    atm = gamma(SPOT, STRIKE, YEARS, VOL)
    otm = gamma(18_000.0, STRIKE, YEARS, VOL)
    assert atm > itm
    assert atm > otm


def test_vega_matches_a_finite_difference_of_price_per_one_percent_vol() -> None:
    """vega() is documented as per ONE PERCENTAGE POINT of vol (0.20 ->
    0.21), not per unit (0.20 -> 1.20) -- the finite difference below is
    taken over exactly that step to prove the scaling, not just the sign."""
    step = 0.0001
    fd = (call_price(SPOT, STRIKE, YEARS, VOL + step) - call_price(SPOT, STRIKE, YEARS, VOL - step)) / (2.0 * step) / 100.0
    assert vega(SPOT, STRIKE, YEARS, VOL) == pytest.approx(fd, abs=1e-2)


def test_vega_is_identical_for_a_call_and_a_put() -> None:
    step = 0.0001
    fd_put = (put_price(SPOT, STRIKE, YEARS, VOL + step) - put_price(SPOT, STRIKE, YEARS, VOL - step)) / (2.0 * step) / 100.0
    assert vega(SPOT, STRIKE, YEARS, VOL) == pytest.approx(fd_put, abs=1e-2)


def test_vega_is_positive() -> None:
    assert vega(SPOT, STRIKE, YEARS, VOL) > 0.0


def test_theta_call_matches_a_finite_difference_of_call_price_over_time() -> None:
    """theta is the rate of change with respect to CALENDAR TIME PASSING.
    years-to-expiry DECREASES as calendar time passes, so the finite
    difference is taken with the sign flipped relative to a plain
    d(price)/d(years): (price at less time left) minus (price at more time
    left), divided by the step -- not the other way around."""
    step_years = 1.0 / 365.0
    fd_per_year = (
        call_price(SPOT, STRIKE, YEARS - step_years, VOL) - call_price(SPOT, STRIKE, YEARS + step_years, VOL)
    ) / (2.0 * step_years)
    assert theta_call(SPOT, STRIKE, YEARS, VOL) == pytest.approx(fd_per_year / 365.0, abs=1e-2)


def test_theta_put_matches_a_finite_difference_of_put_price_over_time() -> None:
    step_years = 1.0 / 365.0
    fd_per_year = (
        put_price(SPOT, STRIKE, YEARS - step_years, VOL) - put_price(SPOT, STRIKE, YEARS + step_years, VOL)
    ) / (2.0 * step_years)
    assert theta_put(SPOT, STRIKE, YEARS, VOL) == pytest.approx(fd_per_year / 365.0, abs=1e-2)


def test_theta_is_negative_for_a_long_atm_option() -> None:
    """A long option loses value as time passes, at the money, with a
    positive risk-free rate -- the standard textbook sign."""
    assert theta_call(SPOT, STRIKE, YEARS, VOL) < 0.0
    assert theta_put(SPOT, STRIKE, YEARS, VOL) < 0.0


def test_greeks_return_zero_at_expiry_rather_than_the_models_singularity() -> None:
    assert gamma(SPOT, STRIKE, 0.0, VOL) == 0.0
    assert vega(SPOT, STRIKE, 0.0, VOL) == 0.0
    assert theta_call(SPOT, STRIKE, 0.0, VOL) == 0.0
    assert theta_put(SPOT, STRIKE, 0.0, VOL) == 0.0


# --------------------------------------------------------------------------
# implied_vol_from_price -- the single-leg counterpart to
# implied_vol_from_straddle(), needed because a real open position is one
# leg, not a straddle's combined price.
# --------------------------------------------------------------------------


def test_implied_vol_from_price_recovers_the_volatility_a_call_was_priced_at() -> None:
    for vol in (0.06, 0.12, 0.25, 0.60):
        price = call_price(SPOT, STRIKE, YEARS, vol)
        assert implied_vol_from_price("CE", price, SPOT, STRIKE, YEARS) == pytest.approx(vol, abs=1e-4)


def test_implied_vol_from_price_recovers_the_volatility_a_put_was_priced_at() -> None:
    for vol in (0.06, 0.12, 0.25, 0.60):
        price = put_price(SPOT, STRIKE, YEARS, vol)
        assert implied_vol_from_price("PE", price, SPOT, STRIKE, YEARS) == pytest.approx(vol, abs=1e-4)


def test_implied_vol_from_price_rejects_an_unrecognized_option_type() -> None:
    price = call_price(SPOT, STRIKE, YEARS, VOL)
    assert implied_vol_from_price("CALL", price, SPOT, STRIKE, YEARS) is None
    assert implied_vol_from_price("C", price, SPOT, STRIKE, YEARS) is None
    assert implied_vol_from_price("", price, SPOT, STRIKE, YEARS) is None


def test_implied_vol_from_price_returns_none_for_a_price_outside_the_models_range() -> None:
    floor = call_price(SPOT, STRIKE, YEARS, 1e-4)
    cap = call_price(SPOT, STRIKE, YEARS, 5.0)
    assert implied_vol_from_price("CE", floor * 0.5, SPOT, STRIKE, YEARS) is None
    assert implied_vol_from_price("CE", cap * 1.5, SPOT, STRIKE, YEARS) is None
