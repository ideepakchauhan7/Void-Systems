from __future__ import annotations

from datetime import datetime

from data.research.earnings_calendar import (
    Announcement,
    deduplicate,
    parse_announced_at,
    to_announcements,
)


def row(**kw) -> dict:
    base = {
        "isin": "INE002A01018",
        "symbol": "RELIANCE",
        "broadCastDate": "23-Mar-2016 17:49:41",
        "toDate": "31-Dec-2015",
        "consolidated": "Non-Consolidated",
    }
    base.update(kw)
    return base


# --------------------------------------------------------------------------
# timestamps decide the event day
# --------------------------------------------------------------------------


def test_the_nse_timestamp_format_parses() -> None:
    assert parse_announced_at("23-Mar-2016 17:49:41") == datetime(2016, 3, 23, 17, 49, 41)


def test_a_date_without_a_time_still_parses() -> None:
    assert parse_announced_at("23-Mar-2016") == datetime(2016, 3, 23)


def test_an_unparseable_stamp_returns_none_rather_than_a_guess() -> None:
    for value in ("", "   ", "2016-03-23", "garbage"):
        assert parse_announced_at(value) is None


def test_an_announcement_after_the_close_is_tradable_only_next_session() -> None:
    """The single most consequential field in a drift study. Off by one session
    and the event-day jump lands on the wrong side of the entry, which turns a
    measurement of the drift into a measurement of the jump."""
    after = to_announcements([row(broadCastDate="23-Mar-2016 17:49:41")])[0]
    before = to_announcements([row(broadCastDate="23-Mar-2016 11:05:00")])[0]

    assert after.tradable_from_next_session
    assert not before.tradable_from_next_session


def test_an_announcement_exactly_at_the_close_is_not_tradable_that_session() -> None:
    at_close = to_announcements([row(broadCastDate="23-Mar-2016 15:30:00")])[0]
    assert at_close.tradable_from_next_session


# --------------------------------------------------------------------------
# rows that cannot be placed against a price series are dropped
# --------------------------------------------------------------------------


def test_a_row_without_an_isin_is_dropped() -> None:
    """ISIN is what joins to the lake's NSE_EQ_<ISIN> directories. Without it the
    event cannot be attached to a price series at all."""
    assert to_announcements([row(isin="")]) == []


def test_a_row_without_a_usable_timestamp_is_dropped() -> None:
    """An event on an unknown date is worse than no event."""
    assert to_announcements([row(broadCastDate="")]) == []


def test_consolidated_is_read_from_the_text_not_assumed() -> None:
    assert to_announcements([row(consolidated="Consolidated")])[0].consolidated
    assert not to_announcements([row(consolidated="Non-Consolidated")])[0].consolidated


# --------------------------------------------------------------------------
# one event per company-period, dated when the market learned it
# --------------------------------------------------------------------------


def test_standalone_and_consolidated_filings_collapse_to_one_event() -> None:
    """A company files both for the same quarter. That is one piece of news."""
    events = deduplicate(to_announcements([
        row(consolidated="Non-Consolidated", broadCastDate="23-Mar-2016 17:49:41"),
        row(consolidated="Consolidated", broadCastDate="23-Mar-2016 18:20:00"),
    ]))
    assert len(events) == 1


def test_the_earliest_filing_dates_the_event() -> None:
    """The market learns the number when the FIRST of them is disseminated.
    Keeping the latest would date the news after the price had moved and
    understate the drift -- the error would flatter the strategy."""
    events = deduplicate(to_announcements([
        row(broadCastDate="25-Mar-2016 09:00:00", consolidated="Consolidated"),
        row(broadCastDate="23-Mar-2016 17:49:41"),
    ]))
    assert events[0].announced_at == datetime(2016, 3, 23, 17, 49, 41)


def test_different_quarters_are_different_events() -> None:
    events = deduplicate(to_announcements([
        row(toDate="31-Dec-2015", broadCastDate="23-Mar-2016 17:49:41"),
        row(toDate="31-Mar-2016", broadCastDate="20-Jun-2016 17:00:00"),
    ]))
    assert len(events) == 2


def test_different_companies_are_different_events() -> None:
    events = deduplicate(to_announcements([
        row(isin="INE002A01018"),
        row(isin="INE009A01021", symbol="INFY"),
    ]))
    assert len(events) == 2


def test_events_come_back_in_chronological_order() -> None:
    """A drift study walks events forward; unsorted input is how a lookahead
    slips in unnoticed."""
    events = deduplicate(to_announcements([
        row(isin="A", toDate="31-Dec-2015", broadCastDate="25-Mar-2016 10:00:00"),
        row(isin="B", toDate="31-Dec-2015", broadCastDate="21-Mar-2016 10:00:00"),
        row(isin="C", toDate="31-Dec-2015", broadCastDate="23-Mar-2016 10:00:00"),
    ]))
    assert [e.isin for e in events] == ["B", "C", "A"]


def test_an_empty_feed_yields_no_events() -> None:
    assert deduplicate(to_announcements([])) == []
