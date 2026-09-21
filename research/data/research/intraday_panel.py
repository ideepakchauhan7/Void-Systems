"""Minute-native panel construction for cross-sectional intraday research.

Three primitives the daily pipeline cannot supply, each replacing something that
is correct on daily bars and silently wrong on minute bars. They live in their own
module rather than as flags on the daily functions, because every one of them is a
different question rather than a parameterisation of the same one.

WHY THIS EXISTS AT ALL

`CLAUDE.md` records that no cross-sectional INTRADAY strategy has ever been
testable on this desk: the daily lake holds 2,442 names and the minute lake held
12. That is an untested hypothesis class, not a negative result. These are the
pieces a study of that class needs, and none of them is a judgement about whether
such a strategy exists.
"""

from __future__ import annotations

import pandas as pd

# A full NSE equity session, 09:15 to 15:29 inclusive, at one-minute bars. Used
# only as a sanity reference: everything below MEASURES the panel rather than
# assuming this, because a resampled panel has fewer bars and a special session
# (Diwali Muhurat) has about sixty.
NORMAL_SESSION_MINUTES = 375


def align_closes_outer(
    frames: dict[str, pd.DataFrame],
    *,
    min_instruments: int,
) -> pd.DataFrame:
    """Outer-join instruments on timestamp, keeping bars with enough live names.

    `bar_backtester.align_closes` inner-joins, and is right to: a PAIR can only act
    where both legs traded, and forward-filling a missing leg would invent a price
    nobody could transact at. On a wide minute panel the same rule is ruinous --
    one thin name that misses 11:03 removes 11:03 for all five hundred, and A4
    recorded exactly this failure on daily bars, where JIOFIN's 2023 listing cut a
    2,720-session panel to 752 without complaint.

    So: outer-join, and gate on how many names are actually present. A missing
    close stays NaN rather than being filled, which the downstream weighting
    already treats as "not tradable this bar" -- the same degradation
    `positions_from_zscore` relies on. `min_instruments` is a floor on the
    CROSS-SECTION, and a cross-sectional signal computed over four names is not a
    cross-section, whatever the arithmetic returns.
    """
    if min_instruments < 2:
        raise ValueError("a cross-section needs at least two instruments")
    closes = pd.DataFrame({name: frame["close"] for name, frame in frames.items()
                           if not frame.empty})
    if closes.empty:
        return closes
    closes = closes.sort_index()
    live = closes.notna().sum(axis=1)
    return closes[live >= min_instruments]


def bars_per_session(index: pd.Index) -> int:
    """Median bars per session in this panel, measured rather than assumed.

    The median, not the mean: a short session (Diwali Muhurat yields ~60 bars
    against ~375) would drag a mean down and quietly shrink every purge window
    computed from it. The same reasoning the historical data-quality gate uses to
    detect short sessions from the data instead of a hardcoded holiday calendar.
    """
    stamps = pd.DatetimeIndex(index)
    if len(stamps) == 0:
        return 0
    counts = pd.Series(1, index=stamps).groupby(stamps.normalize()).sum()
    return int(counts.median())


def session_purge_bars(
    index: pd.Index,
    *,
    holding_sessions: float,
    embargo_sessions: float,
) -> tuple[int, int]:
    """Convert a purge and embargo expressed in SESSIONS into bars for this panel.

    `purged_walk_forward_splits` counts BARS, and nothing enforces that a caller
    means the same unit. On daily bars "purge one session" is `holding_bars=1` and
    correct; on a one-minute panel the same literal is 1/375th of a session, and
    the purge that is supposed to stop a position leaking across the train/test
    boundary stops nothing. The failure is silent and flatters the result, which
    is the combination this repo has been bitten by repeatedly.

    Expressing the intent in sessions and measuring the panel removes the trap and
    survives resampling: the same call gives 375 bars on a 1-minute panel, 75 on a
    5-minute one, and 1 on daily.
    """
    per_session = bars_per_session(index)
    if per_session <= 0:
        raise ValueError("cannot size a purge against an empty panel")
    holding = max(1, round(holding_sessions * per_session))
    embargo = max(1, round(embargo_sessions * per_session))
    return int(holding), int(embargo)


def rebalance_rows(index: pd.Index, times: tuple[str, ...]) -> pd.Series:
    """Boolean mask: True on the bars at which the book is allowed to rebalance.

    `reversal_signal.decision_rows` / `is_open_row` test `index.time == time(9, 15)`
    literally -- an open-only predicate written for a study that entered at the
    opening print and squared off at the bell. Fed a true minute index they would
    hold a position for ONE MINUTE, which is not a smaller version of the intended
    strategy but a different one.

    A mid-frequency book rebalances at clock times: "09:20, 11:00, 14:00". Times
    are matched exactly rather than as "the first bar at or after", because a
    tolerance window would silently rebalance at 09:21 on a day when 09:20 did not
    print, and a bar that did not trade is not a bar a book could have acted on.
    A requested time that never appears simply yields no rebalance, which
    `test_a_time_that_never_prints_yields_no_rebalance` pins.
    """
    stamps = pd.DatetimeIndex(index)
    wanted = {pd.Timestamp(t).time() for t in times}
    return pd.Series([t in wanted for t in stamps.time], index=index)
