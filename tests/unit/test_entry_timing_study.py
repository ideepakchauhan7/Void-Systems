from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd
import pytest

from data.research.entry_timing_study import (
    ENTRY_TIMES,
    GRID,
    _t_stat,
    edge_attribution,
    entry_and_exit_prices,
    hold_minutes,
    interleave_entry_exit,
)
from data.research.overnight_signal import is_open_row

IST = "Asia/Kolkata"


def minute_session(date: str, n_bars: int = 375, base: float = 100.0) -> pd.DataFrame:
    """One session of one-minute bars from 09:15, priced so every bar is unique."""
    start = pd.Timestamp(f"{date} 09:15", tz=IST)
    index = pd.date_range(start, periods=n_bars, freq="1min")
    opens = base + np.arange(n_bars, dtype=float)
    return pd.DataFrame(
        {
            "open": opens,
            "high": opens + 0.5,
            "low": opens - 0.5,
            "close": opens + 0.25,
            "volume": np.full(n_bars, 1000.0),
        },
        index=index,
    )


def minute_frame(dates, base: float = 100.0) -> pd.DataFrame:
    return pd.concat([minute_session(d, base=base) for d in dates]).sort_index()


# --------------------------------------------------------------------------
# price extraction
# --------------------------------------------------------------------------


def test_entry_price_is_the_open_of_the_bar_at_that_minute() -> None:
    frames = {"A": minute_frame(["2024-01-02", "2024-01-03"])}

    at_0915, exits = entry_and_exit_prices(frames, time(9, 15))
    at_0930, _ = entry_and_exit_prices(frames, time(9, 30))

    # 09:15 is bar 0, 09:30 is bar 15; opens are base + bar index.
    assert at_0915["A"].iloc[0] == pytest.approx(100.0)
    assert at_0930["A"].iloc[0] == pytest.approx(115.0)
    # Exit is the last bar's close: bar 374 open 474.0, close 474.25.
    assert exits["A"].iloc[0] == pytest.approx(474.25)


def test_the_0915_entry_is_the_session_open() -> None:
    """The control cell must reproduce A3's entry exactly, not approximate it."""
    frames = {"A": minute_frame(["2024-01-02"])}
    entry, _ = entry_and_exit_prices(frames, time(9, 15))
    session_open = frames["A"].iloc[0]["open"]
    assert entry["A"].iloc[0] == pytest.approx(session_open)


def test_prices_are_indexed_by_session_date() -> None:
    frames = {"A": minute_frame(["2024-01-02", "2024-01-03", "2024-01-04"])}
    entry, exits = entry_and_exit_prices(frames, time(9, 30))
    assert len(entry) == 3
    assert (entry.index == entry.index.normalize()).all()
    assert list(entry.index) == list(exits.index)


def test_a_session_missing_the_entry_minute_is_dropped() -> None:
    """A short session -- Diwali Muhurat runs in the evening -- has no 10:00 bar,
    and must not silently borrow another session's price."""
    full = minute_frame(["2024-01-02", "2024-01-04"])
    short = minute_session("2024-01-03", n_bars=5)  # 09:15..09:19 only
    frames = {"A": pd.concat([full, short]).sort_index()}

    entry, _ = entry_and_exit_prices(frames, time(10, 0))

    assert len(entry) == 2
    assert pd.Timestamp("2024-01-03", tz=IST) not in entry.index


# --------------------------------------------------------------------------
# panel shape
# --------------------------------------------------------------------------


def test_interleaved_panel_alternates_entry_and_exit() -> None:
    dates = ["2024-01-02", "2024-01-03", "2024-01-04"]
    frames = {f"N{i}": minute_frame(dates, base=100.0 + 10 * i) for i in range(8)}

    entry_panel, exit_panel = entry_and_exit_prices(frames, time(9, 30))
    panel = interleave_entry_exit(entry_panel, exit_panel)

    assert len(panel) == 6
    assert list(is_open_row(panel.index)) == [True, False, True, False, True, False]
    # The entry row carries the 09:30 price, not the session open.
    assert panel["N0"].iloc[0] == pytest.approx(115.0)


def test_panel_drops_sessions_below_the_name_floor() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    frames = {f"N{i}": minute_frame(dates) for i in range(7)}  # 7 < MIN_NAMES of 8

    entry_panel, exit_panel = entry_and_exit_prices(frames, time(9, 15))

    assert interleave_entry_exit(entry_panel, exit_panel).empty


def test_empty_input_is_handled() -> None:
    assert entry_and_exit_prices({}, time(9, 15))[0].empty
    assert interleave_entry_exit(pd.DataFrame(), pd.DataFrame()).empty


# --------------------------------------------------------------------------
# holding period and grid
# --------------------------------------------------------------------------


def test_hold_minutes_shortens_with_a_later_entry() -> None:
    assert hold_minutes(time(9, 15)) == 375.0
    assert hold_minutes(time(9, 30)) == 360.0
    assert hold_minutes(time(10, 0)) == 330.0


def test_attribution_slices_are_contiguous_and_end_at_the_session_close() -> None:
    """The final slice is labelled 15:30, matching hold_minutes, because the
    price it carries is the last bar's close. Labelling it by the 15:29 bar
    stamp would make the printed table disagree with the reported holds."""
    dates = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    frames = {f"N{i}": minute_frame(dates, base=100.0 + 7 * i) for i in range(8)}

    table = edge_attribution(frames)

    assert table["slice"].iloc[0].startswith("09:15")
    assert table["slice"].iloc[-1].endswith("15:30")
    # Slices tile the session with no gap and no overlap.
    assert table["minutes"].sum() == pytest.approx(hold_minutes(time(9, 15)))
    assert (table["minutes"] > 0).all()


def test_t_stat_refuses_to_report_a_number_it_cannot_estimate() -> None:
    """A near-zero denominator divides out to an enormous t, and an enormous t
    is exactly the number that survives review because it looks decisive."""
    assert np.isnan(_t_stat(pd.Series([0.01])))            # one observation
    assert np.isnan(_t_stat(pd.Series([], dtype=float)))   # none
    assert np.isnan(_t_stat(pd.Series([0.02] * 50)))       # no variance at all

    real = pd.Series(np.linspace(-0.01, 0.03, 200))
    assert np.isfinite(_t_stat(real))
    assert _t_stat(real) > 0.0


def test_the_grid_is_declared_and_includes_the_control() -> None:
    assert len(GRID) == 10
    assert time(9, 15) in ENTRY_TIMES  # the control cell
    assert len({cell for cell in GRID}) == len(GRID)
