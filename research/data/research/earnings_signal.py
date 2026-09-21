#!/usr/bin/env python3
"""A8 -- post-earnings-announcement drift: the surprise measure and the book.

PEAD is the proposition that prices under-react to an earnings surprise, so the
move continues for weeks after the announcement. It is the one hypothesis this
desk has that dodges BOTH failure modes that have killed everything else: the
drift runs days to weeks, so the 4.00 bps intraday floor does not bind, and
earnings are events rather than rebalances, so the sample-size gate is cleared by
three orders of magnitude rather than missed by a factor of two.

THE SURPRISE IS THE MARKET'S OWN REACTION, NOT SUE

The textbook measure is standardised unexpected earnings -- reported EPS against
an analyst consensus. This desk has neither the reported numbers nor a consensus,
and neither is free. The alternative in the same literature is the announcement
-window abnormal return: let the market price the surprise, and ask whether it
finished doing so. That needs only the prices already in the lake.

Two consequences, and both are recorded rather than hidden:

* This tests under-reaction to news, not under-reaction to an earnings number.
  A cell that works says the market keeps moving after the announcement; it does
  not say the fundamental surprise was mispriced.
* It cannot be compared to published SUE-sorted PEAD magnitudes.

WHERE THE ENTRY GOES, AND WHY IT IS THE WHOLE STUDY

The announcement-day jump is not the strategy; it is unobtainable, since the
desk learns the number when everyone else does. The drift AFTER it is the
hypothesis. So the reaction session is measured and then the position is taken
at ITS close, which the backtester earns from the following bar onwards -- the
jump is on the wrong side of the entry by construction.

Getting the reaction session wrong by one puts the jump INSIDE the trade and
manufactures the result. `earnings_calendar.Announcement.tradable_from_next
_session` is the field that decides it, and 66% of a recent quarter's filings
landed at or after the 15:30 close.

THE SURPRISE IS MARKET-ADJUSTED AND VOLATILITY-STANDARDISED

Raw announcement returns are not comparable across names or across time: a 4%
move is enormous for a large bank and ordinary for a small-cap, and a day on
which the whole market fell 3% is not 500 bad surprises. So the score is

    (name return on the reaction session - the cross-sectional mean that session)
    / trailing standard deviation of that name's own abnormal returns

with the trailing window ending the session BEFORE the reaction session, so
nothing the announcement itself revealed enters its own denominator.

THE UNIVERSE FILTER IS NOT OPTIONAL

Events are acted on only for names in the point-in-time liquid universe on the
reaction session. Without it the book trades the microcap tail, which is exactly
what moved A1's `cash50_intraday_revert` from -6.53 to +40.64 bps when the lake
widened -- bounce, not discovery. It also gives gate 8 a universe to benchmark
against that the strategy genuinely selected from.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd

from data.research.earnings_calendar import Announcement

# ---------------------------------------------------------------------------
# the declared grid axes
# ---------------------------------------------------------------------------

# One trading week, one month, one quarter. The classic PEAD window is 60 days;
# the shorter two exist to say whether the drift is front-loaded, which is the
# difference between a tradable effect and one whose cost is paid up front for a
# return that arrives a quarter later.
HOLDING_SESSIONS = (5, 21, 60)

# `signed` stakes the same notional on every event -- the construction that says
# whether the DIRECTION persists. `graded` stakes the standardised surprise, so
# it concentrates on large ones and is the version that says whether MAGNITUDE
# carries information.
CONSTRUCTIONS = ("signed", "graded")

# `neutral` is the clean factor and needs SLB borrow for weeks, which this desk
# does not have. `longonly` is implementable and inherits market beta, which is
# precisely what gate 8's own-universe benchmark exists to charge it for.
LEGS = ("neutral", "longonly")

# Trailing window for the abnormal-return standard deviation. A quarter of
# sessions: long enough to be stable, short enough to track a changing vol
# regime, and it never overlaps the event it standardises.
SURPRISE_VOL_SESSIONS = 60
MIN_SURPRISE_SESSIONS = 40

# A standardised surprise beyond this is a failed measurement rather than an
# enormous one -- a corporate action the lake did not adjust, or a name whose
# trailing vol collapsed because it barely traded. Clipped rather than dropped:
# the event is real and its SIGN is still information, only its magnitude is not
# trustworthy. `signed` is unaffected by construction.
MAX_ABS_SCORE = 4.0

# Sessions with fewer than this many priced names cannot support a
# cross-sectional mean worth subtracting.
MIN_NAMES_PER_SESSION = 20


@dataclass(frozen=True)
class EarningsParams:
    holding_sessions: int = 21
    construction: str = "signed"
    leg: str = "longonly"
    gross_notional: float = 50_000_000.0
    # Positions below this fraction of gross are not taken at all. A graded book
    # stakes a near-zero surprise at effectively nothing and nobody sends that
    # order; leaving it in also wrecks per-trade bps, whose denominator is the
    # trade's own entry notional. 1e-4 of gross is INR 5,000 at the default book.
    min_position_fraction: float = 1e-4

    def __post_init__(self) -> None:
        if self.holding_sessions not in HOLDING_SESSIONS:
            raise ValueError(f"holding_sessions must be one of {HOLDING_SESSIONS}")
        if self.construction not in CONSTRUCTIONS:
            raise ValueError(f"construction must be one of {CONSTRUCTIONS}")
        if self.leg not in LEGS:
            raise ValueError(f"leg must be one of {LEGS}")

    @property
    def label(self) -> str:
        return f"a8pead_h{self.holding_sessions}_{self.construction}_{self.leg}"


# ---------------------------------------------------------------------------
# events onto sessions
# ---------------------------------------------------------------------------


def lake_column(isin: str) -> str:
    """The lake's directory name for an ISIN. No symbol mapping is involved, so a
    company that renamed itself cannot silently drop out of the panel."""
    return f"NSE_EQ_{isin}"


def reaction_sessions(
    events: Iterable[Announcement],
    sessions: pd.DatetimeIndex,
) -> pd.DataFrame:
    """The session whose close-to-close return contains each announcement.

    A filing before the close is priced into that session; one at or after it is
    priced into the next. `searchsorted` places both against the actual trading
    calendar, so a Saturday filing lands on Monday and a filing on an exchange
    holiday lands on the next session that traded -- neither of which a
    +1-calendar-day rule gets right.

    Events whose reaction session falls outside the panel are dropped rather than
    clamped to its edge: an event after the last session has no measurable
    reaction, and pinning it to the final bar would invent one.
    """
    if not len(sessions):
        return pd.DataFrame(columns=["isin", "column", "session", "announced_at"])

    days = pd.DatetimeIndex(sessions).normalize()
    rows: list[dict] = []
    for event in events:
        stamp = pd.Timestamp(event.announced_at)
        # side="left" finds the first session on or after the filing DATE, which
        # is the reaction session for an intraday filing; "right" skips to the
        # next session, which is what a filing at or after the close needs.
        side = "right" if event.tradable_from_next_session else "left"
        position = int(days.searchsorted(stamp.normalize(), side=side))
        if position >= len(days):
            continue
        rows.append({
            "isin": event.isin,
            "column": lake_column(event.isin),
            "session": sessions[position],
            "announced_at": stamp,
            "after_close": bool(event.tradable_from_next_session),
        })
    return pd.DataFrame(rows)


# Indian results arrive in four seasons, so a MONTHLY count swings between
# roughly 1,500 and 15 by design and cannot be thresholded directly -- the quiet
# month inside a live season looks exactly like the end of the record. A rolling
# three-month window always contains a whole season, which makes it the unit that
# can be thresholded. Anything below this fraction of the typical season is the
# straggler tail: defaulters filing results years overdue.
SEASON_MONTHS = 3
DENSE_SEASON_FRACTION = 0.1


def calendar_coverage_end(events: pd.DataFrame) -> pd.Timestamp | None:
    """The last session the calendar genuinely covers.

    The NSE record ends abruptly rather than tapering: full reporting seasons,
    then a handful of stragglers a month. A panel run past that point scores a
    book that holds nothing, which drags the test Sharpe toward zero for a reason
    that has nothing to do with the hypothesis -- and the walk-forward's LAST
    split is the one that would sit in it, so the whole distortion would land on
    out-of-sample.

    Returns the end of the last month still inside a real season, or None if the
    calendar is empty.
    """
    if events.empty or events["session"].isna().all():
        return None
    counts = events.groupby(events["session"].dt.to_period("M")).size()
    if counts.empty:
        return None

    # Zero-fill the gaps: a month with no filings at all is evidence about the
    # record, and dropping it would let a rolling window skip over it.
    months = pd.period_range(counts.index.min(), counts.index.max(), freq="M")
    filled = counts.reindex(months, fill_value=0)
    # The window looks FORWARD from each month, so a month is dense when the
    # season starting there is. A trailing window would keep reporting a dense
    # season for two months after the record stopped, because the dense months
    # are still inside it -- which is the tail this exists to cut.
    seasons = filled.rolling(SEASON_MONTHS, min_periods=1).sum().shift(-(SEASON_MONTHS - 1))
    seasons = seasons.fillna(filled)
    dense = seasons[seasons >= float(seasons.median()) * DENSE_SEASON_FRACTION]
    if dense.empty:
        return None
    return pd.Timestamp(dense.index.max().to_timestamp(how="end")).normalize()


# NSE circuit limits cap an ordinary session at 20% for any security that has
# one, so a close-to-close move beyond 50% is not a price move -- it is a bad
# print. A2c used this same threshold to flag them and found 66 names in the
# 2,442-name lake carrying 209 such bars.
MAX_SESSION_MOVE = 0.5


def names_with_impossible_prints(
    closes: pd.DataFrame,
    threshold: float = MAX_SESSION_MOVE,
) -> list[str]:
    """Names carrying at least one close-to-close move NSE could not have traded.

    Two shapes are present in this lake and a single-bar filter catches only one
    of them. INE806C01018 dips from INR 153 to 2.85 for one session and back --
    a spike. INE959A01019 sits at INR 0.15 for six consecutive sessions and then
    prints 553.35 -- a placeholder block, which no spike filter sees. Excluding
    the NAME covers both without inventing a replacement price for either.

    A non-positive close is included by the same reasoning `pairs_signal` uses
    for its logs: a zero close is a missing price, not a price of zero.
    """
    returns = closes.pct_change(fill_method=None)
    flagged = (returns.abs() > threshold).any(axis=0) | (closes <= 0.0).any(axis=0)
    return sorted(closes.columns[flagged.to_numpy()])


def drop_impossible_names(
    closes: pd.DataFrame,
    threshold: float = MAX_SESSION_MOVE,
) -> tuple[pd.DataFrame, list[str]]:
    """The panel with those names removed, and the list of what went.

    WHY THE WHOLE NAME AND NOT THE BAR. Masking the bar leaves the surrounding
    series asserting a level the market never traded at, and for a placeholder
    block there is no single bar to mask. Excluding the name is what A2c did, and
    it found the momentum result rose slightly rather than fell, so the direction
    of this filter is not toward flattering a strategy.

    This is data hygiene, not selection on outcomes: the criterion is that the
    record is impossible, not that the name performed badly. It does use the full
    sample to decide, which a live desk could not -- but a live desk would also
    not have received a print of INR 0.15 for a INR 553 stock.
    """
    dropped = names_with_impossible_prints(closes, threshold)
    return closes.drop(columns=dropped, errors="ignore"), dropped


def abnormal_returns(closes: pd.DataFrame) -> pd.DataFrame:
    """Each name's session return less the cross-sectional mean of that session.

    Market-adjusted rather than beta-adjusted on purpose. A rolling beta needs a
    long estimation window per name and A2b showed how badly it degrades on
    sparse names -- an unbounded estimate reached 8.687 there. The
    cross-sectional mean needs nothing estimated, and for a one-session window
    the difference between the two adjustments is second-order against the
    announcement move itself.
    """
    returns = closes.pct_change(fill_method=None)
    enough = returns.notna().sum(axis=1) >= MIN_NAMES_PER_SESSION
    market = returns.mean(axis=1).where(enough)
    return returns.sub(market, axis=0)


def surprise_scores(
    events: pd.DataFrame,
    closes: pd.DataFrame,
    *,
    vol_sessions: int = SURPRISE_VOL_SESSIONS,
    min_sessions: int = MIN_SURPRISE_SESSIONS,
) -> pd.DataFrame:
    """Standardised announcement surprise, one row per event that can be scored.

    The denominator is the trailing standard deviation of the name's own abnormal
    returns SHIFTED one session, so the reaction itself is excluded from the
    volatility it is divided by. Including it would shrink every large surprise
    towards zero by exactly the amount that made it large.
    """
    if events.empty or closes.empty:
        return events.reindex(columns=list(events.columns) + ["abnormal", "volatility", "score"])

    abnormal = abnormal_returns(closes)
    trailing = (abnormal.rolling(vol_sessions, min_periods=min_sessions)
                .std()
                .shift(1))

    known = events[events["column"].isin(closes.columns)].copy()
    if known.empty:
        return known.assign(abnormal=np.nan, score=np.nan)

    rows = known["session"].to_numpy()
    columns = known["column"].to_numpy()
    known["abnormal"] = [
        float(abnormal.at[session, column]) if session in abnormal.index else np.nan
        for session, column in zip(rows, columns)
    ]
    known["volatility"] = [
        float(trailing.at[session, column]) if session in trailing.index else np.nan
        for session, column in zip(rows, columns)
    ]
    scored = known[np.isfinite(known["abnormal"]) & (known["volatility"] > 0.0)].copy()
    scored["score"] = (scored["abnormal"] / scored["volatility"]).clip(
        -MAX_ABS_SCORE, MAX_ABS_SCORE
    )
    return scored.reset_index(drop=True)


def restrict_to_universe(events: pd.DataFrame, membership: pd.DataFrame) -> pd.DataFrame:
    """Keep only events whose name was a liquid-universe member on its reaction
    session.

    Membership is point-in-time and already shifted a session by
    `liquid_universe`, so this asks whether the name was tradable using data the
    strategy would have had.
    """
    if events.empty:
        return events
    keep = [
        bool(session in membership.index
             and column in membership.columns
             and membership.at[session, column])
        for session, column in zip(events["session"], events["column"])
    ]
    return events[pd.Series(keep, index=events.index)].reset_index(drop=True)


# ---------------------------------------------------------------------------
# the book
# ---------------------------------------------------------------------------


def event_stakes(events: pd.DataFrame, params: EarningsParams) -> pd.Series:
    """Unit stake per event: its sign, or its standardised surprise.

    `signed` throws away the magnitude and keeps the direction, `graded` keeps
    both. That difference is the whole content of the construction axis.

    Long-only cells drop the bad news here rather than later, so a negative
    surprise contributes nothing at all instead of a zero-size position that
    would still be counted as breadth.
    """
    scores = pd.to_numeric(events["score"], errors="coerce").fillna(0.0)
    stakes = np.sign(scores) if params.construction == "signed" else scores
    return stakes.where(stakes > 0.0, 0.0) if params.leg == "longonly" else stakes


# The book is sized so a PEAK reporting season fills it and the quiet weeks
# between seasons leave part of it in cash, which is what an event strategy
# actually does. Sizing to the mean instead would put the book at three or four
# times its capital every February.
CONCURRENCY_QUANTILE = 0.95
MIN_SLOTS = 1.0


def sizing_slots(
    events: pd.DataFrame,
    sessions: pd.DatetimeIndex,
    params: EarningsParams,
) -> float:
    """How many positions the book is sized to carry, from CONCURRENCY ALONE.

    Estimated over whichever sessions are passed, and the caller passes the
    TRAINING window, so the slot count never sees test data.

    This is the fix for what the first version of this study got wrong. It gave
    each reaction session's cohort a fixed budget to divide among its members,
    which meant a company reporting on a quiet day received up to a hundred times
    the stake of one reporting at the peak of a season. The size of a bet was
    then set by how many OTHER companies happened to file that day -- nothing to
    do with the signal -- and it inflated the measured edge per round trip by
    more than an order of magnitude, because the outsized bets landed in the
    numerator while the entry notional they were divided by was an average over
    all of them. `signed` cells came back at +2,200 to +5,500 bps, which is what
    made it visible.
    """
    if events.empty or not len(sessions):
        return MIN_SLOTS
    locations = {stamp: i for i, stamp in enumerate(sessions)}
    counts = np.zeros(len(sessions), dtype=float)
    for session in events["session"]:
        row = locations.get(session)
        if row is not None:
            counts[row : row + params.holding_sessions] += 1.0
    # Over sessions the book is actually exposed. Including the flat stretches
    # between reporting seasons would drag the quantile toward zero and size the
    # book to a handful of slots, which is the opposite of the intent.
    live = pd.Series(counts)
    live = live[live > 0.0]
    if live.empty:
        return MIN_SLOTS
    return max(float(live.quantile(CONCURRENCY_QUANTILE)), MIN_SLOTS)


def earnings_positions(
    closes: pd.DataFrame,
    events: pd.DataFrame,
    params: EarningsParams,
    *,
    slots: float | None = None,
) -> pd.DataFrame:
    """Target rupee notional per name per session.

    EVERY EVENT GETS THE SAME STAKE, AND IT IS FIXED AT ENTRY.

    Equal stakes because nothing about an earnings surprise is more or less
    informative for having been filed on a busy day. `graded` scales by the
    surprise itself, which is a property of the event rather than of the
    calendar.

    Fixed at entry because the obvious alternative -- rescale the whole live book
    to a constant gross every session -- is wrong twice over. No desk resizes
    four hundred delivery positions because one new event fired, and charging
    22.70 bps on the entire book every session is thousands of basis points a
    year of drag the modelling incurs and the strategy does not. Here turnover
    happens when a position opens and when it expires, and at no other time.

    The book's gross therefore floats: near `gross_notional` at the peak of a
    reporting season and far below it in the weeks between. That is not a
    modelling compromise, it is what the strategy does, and the idle capital is
    charged for honestly because the Sharpe is measured against the whole book
    either way.
    """
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    if events.empty:
        return positions

    if slots is None:
        slots = sizing_slots(events, closes.index, params)
    stake = params.gross_notional / slots

    locations = {stamp: i for i, stamp in enumerate(closes.index)}
    indices = {name: i for i, name in enumerate(closes.columns)}
    values = positions.to_numpy(copy=True)
    horizon = params.holding_sessions
    floor = params.min_position_fraction * params.gross_notional

    for session, column, unit in zip(events["session"], events["column"],
                                     event_stakes(events, params)):
        row = locations.get(session)
        index = indices.get(column)
        notional = float(unit) * stake
        if row is None or index is None or abs(notional) < floor:
            continue
        values[row : row + horizon, index] += notional

    return pd.DataFrame(values, index=positions.index, columns=positions.columns)


def make_earnings_signal(events: pd.DataFrame, params: EarningsParams):
    """Builds a signal_fn for run_purged_walk_forward.

    Every event is scored from prices strictly before its own reaction session,
    and the only quantity estimated at all is the slot count the book is sized
    to -- taken from the TRAINING window, so it cannot see the test data. Nothing
    about the direction or the size of an individual bet is fitted, so
    train-versus-test Sharpe measures regime stability rather than overfitting,
    as in A2 and A4.

    Sizing is scale-invariant for both gates that matter -- multiplying every
    position by a constant scales PnL, its standard deviation and the entry
    notional identically, so neither the Sharpe nor the edge per round trip
    moves. The slot count decides how much capital is reported as committed, not
    whether the strategy works.

    The event table is captured from outside because it comes from NSE rather
    than from the price frame, and rebuilding it per split would re-request it
    five times for an identical answer.
    """

    def signal_fn(frame: pd.DataFrame, train: pd.DataFrame) -> pd.DataFrame:
        window = events[events["session"].isin(frame.index)]
        train_window = events[events["session"].isin(train.index)]
        slots = sizing_slots(train_window, pd.DatetimeIndex(train.index), params)
        return earnings_positions(frame, window, params, slots=slots)

    return signal_fn


def drift_profile(
    events: pd.DataFrame,
    closes: pd.DataFrame,
    *,
    horizons: Iterable[int] = (0, 1, 2, 3, 5, 10, 21, 42, 60),
) -> pd.DataFrame:
    """Mean abnormal return of the good-news minus bad-news spread, by horizon.

    A MEASUREMENT, not a hypothesis: no candidate document, no trial budget. It
    exists to answer the one question a positive backtest here cannot answer
    about itself -- whether the announcement jump has leaked into the trade.

    Horizon 0 is the reaction session itself. The book never earns it: a position
    set at the close of session r is earned from r+1 onward, so horizon 0 is the
    jump the desk missed. If the profile shows a large positive value at 0 and
    nothing after it, there is no drift and any backtest edge is an accounting
    error. If it shows a large value at 0 and a smaller, same-signed sequence
    after it, that is post-earnings drift.

    The spread is measured long-minus-short at every horizon so the market's own
    move over the window cancels, which matters because a 60-session window in a
    bull sample carries a lot of drift that has nothing to do with earnings.
    """
    abnormal = abnormal_returns(closes)
    locations = {stamp: i for i, stamp in enumerate(closes.index)}
    rows: list[dict] = []

    good = events[events["score"] > 0.0]
    bad = events[events["score"] < 0.0]
    for horizon in horizons:
        legs: dict[str, np.ndarray] = {}
        for label, side in (("good", good), ("bad", bad)):
            values: list[float] = []
            for session, column in zip(side["session"], side["column"]):
                start = locations.get(session)
                if start is None or column not in abnormal.columns:
                    continue
                # Horizon 0 is the reaction bar alone; horizon h is the sum of
                # the h abnormal returns AFTER it, which is exactly what a book
                # entered at the close of the reaction session earns.
                window = (abnormal[column].iloc[start : start + 1] if horizon == 0
                          else abnormal[column].iloc[start + 1 : start + 1 + horizon])
                if len(window) and window.notna().all():
                    # Compounded, not summed. Adding 60 arithmetic returns lets a
                    # single unadjusted corporate action contribute +20,000 bps to
                    # a mean; compounding bounds each window at -100%.
                    values.append(float(np.prod(1.0 + window.to_numpy()) - 1.0))
            legs[label] = np.asarray(values, dtype=float)

        up, down = legs["good"], legs["bad"]
        spread = up.mean() - down.mean() if up.size and down.size else np.nan
        # The MEDIAN spread is what says whether the mean is a finding or a
        # handful of extreme bars. The lake is known to contain impossible prints
        # -- 60 name-sessions move more than +200%, which NSE circuit limits make
        # impossible -- and a long window catches them.
        median_spread = (float(np.median(up)) - float(np.median(down))
                         if up.size and down.size else np.nan)
        pooled = np.concatenate([up, -down]) if up.size and down.size else np.asarray([])
        t_stat = (float(pooled.mean() / (pooled.std(ddof=1) / np.sqrt(pooled.size)))
                  if pooled.size > 1 and pooled.std(ddof=1) > 0.0 else np.nan)
        rows.append({
            "horizon": horizon,
            "good_bps": up.mean() * 10000.0 if up.size else np.nan,
            "bad_bps": down.mean() * 10000.0 if down.size else np.nan,
            "spread_bps": spread * 10000.0 if np.isfinite(spread) else np.nan,
            "median_spread_bps": (median_spread * 10000.0
                                  if np.isfinite(median_spread) else np.nan),
            "t_stat": t_stat,
            "n_good": int(up.size),
            "n_bad": int(down.size),
        })
    return pd.DataFrame(rows).set_index("horizon")


def concurrent_names(positions: pd.DataFrame) -> float:
    """Mean number of names held on a session the book is actually exposed.

    This is what gate 6 divides the book across: capacity is the notional ONE
    leg absorbs, so a book spread over 40 names needs a fortieth of its gross per
    name. Averaged over exposed sessions only -- counting the flat ones would
    report a breadth the book never had.
    """
    held = (positions.abs() > 0.0).sum(axis=1)
    exposed = held[held > 0]
    return float(exposed.mean()) if not exposed.empty else 0.0
