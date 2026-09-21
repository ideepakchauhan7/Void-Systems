"""Machinery tests for A13, run on SYNTHETIC panels only.

Deliberately no real lake data. The cell is pre-declared, and looking at its
result on real prices before the declared run is exactly what pre-declaration
exists to prevent -- so these check that the construction does what the docstring
says, and nothing about whether it makes money.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.intraday_reversal_study import (
    ENTRY_TIME,
    EXIT_TIME,
    FORMATION_START,
    GROSS_NOTIONAL,
    MIN_NAMES,
    era_stability_measure,
    capacity_frames,
    formation_returns,
    holding_returns,
    make_signal,
    quintile_spread_bps,
)
from data.research.bar_backtester import per_leg_capacity_inr


def panel(n_names: int = 250, sessions: int = 3) -> pd.DataFrame:
    """15-minute bars, 09:15 to 15:15, with a distinct path per name."""
    stamps = []
    for d in range(sessions):
        day = pd.Timestamp("2024-01-01") + pd.Timedelta(days=d)
        t = day + pd.Timedelta(hours=9, minutes=15)
        while t <= day + pd.Timedelta(hours=15, minutes=15):
            stamps.append(t)
            t += pd.Timedelta(minutes=15)
    index = pd.DatetimeIndex(stamps)
    rng = np.random.default_rng(0)
    data = {f"N{i:03d}": 100.0 + np.cumsum(rng.normal(0, 0.3, len(index)))
            for i in range(n_names)}
    return pd.DataFrame(data, index=index)


def _targets(closes: pd.DataFrame) -> pd.DataFrame:
    return make_signal(closes)(closes, closes)


# --------------------------------------------------------------------------
# the declared clock
# --------------------------------------------------------------------------


def test_the_book_takes_a_position_only_at_the_declared_entry_time() -> None:
    closes = panel()
    held = _targets(closes)
    entered = held.index[(held != 0).any(axis=1)]
    # First non-zero bar of each session must be the entry clock.
    firsts = pd.Series(entered).groupby(pd.DatetimeIndex(entered).normalize()).min()
    assert {t.time() for t in firsts} == {pd.Timestamp(ENTRY_TIME).time()}


def test_the_book_is_flat_by_the_declared_exit() -> None:
    """Flat by the bell is what makes this an INTRADAY cost at 4.00 bps rather
    than a delivery trade at 22.70."""
    closes = panel()
    held = _targets(closes)
    for stamp in held.index:
        if stamp.time() >= pd.Timestamp(EXIT_TIME).time():
            assert held.loc[stamp].abs().sum() == 0.0, f"still holding at {stamp}"


def test_no_position_survives_into_the_next_session() -> None:
    """An accidental overnight hold would silently reprice the whole study from
    intraday to delivery -- a 5.7x cost difference."""
    closes = panel(sessions=4)
    held = _targets(closes)
    sessions = pd.DatetimeIndex(held.index).normalize()
    for day in sessions.unique():
        rows = held[sessions == day]
        assert rows.iloc[0].abs().sum() == 0.0, f"{day} opened with a position"


# --------------------------------------------------------------------------
# construction
# --------------------------------------------------------------------------


def test_the_book_is_dollar_neutral_at_every_entry() -> None:
    """`cross_sectional_weights` normalises each side to +/-0.5 independently.
    A book that drifts net long would be carrying market beta and reporting it
    as selection -- which is precisely the error A2c found in A2b."""
    closes = panel()
    held = _targets(closes)
    live = held[(held != 0).any(axis=1)]
    assert len(live) > 0
    for stamp, row in live.iterrows():
        assert row.sum() == pytest.approx(0.0, abs=1e-6), f"net exposure at {stamp}"
        assert row.abs().sum() == pytest.approx(GROSS_NOTIONAL, rel=1e-6)


def test_a_thin_cross_section_is_skipped_rather_than_traded() -> None:
    """A cross-sectional signal over a handful of names is not a cross-section,
    whatever the arithmetic returns. A3b traded eight."""
    closes = panel(n_names=MIN_NAMES - 50)
    held = _targets(closes)
    assert held.abs().to_numpy().sum() == 0.0


# --------------------------------------------------------------------------
# the formation window
# --------------------------------------------------------------------------


def test_the_formation_return_never_crosses_the_overnight_gap() -> None:
    """The whole reason the window starts at 11:00 rather than at the open: the
    overnight gap belongs to A3, and A3b showed its effect is an opening-print
    artefact. Both legs must come from the same session."""
    closes = panel(sessions=3)
    ret = formation_returns(closes)

    start = closes[[t.time() == pd.Timestamp(FORMATION_START).time() for t in closes.index]]
    entry = closes[[t.time() == pd.Timestamp(ENTRY_TIME).time() for t in closes.index]]
    for day in ret.index:
        s = start[pd.DatetimeIndex(start.index).normalize() == day].iloc[0]
        e = entry[pd.DatetimeIndex(entry.index).normalize() == day].iloc[0]
        expected = (e / s - 1.0).dropna()
        got = ret.loc[day].reindex(expected.index)
        assert np.allclose(got.to_numpy(), expected.to_numpy(), atol=1e-12)


def test_a_session_missing_the_formation_bar_is_skipped() -> None:
    """A bar that did not print is not a bar the book could have acted on."""
    closes = panel(sessions=3)
    broken = closes.drop(
        [t for t in closes.index
         if t.time() == pd.Timestamp(FORMATION_START).time()
         and t.normalize() == closes.index[0].normalize()])
    held = _targets(broken)
    first_day = pd.DatetimeIndex(broken.index).normalize()[0]
    rows = held[pd.DatetimeIndex(held.index).normalize() == first_day]
    assert rows.abs().to_numpy().sum() == 0.0


# ---------------------------------------------------------------------------
# The evidence path. Still synthetic only -- these check that the fields the
# nine gates consume mean what they claim, not that the cell makes money.
# ---------------------------------------------------------------------------


def test_the_holding_return_never_crosses_the_overnight_gap() -> None:
    """Entry-to-exit must be measured within one session, like formation."""
    closes = panel(n_names=5, sessions=3)
    held = holding_returns(closes)
    entry_t = pd.Timestamp(ENTRY_TIME).time()
    exit_t = pd.Timestamp(EXIT_TIME).time()
    for session in held.index:
        rows = closes[pd.DatetimeIndex(closes.index).normalize() == session]
        at_entry = rows[[t.time() == entry_t for t in pd.DatetimeIndex(rows.index)]]
        at_exit = rows[[t.time() == exit_t for t in pd.DatetimeIndex(rows.index)]]
        expected = at_exit.iloc[0] / at_entry.iloc[0] - 1.0
        assert np.allclose(held.loc[session].to_numpy(), expected.to_numpy())


def test_the_quintile_spread_is_positive_when_the_losers_rebound() -> None:
    """DIRECTION is -1, so the book is long the losers. A panel built to revert
    must therefore score POSITIVE -- if the sign convention were flipped the
    study would report the negative of its own hypothesis."""
    names = [f"N{i:03d}" for i in range(MIN_NAMES + 50)]
    stamps, day = [], pd.Timestamp("2024-01-01")
    t = day + pd.Timedelta(hours=9, minutes=15)
    while t <= day + pd.Timedelta(hours=15, minutes=15):
        stamps.append(t)
        t += pd.Timedelta(minutes=15)
    index = pd.DatetimeIndex(stamps)

    formation_t = pd.Timestamp(FORMATION_START).time()
    entry_t = pd.Timestamp(ENTRY_TIME).time()
    exit_t = pd.Timestamp(EXIT_TIME).time()
    data: dict[str, list[float]] = {}
    for i, name in enumerate(names):
        # First half fall into the entry then rebound; second half do the reverse.
        drops = i < len(names) // 2
        path = []
        for stamp in index:
            tm = stamp.time()
            if tm <= formation_t:
                path.append(100.0)
            elif tm <= entry_t:
                path.append(90.0 if drops else 110.0)
            elif tm < exit_t:
                path.append(95.0 if drops else 105.0)
            else:
                path.append(100.0 if drops else 100.0)
        data[name] = path
    closes = pd.DataFrame(data, index=index)

    spread = quintile_spread_bps(closes)
    assert not spread.empty
    # Losers ran 90 -> 100 (+11.1%), winners 110 -> 100 (-9.1%). Long the losers
    # and short the winners is strongly positive.
    assert spread.iloc[0] > 1000.0


def test_era_stability_splits_the_sessions_evenly_and_reports_both_halves() -> None:
    closes = panel(n_names=MIN_NAMES + 20, sessions=9)
    era = era_stability_measure(closes)
    assert era["applicable"] is True
    assert "early" in era and "late" in era
    # Equal observation counts, so a thin stretch cannot make one era look weak
    # merely by holding fewer decisions.
    assert abs(era["early"]["sessions"] - era["late"]["sessions"]) <= 1
    assert era["early"]["last"] <= era["late"]["first"]
    for half in ("early", "late"):
        assert isinstance(era[half]["t_stat"], float)


def test_era_stability_is_measured_rather_than_declared() -> None:
    """Gate 9 fails on silence, so the study must never emit `applicable: False`
    for it -- that is the escape hatch A8 would have used."""
    closes = panel(n_names=MIN_NAMES + 20, sessions=9)
    assert era_stability_measure(closes).get("applicable") is True


def test_capacity_frames_reproduce_the_real_arithmetic_exactly() -> None:
    """`capacity_frames` sets close to 1.0 and volume to daily notional, which is
    claimed to be exact rather than an approximation. Pin it against
    `per_leg_capacity_inr` fed genuine close/volume frames."""
    dates = pd.date_range("2024-01-01", periods=40, freq="D")
    rng = np.random.default_rng(7)
    real: dict[str, pd.DataFrame] = {}
    notional = {}
    for i in range(6):
        close = 100.0 + rng.normal(0, 5, len(dates))
        volume = rng.integers(1_000, 50_000, len(dates)).astype(float)
        real[f"N{i}"] = pd.DataFrame({"close": close, "volume": volume}, index=dates)
        notional[f"N{i}"] = close * volume
    panel_notional = pd.DataFrame(notional, index=dates)

    from_real = per_leg_capacity_inr(real)
    from_panel = per_leg_capacity_inr(capacity_frames(panel_notional))
    assert np.allclose(from_real, from_panel)


def test_capacity_frames_drop_sessions_a_name_did_not_trade() -> None:
    """A zero-notional day is a day the name did not print, not a day it printed
    nothing -- including it would drag the median down and understate capacity."""
    dates = pd.date_range("2024-01-01", periods=10, freq="D")
    values = np.full(10, 1_000_000.0)
    values[:4] = 0.0
    frames = capacity_frames(pd.DataFrame({"N0": values}, index=dates))
    assert len(frames["N0"]) == 6
    assert (frames["N0"]["volume"] > 0).all()
