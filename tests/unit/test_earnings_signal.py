from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from data.research.earnings_calendar import Announcement
from data.research.earnings_signal import (
    MAX_ABS_SCORE,
    EarningsParams,
    abnormal_returns,
    calendar_coverage_end,
    concurrent_names,
    drift_profile,
    drop_impossible_names,
    earnings_positions,
    lake_column,
    names_with_impossible_prints,
    reaction_sessions,
    restrict_to_universe,
    sizing_slots,
    surprise_scores,
)

SESSIONS = pd.DatetimeIndex(pd.bdate_range("2024-01-01", periods=200))
NAMES = ["NSE_EQ_A", "NSE_EQ_B", "NSE_EQ_C", "NSE_EQ_D", "NSE_EQ_E",
         "NSE_EQ_F", "NSE_EQ_G", "NSE_EQ_H", "NSE_EQ_I", "NSE_EQ_J",
         "NSE_EQ_K", "NSE_EQ_L", "NSE_EQ_M", "NSE_EQ_N", "NSE_EQ_O",
         "NSE_EQ_P", "NSE_EQ_Q", "NSE_EQ_R", "NSE_EQ_S", "NSE_EQ_T",
         "NSE_EQ_U", "NSE_EQ_V", "NSE_EQ_W", "NSE_EQ_X", "NSE_EQ_Y"]


def panel(seed: int = 3, vol: float = 0.01) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0, vol, size=(len(SESSIONS), len(NAMES)))
    return pd.DataFrame(100.0 * np.exp(np.cumsum(steps, axis=0)),
                        index=SESSIONS, columns=NAMES)


def event(isin: str, stamp: str) -> Announcement:
    return Announcement(isin=isin, symbol=isin, announced_at=datetime.fromisoformat(stamp),
                        period_end="31-Dec-2023", consolidated=False)


# --------------------------------------------------------------------------
# the reaction session decides everything
# --------------------------------------------------------------------------


def test_a_filing_before_the_close_reacts_the_same_session() -> None:
    placed = reaction_sessions([event("A", "2024-01-10T11:00:00")], SESSIONS)
    assert placed.loc[0, "session"] == pd.Timestamp("2024-01-10")


def test_a_filing_after_the_close_reacts_the_next_session() -> None:
    """Off by one here puts the announcement jump INSIDE the trade, which is the
    single way this study could manufacture its own result."""
    placed = reaction_sessions([event("A", "2024-01-10T17:49:00")], SESSIONS)
    assert placed.loc[0, "session"] == pd.Timestamp("2024-01-11")


def test_a_weekend_filing_reacts_on_the_next_trading_session() -> None:
    """2024-01-13 is a Saturday. A +1-calendar-day rule would place it on Sunday."""
    placed = reaction_sessions([event("A", "2024-01-13T10:00:00")], SESSIONS)
    assert placed.loc[0, "session"] == pd.Timestamp("2024-01-15")


def test_a_filing_after_the_panel_ends_is_dropped_not_clamped() -> None:
    """Clamping it to the final bar would invent a reaction that never happened."""
    assert reaction_sessions([event("A", "2030-01-10T10:00:00")], SESSIONS).empty


def test_the_after_close_flag_travels_with_the_event() -> None:
    placed = reaction_sessions([event("A", "2024-01-10T17:49:00"),
                                event("B", "2024-01-10T11:00:00")], SESSIONS)
    assert list(placed["after_close"]) == [True, False]


def test_an_empty_calendar_yields_an_empty_table() -> None:
    assert reaction_sessions([], SESSIONS).empty


def test_the_lake_column_is_the_isin_directory_name() -> None:
    assert lake_column("INE002A01018") == "NSE_EQ_INE002A01018"


# --------------------------------------------------------------------------
# the surprise measure
# --------------------------------------------------------------------------


def test_abnormal_returns_remove_the_market_move() -> None:
    """A day on which everything falls 3% is not 25 bad surprises."""
    closes = panel()
    closes.iloc[100] = closes.iloc[99] * 0.97
    abnormal = abnormal_returns(closes)
    assert abs(float(abnormal.iloc[100].mean())) < 1e-12


def test_a_thin_session_has_no_market_estimate() -> None:
    closes = panel().iloc[:, :5]
    assert abnormal_returns(closes).iloc[50].isna().all()


def test_the_surprise_is_standardised_by_trailing_volatility() -> None:
    """The same rupee move must score higher for a quiet name than a wild one."""
    closes = panel(vol=0.005)
    closes["NSE_EQ_A"] = 100.0 * np.exp(np.cumsum(
        np.random.default_rng(1).normal(0.0, 0.03, len(SESSIONS))))
    session = SESSIONS[150]
    calm, wild = closes.copy(), closes.copy()
    # Give a calm name and a wild name an identical +6% announcement move.
    for frame, name in ((calm, "NSE_EQ_B"), (wild, "NSE_EQ_A")):
        frame.loc[session:, name] = frame.loc[session:, name] * 1.06

    scores = {}
    for frame, name in ((calm, "NSE_EQ_B"), (wild, "NSE_EQ_A")):
        table = pd.DataFrame([{"isin": "x", "column": name, "session": session,
                               "announced_at": session, "after_close": False}])
        scores[name] = float(surprise_scores(table, frame)["score"].iloc[0])
    assert scores["NSE_EQ_B"] > scores["NSE_EQ_A"]


def test_the_event_is_excluded_from_its_own_volatility() -> None:
    """Including the reaction in the denominator shrinks every large surprise by
    exactly the amount that made it large."""
    closes = panel()
    session = SESSIONS[150]
    table = pd.DataFrame([{"isin": "x", "column": "NSE_EQ_A", "session": session,
                           "announced_at": session, "after_close": False}])

    modest = closes.copy()
    modest.loc[session:, "NSE_EQ_A"] *= 1.05
    huge = closes.copy()
    huge.loc[session:, "NSE_EQ_A"] *= 1.30

    small = float(surprise_scores(table, modest)["score"].iloc[0])
    large = float(surprise_scores(table, huge)["score"].iloc[0])
    assert large > small


def test_scores_are_clipped_not_dropped() -> None:
    """A 40-sigma print is a failed measurement, but its SIGN is still news."""
    closes = panel()
    session = SESSIONS[150]
    closes.loc[session:, "NSE_EQ_A"] *= 5.0
    table = pd.DataFrame([{"isin": "x", "column": "NSE_EQ_A", "session": session,
                           "announced_at": session, "after_close": False}])
    scored = surprise_scores(table, closes)
    assert len(scored) == 1
    assert scored["score"].iloc[0] == pytest.approx(MAX_ABS_SCORE)


def test_an_event_before_enough_history_is_not_scored() -> None:
    closes = panel()
    session = SESSIONS[5]
    table = pd.DataFrame([{"isin": "x", "column": "NSE_EQ_A", "session": session,
                           "announced_at": session, "after_close": False}])
    assert surprise_scores(table, closes).empty


def test_an_event_on_a_name_absent_from_the_lake_is_dropped() -> None:
    closes = panel()
    table = pd.DataFrame([{"isin": "x", "column": "NSE_EQ_MISSING",
                           "session": SESSIONS[150], "announced_at": SESSIONS[150],
                           "after_close": False}])
    assert surprise_scores(table, closes).empty


# --------------------------------------------------------------------------
# prints NSE could not have traded
# --------------------------------------------------------------------------


def test_a_one_session_dip_and_recovery_disqualifies_the_name() -> None:
    """INE806C01018's actual shape: INR 153 -> 2.85 -> 147 in three sessions."""
    closes = panel()
    closes.iloc[100, closes.columns.get_loc("NSE_EQ_A")] *= 0.02
    assert "NSE_EQ_A" in names_with_impossible_prints(closes)


def test_a_placeholder_block_disqualifies_the_name() -> None:
    """INE959A01019's actual shape: six sessions at INR 0.15, then 553.35. No
    single-bar spike filter sees this, which is why the NAME is excluded."""
    closes = panel()
    column = closes.columns.get_loc("NSE_EQ_B")
    closes.iloc[100:106, column] = 0.15
    assert "NSE_EQ_B" in names_with_impossible_prints(closes)


def test_a_zero_close_disqualifies_the_name() -> None:
    """A zero close is a missing price, not a price of zero -- the same rule
    pairs_signal applies before taking a log."""
    closes = panel()
    closes.iloc[100, closes.columns.get_loc("NSE_EQ_C")] = 0.0
    assert "NSE_EQ_C" in names_with_impossible_prints(closes)


def test_an_ordinary_series_is_left_alone() -> None:
    """A 20% circuit-limit move must not be mistaken for a bad print."""
    closes = panel(vol=0.005)
    closes.iloc[100:, closes.columns.get_loc("NSE_EQ_D")] *= 1.19
    assert "NSE_EQ_D" not in names_with_impossible_prints(closes)


def test_dropping_removes_the_columns_and_reports_them() -> None:
    closes = panel()
    closes.iloc[100, closes.columns.get_loc("NSE_EQ_A")] = 0.0
    kept, dropped = drop_impossible_names(closes)
    assert dropped == ["NSE_EQ_A"]
    assert "NSE_EQ_A" not in kept.columns
    assert kept.shape[1] == closes.shape[1] - 1


# --------------------------------------------------------------------------
# the drift profile: whether the jump leaked into the trade
# --------------------------------------------------------------------------


def test_horizon_zero_is_the_reaction_bar_and_the_rest_is_after_it() -> None:
    """Horizon 0 is the jump the book never earns. If the whole effect sits there
    and nothing follows, there is no drift and a positive backtest is an
    accounting error."""
    closes = panel(vol=0.001)
    session = SESSIONS[150]
    # A +10% jump on the reaction bar, then a flat path afterwards.
    closes.loc[session:, "NSE_EQ_A"] *= 1.10
    table = pd.DataFrame([{"isin": "a", "column": "NSE_EQ_A", "session": session,
                           "announced_at": session, "after_close": False, "score": 2.0},
                          {"isin": "b", "column": "NSE_EQ_B", "session": session,
                           "announced_at": session, "after_close": False, "score": -2.0}])
    profile = drift_profile(table, closes, horizons=(0, 5))
    assert profile.loc[0, "spread_bps"] > 500.0
    assert abs(profile.loc[5, "spread_bps"]) < profile.loc[0, "spread_bps"]


def test_the_profile_reports_a_median_beside_the_mean() -> None:
    """The mean alone cannot distinguish a finding from one impossible print; the
    two disagreeing by two orders of magnitude is exactly how the corrupt names
    were caught."""
    closes = panel()
    table = pd.DataFrame([{"isin": n, "column": n, "session": SESSIONS[150],
                           "announced_at": SESSIONS[150], "after_close": False,
                           "score": 1.0 if i % 2 else -1.0}
                          for i, n in enumerate(NAMES[:10])])
    profile = drift_profile(table, closes, horizons=(1, 5))
    assert {"spread_bps", "median_spread_bps", "t_stat"} <= set(profile.columns)


def test_an_empty_event_set_profiles_without_raising() -> None:
    empty = pd.DataFrame(columns=["session", "column", "score"])
    profile = drift_profile(empty, panel(), horizons=(0, 1))
    assert profile["n_good"].sum() == 0


# --------------------------------------------------------------------------
# the universe filter
# --------------------------------------------------------------------------


def test_only_universe_members_are_traded() -> None:
    """Without this the book trades the microcap tail, which is what moved A1's
    cash cell from -6.53 to +40.64 bps when the lake widened."""
    closes = panel()
    membership = pd.DataFrame(False, index=SESSIONS, columns=NAMES)
    membership["NSE_EQ_A"] = True
    table = pd.DataFrame([
        {"isin": "a", "column": "NSE_EQ_A", "session": SESSIONS[150],
         "announced_at": SESSIONS[150], "after_close": False, "score": 1.0},
        {"isin": "b", "column": "NSE_EQ_B", "session": SESSIONS[150],
         "announced_at": SESSIONS[150], "after_close": False, "score": 1.0},
    ])
    kept = restrict_to_universe(table, membership)
    assert list(kept["column"]) == ["NSE_EQ_A"]


def test_membership_is_read_on_the_reaction_session_not_today() -> None:
    membership = pd.DataFrame(False, index=SESSIONS, columns=NAMES)
    membership.loc[SESSIONS[150], "NSE_EQ_A"] = True
    early = pd.DataFrame([{"isin": "a", "column": "NSE_EQ_A", "session": SESSIONS[100],
                           "announced_at": SESSIONS[100], "after_close": False, "score": 1.0}])
    assert restrict_to_universe(early, membership).empty


# --------------------------------------------------------------------------
# the book
# --------------------------------------------------------------------------


def scored_events(rows: list[tuple[str, int, float]]) -> pd.DataFrame:
    return pd.DataFrame([
        {"isin": name, "column": name, "session": SESSIONS[i],
         "announced_at": SESSIONS[i], "after_close": False, "score": score}
        for name, i, score in rows
    ])


def test_a_position_is_held_for_exactly_the_declared_horizon() -> None:
    params = EarningsParams(holding_sessions=5, construction="signed", leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 2.0)]), params, slots=10.0)
    held = positions["NSE_EQ_A"] != 0.0
    assert held.sum() == 5
    assert bool(held.iloc[10]) and bool(held.iloc[14]) and not bool(held.iloc[15])


def test_nothing_is_held_before_the_reaction_session() -> None:
    """The bar the position first appears on is the reaction session, and the
    backtester earns it from the NEXT bar -- so the jump is never in the trade."""
    params = EarningsParams(holding_sessions=5, leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 2.0)]), params, slots=10.0)
    assert float(positions["NSE_EQ_A"].iloc[:10].abs().sum()) == 0.0


def test_signed_stakes_the_same_size_whatever_the_surprise() -> None:
    params = EarningsParams(holding_sessions=5, construction="signed", leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 0.4), ("NSE_EQ_B", 10, 3.9)]), params)
    row = positions.loc[SESSIONS[10]]
    assert row["NSE_EQ_A"] == pytest.approx(row["NSE_EQ_B"])


def test_graded_stakes_the_surprise() -> None:
    params = EarningsParams(holding_sessions=5, construction="graded", leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 0.4), ("NSE_EQ_B", 10, 3.9)]), params)
    row = positions.loc[SESSIONS[10]]
    assert row["NSE_EQ_B"] > row["NSE_EQ_A"] > 0.0


def test_a_busy_reporting_day_does_not_shrink_anyone_s_stake() -> None:
    """The defect that produced +5,516 bps on the first run. Dividing a fixed
    per-day budget among that day's filers made a bet's size depend on how many
    OTHER companies happened to report -- nothing to do with the signal, and it
    inflated edge per round trip by more than an order of magnitude."""
    params = EarningsParams(holding_sessions=5, construction="signed", leg="longonly")
    lonely = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 1.0)]), params, slots=10.0)
    crowded = earnings_positions(
        panel(),
        scored_events([(name, 10, 1.0) for name in NAMES[:20]]),
        params, slots=10.0)
    assert crowded.loc[SESSIONS[10], "NSE_EQ_A"] == pytest.approx(
        lonely.loc[SESSIONS[10], "NSE_EQ_A"])


def test_two_events_on_one_name_add() -> None:
    """A company that surprises twice while the first position is live is two
    pieces of news, not one held twice as long."""
    params = EarningsParams(holding_sessions=5, construction="signed", leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 1.0), ("NSE_EQ_A", 12, 1.0)]),
        params, slots=10.0)
    assert positions.loc[SESSIONS[12], "NSE_EQ_A"] == pytest.approx(
        2.0 * positions.loc[SESSIONS[10], "NSE_EQ_A"])


def test_a_live_position_is_not_resized_when_a_new_event_fires() -> None:
    """Turnover at entry and exit only. Renormalising the live book daily would
    charge 22.70 bps of delivery cost on the whole book every session."""
    params = EarningsParams(holding_sessions=5, construction="signed", leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 1.0), ("NSE_EQ_B", 12, 1.0)]),
        params, slots=10.0)
    assert positions.loc[SESSIONS[13], "NSE_EQ_A"] == positions.loc[SESSIONS[10], "NSE_EQ_A"]


def test_one_position_turns_over_exactly_twice() -> None:
    params = EarningsParams(holding_sessions=5, construction="signed", leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 1.0)]), params, slots=10.0)
    assert int((positions.diff().abs().sum(axis=1) > 0.0).sum()) == 2


def test_the_stake_is_the_book_divided_by_the_slot_count() -> None:
    params = EarningsParams(holding_sessions=5, leg="longonly", gross_notional=1_000_000.0)
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 1.0)]), params, slots=10.0)
    assert positions.loc[SESSIONS[10], "NSE_EQ_A"] == pytest.approx(100_000.0)


def test_slots_are_sized_to_a_peak_season_not_its_average() -> None:
    """Sizing to the mean would put the book at several times its capital every
    February; sizing to the peak leaves it partly in cash between seasons."""
    params = EarningsParams(holding_sessions=5, leg="longonly")
    busy = scored_events([(name, 10, 1.0) for name in NAMES[:20]])
    quiet = scored_events([("NSE_EQ_A", 100, 1.0)])
    slots = sizing_slots(pd.concat([busy, quiet]), SESSIONS, params)
    assert slots >= 20.0


def test_an_empty_calendar_still_yields_a_usable_slot_count() -> None:
    params = EarningsParams(holding_sessions=5)
    assert sizing_slots(pd.DataFrame(columns=["session"]), SESSIONS, params) >= 1.0


def test_a_neutral_book_takes_both_sides() -> None:
    params = EarningsParams(holding_sessions=5, construction="signed", leg="neutral")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 2.0), ("NSE_EQ_B", 10, -1.0)]),
        params, slots=10.0)
    row = positions.loc[SESSIONS[10]]
    assert row["NSE_EQ_A"] > 0.0 > row["NSE_EQ_B"]
    assert float(row.sum()) == pytest.approx(0.0)


def test_a_longonly_book_drops_the_bad_news_entirely() -> None:
    """Not a zero-size position -- no position, so it is not counted as breadth
    the capacity gate then divides the book across."""
    params = EarningsParams(holding_sessions=5, construction="signed", leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 3.0), ("NSE_EQ_B", 10, -2.0)]),
        params, slots=10.0)
    row = positions.loc[SESSIONS[10]]
    assert row["NSE_EQ_A"] > 0.0
    assert row["NSE_EQ_B"] == 0.0


def test_a_longonly_book_with_only_bad_news_is_flat() -> None:
    params = EarningsParams(holding_sessions=5, leg="longonly")
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, -3.0)]), params, slots=10.0)
    assert float(positions.abs().sum().sum()) == 0.0


def test_a_stake_below_the_dust_floor_is_not_taken() -> None:
    """A graded book stakes a near-zero surprise at effectively nothing, and
    nobody sends that order."""
    params = EarningsParams(holding_sessions=5, construction="graded", leg="longonly",
                            gross_notional=1_000_000.0)
    positions = earnings_positions(
        panel(), scored_events([("NSE_EQ_A", 10, 1e-6)]), params, slots=10.0)
    assert float(positions.abs().sum().sum()) == 0.0


def test_a_session_with_no_live_event_is_flat() -> None:
    closes = panel()
    params = EarningsParams(holding_sessions=5, leg="longonly")
    positions = earnings_positions(
        closes, scored_events([("NSE_EQ_A", 10, 2.0)]), params, slots=10.0)
    assert float(positions.loc[SESSIONS[50]].abs().sum()) == 0.0


def test_concurrent_names_counts_only_exposed_sessions() -> None:
    """Averaging over the flat sessions too would report a breadth the book never
    had."""
    closes = panel()
    params = EarningsParams(holding_sessions=5, leg="longonly")
    positions = earnings_positions(
        closes, scored_events([("NSE_EQ_A", 10, 2.0), ("NSE_EQ_B", 10, 1.0)]),
        params, slots=10.0)
    assert concurrent_names(positions) == pytest.approx(2.0)


def test_an_empty_book_reports_no_breadth() -> None:
    assert concurrent_names(pd.DataFrame(0.0, index=SESSIONS, columns=NAMES)) == 0.0


# --------------------------------------------------------------------------
# where the calendar stops
# --------------------------------------------------------------------------


def seasonal_calendar(n_seasons: int, stragglers: int) -> pd.DataFrame:
    """Two dense filing months then a quiet one, repeating -- then the tail."""
    rows: list[dict] = []
    start = pd.Timestamp("2016-01-15")
    for season in range(n_seasons):
        base = start + pd.DateOffset(months=3 * season)
        for month in (0, 1):
            stamp = base + pd.DateOffset(months=month)
            rows += [{"session": stamp}] * 700
        rows += [{"session": base + pd.DateOffset(months=2)}] * 12
    tail = start + pd.DateOffset(months=3 * n_seasons)
    for month in range(6):
        rows += [{"session": tail + pd.DateOffset(months=month)}] * stragglers
    return pd.DataFrame(rows)


def test_the_coverage_end_ignores_the_straggler_tail() -> None:
    """NSE's record ends abruptly: full seasons, then a handful of defaulters
    filing years late. Running the panel into that tail would score a flat book
    out of sample and call it decay."""
    calendar = seasonal_calendar(n_seasons=12, stragglers=20)
    end = calendar_coverage_end(calendar)
    assert end is not None
    assert end < pd.Timestamp("2016-01-15") + pd.DateOffset(months=36)


def test_a_quiet_month_inside_a_live_season_does_not_end_coverage() -> None:
    """The month between two reporting seasons carries a dozen filings, which is
    indistinguishable from the tail if months are thresholded one at a time --
    hence the three-month window."""
    calendar = seasonal_calendar(n_seasons=12, stragglers=0)
    end = calendar_coverage_end(calendar)
    assert end is not None
    # The last dense season starts 33 months in; coverage must reach it.
    assert end >= pd.Timestamp("2016-01-15") + pd.DateOffset(months=33)


def test_an_empty_calendar_has_no_coverage_end() -> None:
    assert calendar_coverage_end(pd.DataFrame({"session": pd.DatetimeIndex([])})) is None


# --------------------------------------------------------------------------
# the declared grid is the declared grid
# --------------------------------------------------------------------------


def test_an_undeclared_holding_period_is_refused() -> None:
    """A configuration invented after seeing results is a new trial wearing an
    old one's label."""
    with pytest.raises(ValueError):
        EarningsParams(holding_sessions=13)


def test_an_undeclared_construction_or_leg_is_refused() -> None:
    with pytest.raises(ValueError):
        EarningsParams(construction="whatever")
    with pytest.raises(ValueError):
        EarningsParams(leg="shortonly")


def test_the_label_identifies_the_cell() -> None:
    assert EarningsParams(21, "graded", "neutral").label == "a8pead_h21_graded_neutral"


# --------------------------------------------------------------------------
# pandas version independence
# --------------------------------------------------------------------------


def test_no_research_module_calls_pct_change_without_declaring_fill_method() -> None:
    """A lint, because this defect is invisible and recurs by omission.

    pandas 2.x pads the previous value forward in `pct_change()` and 3.x does
    not, and THIS REPO HAS BOTH INSTALLED -- `python3` is 2.1.4 and
    `.venv/bin/python` is 3.0.5. On A8's panel, which is 35.5% NaN, the two
    disagree about which names are corrupt: 67 honestly against 133 padded. A
    result that depends on the interpreter is not a result, so the argument must
    always be explicit rather than defaulted.
    """
    import pathlib
    import re

    offenders = []
    # Path is relative to the repo root (pytest's rootdir). A glob that matches
    # nothing makes this guard pass silently, which it did from the layout
    # flattening until 2026-09-23 -- so an empty match is itself a failure.
    sources = sorted(pathlib.Path("research/data/research").glob("*.py"))
    assert sources, "no research modules found; run pytest from the repo root"
    for path in sources:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.pct_change\(\s*\)", line):
                offenders.append(f"{path}:{n}")
    assert not offenders, (
        "pct_change() without fill_method is pandas-version-dependent: " + ", ".join(offenders))


def test_a_gap_does_not_become_a_corrupt_name() -> None:
    """The concrete consequence at A8's own exclusion step. A name that stops
    printing and resumes higher is illiquid, not corrupt -- padding turns the gap
    into one enormous synthetic return and excludes a healthy company."""
    import numpy as np
    import pandas as pd

    from data.research.earnings_signal import names_with_impossible_prints

    index = pd.bdate_range("2024-01-01", periods=6)
    closes = pd.DataFrame({
        "GAPPY": [100.0, 100.0, np.nan, np.nan, 180.0, 180.0],   # +80% across a gap
        "CLEAN": [50.0, 50.5, 51.0, 51.5, 52.0, 52.5],
    }, index=index)
    assert names_with_impossible_prints(closes) == []
