from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.bar_backtester import align_closes
from data.research.intraday_panel import (
    align_closes_outer,
    bars_per_session,
    rebalance_rows,
    session_purge_bars,
)


def minute_index(sessions: list[str], bars: int = 6) -> pd.DatetimeIndex:
    stamps = []
    for session in sessions:
        start = pd.Timestamp(f"{session} 09:15")
        stamps.extend(start + pd.Timedelta(minutes=i) for i in range(bars))
    return pd.DatetimeIndex(stamps)


def frames(index: pd.DatetimeIndex, names: int, thin: dict[str, list[int]] | None = None):
    out = {}
    for n in range(names):
        name = f"NAME{n}"
        closes = pd.Series(np.arange(len(index), dtype=float) + 100.0, index=index)
        for position in (thin or {}).get(name, []):
            closes.iloc[position] = np.nan
        out[name] = pd.DataFrame({"close": closes})
    return out


# --------------------------------------------------------------------------
# outer join
# --------------------------------------------------------------------------


def test_one_thin_name_no_longer_deletes_the_bar_for_everyone() -> None:
    """The failure A4 hit on daily bars, where JIOFIN's listing cut 2,720 sessions
    to 752 without complaint. On a wide minute panel it is worse: any name missing
    11:03 removes 11:03 for all five hundred."""
    index = minute_index(["2025-01-02"], bars=6)
    data = frames(index, names=5, thin={"NAME4": [3]})

    assert len(align_closes(data)) == 5          # inner join loses the bar
    assert len(align_closes_outer(data, min_instruments=3)) == 6


def test_a_bar_with_too_few_live_names_is_dropped() -> None:
    """Outer-joining is not the same as accepting anything. A cross-sectional
    signal computed over two of five hundred names is not a cross-section."""
    index = minute_index(["2025-01-02"], bars=4)
    data = frames(index, names=4, thin={"NAME1": [2], "NAME2": [2], "NAME3": [2]})

    kept = align_closes_outer(data, min_instruments=3)
    assert len(kept) == 3
    assert pd.Timestamp("2025-01-02 09:17") not in kept.index


def test_a_missing_close_stays_nan_rather_than_being_filled() -> None:
    """Forward-filling would invent a price nobody could have transacted at, which
    is the reason the inner join existed in the first place."""
    index = minute_index(["2025-01-02"], bars=4)
    data = frames(index, names=4, thin={"NAME3": [1]})

    kept = align_closes_outer(data, min_instruments=3)
    assert pd.isna(kept.loc[pd.Timestamp("2025-01-02 09:16"), "NAME3"])


def test_a_cross_section_of_one_is_refused() -> None:
    with pytest.raises(ValueError):
        align_closes_outer(frames(minute_index(["2025-01-02"]), names=3), min_instruments=1)


# --------------------------------------------------------------------------
# session-aware purge
# --------------------------------------------------------------------------


def test_a_purge_expressed_in_sessions_is_375_bars_not_one() -> None:
    """The trap: purged_walk_forward_splits counts BARS. On daily bars "purge one
    session" is holding_bars=1 and correct; on a minute panel the same literal is
    1/375th of a session and the purge stops nothing -- silently, and in the
    direction that flatters the result."""
    index = minute_index([f"2025-01-{d:02d}" for d in range(1, 6)], bars=375)
    holding, embargo = session_purge_bars(index, holding_sessions=1, embargo_sessions=0.5)
    assert holding == 375
    assert embargo == 188


def test_the_same_call_survives_resampling() -> None:
    """A 5-minute panel is the same strategy, and must get the same purge in
    sessions rather than the same number in bars."""
    five_min = minute_index([f"2025-01-{d:02d}" for d in range(1, 6)], bars=75)
    holding, _ = session_purge_bars(five_min, holding_sessions=1, embargo_sessions=1)
    assert holding == 75


def test_a_short_session_does_not_shrink_every_purge_window() -> None:
    """Diwali Muhurat yields ~60 bars against ~375. The median ignores it; a mean
    would drag every purge computed from the panel downward."""
    normal = minute_index([f"2025-01-{d:02d}" for d in range(1, 6)], bars=375)
    muhurat = minute_index(["2025-01-06"], bars=60)
    combined = normal.append(muhurat)
    assert bars_per_session(combined) == 375


def test_a_purge_cannot_round_away_to_zero() -> None:
    """A fractional session on a coarse panel must still purge something."""
    daily = pd.DatetimeIndex([f"2025-01-{d:02d} 09:15" for d in range(1, 11)])
    holding, embargo = session_purge_bars(daily, holding_sessions=0.1, embargo_sessions=0.1)
    assert holding == 1 and embargo == 1


# --------------------------------------------------------------------------
# rebalance predicate
# --------------------------------------------------------------------------


def test_the_book_rebalances_at_the_clock_times_it_declared() -> None:
    """decision_rows/is_open_row test index.time == time(9, 15) literally. Fed a
    minute index they hold a position for one minute, which is a different
    strategy rather than a smaller version of the intended one."""
    index = minute_index(["2025-01-02", "2025-01-03"], bars=6)
    mask = rebalance_rows(index, ("09:15", "09:18"))
    assert mask.sum() == 4
    assert mask.loc[pd.Timestamp("2025-01-02 09:18")]
    assert not mask.loc[pd.Timestamp("2025-01-02 09:17")]


def test_a_time_that_never_prints_yields_no_rebalance() -> None:
    """Matched exactly, not as 'the first bar at or after'. A tolerance window
    would rebalance at 09:21 on a day 09:20 did not trade, and a bar that did not
    trade is not one a book could have acted on."""
    index = minute_index(["2025-01-02"], bars=6)
    assert rebalance_rows(index, ("11:00",)).sum() == 0
