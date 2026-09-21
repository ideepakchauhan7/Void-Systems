from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.spread_estimator import (
    abdi_ranaldo,
    corwin_schultz,
    estimate_spread,
    tick_floor_bps,
    _consecutive_pairs,
)

RNG = np.random.default_rng(20260904)


def simulate(
    n_sessions: int,
    bars_per_session: int,
    spread: float,
    vol: float = 0.0008,
    price: float = 1000.0,
    seed: int = 7,
) -> pd.DataFrame:
    """Bars from an efficient price plus a bid-ask bounce of known width.

    Each bar's high and low come from the efficient path within the bar, widened
    by half the spread on each side -- which is the structure both estimators
    assume. Recovering `spread` from these is the check that they are implemented
    correctly, independently of whether real markets satisfy the assumption.
    """
    rng = np.random.default_rng(seed)
    rows, stamps = [], []
    efficient = price
    for session in range(n_sessions):
        day = pd.Timestamp("2024-01-01") + pd.Timedelta(days=session)
        for bar in range(bars_per_session):
            steps = efficient * np.exp(np.cumsum(rng.normal(0.0, vol, 12)))
            efficient = float(steps[-1])
            high, low = float(steps.max()), float(steps.min())
            half = spread / 2.0
            # The close is a trade, so it prints at the bid or the ask.
            side = 1.0 if rng.random() < 0.5 else -1.0
            rows.append({
                "open": float(steps[0]),
                "high": high * (1.0 + half),
                "low": low * (1.0 - half),
                "close": efficient * (1.0 + side * half),
                "volume": 1000.0,
            })
            stamps.append(day + pd.Timedelta(hours=9, minutes=15 + bar))
    return pd.DataFrame(rows, index=pd.DatetimeIndex(stamps))


# --------------------------------------------------------------------------
# the estimators recover a known spread
# --------------------------------------------------------------------------


def test_corwin_schultz_recovers_a_wide_spread() -> None:
    frame = simulate(400, 6, spread=0.004)          # 40 bps
    estimate = corwin_schultz(_consecutive_pairs(frame))
    assert estimate is not None
    assert 20.0 < estimate < 80.0


def test_abdi_ranaldo_recovers_a_wide_spread() -> None:
    frame = simulate(400, 6, spread=0.004)
    estimate = abdi_ranaldo(_consecutive_pairs(frame))
    assert estimate is not None
    assert 20.0 < estimate < 80.0


def test_both_estimators_rank_a_wide_spread_above_a_narrow_one() -> None:
    """The property the study actually relies on. A go/no-go needs the ordering
    to be right far more than it needs the level to be exact."""
    narrow = simulate(400, 6, spread=0.0002, seed=11)
    wide = simulate(400, 6, spread=0.004, seed=11)

    assert corwin_schultz(_consecutive_pairs(narrow)) < corwin_schultz(_consecutive_pairs(wide))
    assert abdi_ranaldo(_consecutive_pairs(narrow)) < abdi_ranaldo(_consecutive_pairs(wide))


def test_a_zero_spread_series_estimates_near_zero() -> None:
    frame = simulate(400, 6, spread=0.0, seed=5)
    assert corwin_schultz(_consecutive_pairs(frame)) < 15.0
    assert abdi_ranaldo(_consecutive_pairs(frame)) < 15.0


# --------------------------------------------------------------------------
# the biases that decide how the result may be read
# --------------------------------------------------------------------------


def test_corwin_schultz_is_biased_up_by_volatility_at_a_fixed_spread() -> None:
    """The caveat that governs the whole study: the opening five minutes is the
    most volatile stretch of the session, so a large CS estimate there cannot be
    read as a large spread without the second estimator agreeing."""
    calm = simulate(400, 6, spread=0.0005, vol=0.0003, seed=3)
    wild = simulate(400, 6, spread=0.0005, vol=0.0030, seed=3)

    assert corwin_schultz(_consecutive_pairs(wild)) > corwin_schultz(_consecutive_pairs(calm))


def test_negative_estimates_are_floored_not_dropped() -> None:
    """Dropping them would keep only the upward noise draws and bias the mean up
    -- the opposite of what a conservative cost estimate needs."""
    frame = simulate(300, 6, spread=0.0, seed=9)
    pairs = _consecutive_pairs(frame)
    assert corwin_schultz(pairs) >= 0.0


# --------------------------------------------------------------------------
# sessions must not be joined across the overnight gap
# --------------------------------------------------------------------------


def test_bars_are_never_paired_across_a_session_boundary() -> None:
    """Pairing the last bar of one session with the first of the next measures
    the overnight gap, which is a price move rather than a spread -- and both
    estimators would read it as an enormous one."""
    frame = simulate(3, 4, spread=0.0005)
    pairs = _consecutive_pairs(frame)

    assert len(pairs) == 3 * (4 - 1)
    for first, second in pairs:
        assert first.name.date() == second.name.date()


def test_a_session_with_one_bar_contributes_no_pair() -> None:
    frame = simulate(5, 1, spread=0.0005)
    assert _consecutive_pairs(frame) == []


# --------------------------------------------------------------------------
# the tick floor
# --------------------------------------------------------------------------


def test_the_tick_floor_is_one_tick_as_a_fraction_of_price() -> None:
    frame = simulate(10, 4, spread=0.0, price=1000.0)
    assert tick_floor_bps(frame, 0.05) == pytest.approx(0.5, rel=0.05)


def test_the_consensus_never_falls_below_one_tick() -> None:
    """An estimate below one tick is measuring noise, not a spread."""
    frame = simulate(300, 6, spread=0.0, price=100.0, seed=13)
    estimate = estimate_spread(frame, start="09:15", end="09:30", tick_size=0.05)

    assert estimate.tick_floor_bps == pytest.approx(5.0, rel=0.1)
    assert estimate.consensus_bps >= estimate.tick_floor_bps


def test_the_consensus_takes_the_more_expensive_reading() -> None:
    frame = simulate(300, 6, spread=0.002, seed=17)
    estimate = estimate_spread(frame, start="09:15", end="09:30", tick_size=0.01)

    assert estimate.consensus_bps == max(
        estimate.corwin_schultz_bps, estimate.abdi_ranaldo_bps, estimate.tick_floor_bps
    )


def test_the_half_spread_is_what_the_backtester_charges_per_side() -> None:
    """Halving is not a detail: the slippage the backtester applies is per side,
    and A3 clears or fails its gate on that factor of two."""
    frame = simulate(200, 6, spread=0.002)
    estimate = estimate_spread(frame, start="09:15", end="09:30", tick_size=0.01)

    reported = estimate.as_dict()
    assert reported["consensus_half_spread_bps"] == pytest.approx(reported["consensus_bps"] / 2.0)


# --------------------------------------------------------------------------
# windowing, which is what makes this answer A3's question
# --------------------------------------------------------------------------


def test_only_bars_inside_the_window_are_used() -> None:
    frame = simulate(50, 20, spread=0.001)
    narrow = estimate_spread(frame, start="09:15", end="09:19", tick_size=0.0)
    whole = estimate_spread(frame, start="09:15", end="23:59", tick_size=0.0)

    assert narrow.n_pairs < whole.n_pairs
    assert narrow.n_sessions == whole.n_sessions == 50


def test_an_empty_window_reports_nothing_rather_than_raising() -> None:
    frame = simulate(10, 4, spread=0.001)
    estimate = estimate_spread(frame, start="14:00", end="14:30", tick_size=0.05)

    assert estimate.n_pairs == 0
    assert estimate.consensus_bps is None
    assert estimate.as_dict()["consensus_half_spread_bps"] is None


def test_an_empty_frame_is_handled() -> None:
    empty = pd.DataFrame(columns=["open", "high", "low", "close", "volume"],
                         index=pd.DatetimeIndex([]))
    assert estimate_spread(empty, start="09:15", end="09:30").n_pairs == 0


# --------------------------------------------------------------------------
# reading the measurement off A3's existing sweep
# --------------------------------------------------------------------------


def test_the_sweep_is_reproduced_at_its_own_knots() -> None:
    from data.research.spread_estimator import A3_SWEEP, a3_net_edge_at

    for slippage, edge in A3_SWEEP.items():
        assert a3_net_edge_at(slippage) == pytest.approx(edge)


def test_net_edge_falls_as_the_spread_widens() -> None:
    from data.research.spread_estimator import a3_net_edge_at

    edges = [a3_net_edge_at(s) for s in (1.0, 2.0, 3.13, 6.0, 12.0)]
    assert edges == sorted(edges, reverse=True)


def test_the_gate_boundary_sits_near_1_6_bps_per_side() -> None:
    """The number the whole measurement is judged against: below ~1.6 bps per
    side A3 clears the >10 bps net-edge gate, above it A3 does not."""
    from data.research.spread_estimator import a3_net_edge_at

    assert a3_net_edge_at(1.5) > 10.0
    assert a3_net_edge_at(1.7) < 10.0


def test_the_measured_opening_spread_does_not_clear_the_gate() -> None:
    """Pins the finding. 3.13 bps per side leaves A3 short of its gate, and a 2x
    downward bias correction would be needed to change that."""
    from data.research.spread_estimator import a3_net_edge_at

    assert a3_net_edge_at(3.13) == pytest.approx(6.88, abs=0.05)
    assert a3_net_edge_at(3.13) < 10.0
