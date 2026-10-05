from __future__ import annotations

import json
from pathlib import Path

from data.research.historical_data_quality_gate import (
    CLEAN_MAX_INVALID_OHLC_RATE,
    CLEAN_MAX_ZERO_VOLUME_RATE,
    NORMAL_SESSION_MINUTES,
    OPS_ONLY,
    PARTIAL,
    REJECTED,
    RESEARCH_CLEAN,
    DayStats,
    accumulate_day_stats,
    audit_historical_lake,
    classify_historical_quality,
    expected_bars_for,
    identify_short_session_dates,
    iter_lake_records,
    quality_allows_backtest,
    summarize_lake,
)


def bar(instrument: str, date: str, minute_index: int, *, close: float = 100.0, **overrides) -> dict:
    """One well-formed 1-minute candle at session-open + minute_index."""
    total = 9 * 60 + 15 + minute_index
    row = {
        "instrument_key": instrument,
        "unit": "minutes",
        "interval": 1,
        "ts": f"{date[:4]}-{date[4:6]}-{date[6:]}T{total // 60:02d}:{total % 60:02d}:00+05:30",
        "open": close,
        "high": close + 0.5,
        "low": close - 0.5,
        "close": close,
        "volume": 1000,
        "oi": 0,
    }
    row.update(overrides)
    return row


def full_day(instrument: str, date: str, *, close: float = 100.0, bars: int = NORMAL_SESSION_MINUTES) -> list[dict]:
    return [bar(instrument, date, i, close=close) for i in range(bars)]


def test_expected_bars_for_units() -> None:
    assert expected_bars_for("minutes", 1) == 375
    assert expected_bars_for("minutes", 5) == 75
    assert expected_bars_for("hours", 1) == 6
    assert expected_bars_for("days", 1) == 1


def test_accumulate_counts_bars_and_dates() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats(full_day("A", "20240102"), stats)
    accumulate_day_stats(full_day("A", "20240103"), stats)
    assert set(stats) == {("A", "20240102"), ("A", "20240103")}
    assert stats[("A", "20240102")].bars == NORMAL_SESSION_MINUTES
    assert stats[("A", "20240102")].invalid_ohlc == 0


def test_invalid_ohlc_is_detected() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([
        bar("A", "20240102", 0, high=99.0, low=101.0),   # high below low
        bar("A", "20240102", 1, high=100.0, open=105.0),  # high below open
        bar("A", "20240102", 2, close=-5.0),              # non-positive price
        {**bar("A", "20240102", 3), "close": None},       # missing field
    ], stats)
    assert stats[("A", "20240102")].invalid_ohlc == 4


def test_duplicate_timestamps_are_detected() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([bar("A", "20240102", 0), bar("A", "20240102", 0)], stats)
    assert stats[("A", "20240102")].duplicate_timestamps == 1


def test_different_minutes_are_not_duplicates() -> None:
    # MFT-013: pins the bitmask rewrite of duplicate detection against the
    # obvious false-positive risk -- two DIFFERENT minutes must never count
    # as a duplicate of each other.
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([bar("A", "20240102", 0), bar("A", "20240102", 1)], stats)
    assert stats[("A", "20240102")].duplicate_timestamps == 0
    assert stats[("A", "20240102")].bars == 2


def test_same_minute_different_seconds_is_still_a_duplicate() -> None:
    # MFT-013: the rewrite detects duplicates by minute-of-day rather than
    # by exact timestamp string, which is a deliberate semantic
    # clarification, not an accidental loosening -- two bars claiming the
    # same one-minute bucket ARE duplicates of that bucket regardless of a
    # differing seconds field, and the old exact-string check could have
    # missed exactly this case.
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([
        bar("A", "20240102", 0),
        {**bar("A", "20240102", 0), "ts": "2024-01-02T09:15:47+05:30"},
    ], stats)
    assert stats[("A", "20240102")].duplicate_timestamps == 1


def test_duplicate_unparseable_timestamps_still_detected_via_the_fallback_set() -> None:
    # Bars with no valid minute-of-day (see test_out_of_session_and_bad_timezone_bars
    # for the parse-failure cases) cannot use the bitmask, but an exact
    # repeat of the same malformed string must still count -- the fallback
    # set exists precisely for this rare path.
    stats: dict[tuple[str, str], DayStats] = {}
    naive = {**bar("A", "20240102", 0), "ts": "2024-01-02T10:00:00"}
    accumulate_day_stats([naive, dict(naive)], stats)
    day = stats[("A", "20240102")]
    assert day.bad_timestamps == 2
    assert day.duplicate_timestamps == 1
    assert day.unparseable_timestamps_seen == {"2024-01-02T10:00:00"}


def test_unparseable_timestamps_seen_stays_none_until_actually_needed() -> None:
    # Lazily allocated: a day with only well-formed bars must never
    # instantiate the fallback set at all, since every DayStats object gets
    # one otherwise -- at real `days`-lake scale (~6.6M objects) that ate
    # ~1.4GB for a field almost nothing uses.
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([bar("A", "20240102", 0)], stats)
    assert stats[("A", "20240102")].unparseable_timestamps_seen is None


def test_a_full_session_of_unique_minutes_reports_zero_duplicates_and_bounded_state() -> None:
    # MFT-013: the original set[str]-per-day implementation froze a 15GB
    # machine auditing the real 879-instrument minute lake (~879 x ~1,150
    # days x up to 375 retained timestamp strings each). This is the
    # regression guard: a full normal session (375 unique one-minute bars)
    # must report zero false-positive duplicates, and the per-day state
    # kept for detection must be a single bounded int, not a collection
    # that grows with the bar count.
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats(full_day("A", "20240102"), stats)
    day = stats[("A", "20240102")]
    assert day.bars == NORMAL_SESSION_MINUTES
    assert day.duplicate_timestamps == 0
    assert isinstance(day.seen_minute_mask, int)
    assert day.seen_minute_mask.bit_length() <= 24 * 60  # bounded by minutes in a day, not by bar count
    # Lazily allocated -- stays None (no empty set allocated) unless a
    # timestamp actually fails to parse. This is itself the memory fix:
    # measured at real `days`-lake scale (~6.6M DayStats objects, 11 years
    # x 2,460 instruments), eagerly allocating one here cost ~1.4GB on its
    # own for a field the overwhelming majority of objects never use.
    assert day.unparseable_timestamps_seen is None


def test_out_of_session_and_bad_timezone_bars() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([
        bar("A", "20240102", 0),
        {**bar("A", "20240102", 1), "ts": "2024-01-02T08:00:00+05:30"},   # pre-open
        {**bar("A", "20240102", 2), "ts": "2024-01-02T16:30:00+05:30"},   # post-close
        {**bar("A", "20240102", 3), "ts": "2024-01-02T10:00:00+00:00"},   # wrong offset
        {**bar("A", "20240102", 4), "ts": "2024-01-02T10:00:00"},         # naive
    ], stats)
    day = stats[("A", "20240102")]
    assert day.out_of_session == 2
    assert day.bad_timestamps == 2


def test_zero_volume_bars_counted() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([bar("A", "20240102", 0, volume=0), bar("A", "20240102", 1, volume=500)], stats)
    assert stats[("A", "20240102")].zero_volume == 1


def test_closing_auction_flat_window_is_reported_not_failed() -> None:
    # MFT-227: from 2026-08-03 an F&O cash stock's 15:15-15:27 bars are forward-filled
    # at zero volume (Closing Auction Session). Reported, never counted against the gate.
    def cas_day(instrument: str, date: str) -> list[dict]:
        return [bar(instrument, date, i, volume=0 if 360 <= i <= 372 else 1000)
                for i in range(NORMAL_SESSION_MINUTES)]

    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats(cas_day("NSE_EQ|A", "20260731"), stats)  # before CAS: ignored
    accumulate_day_stats(cas_day("NSE_EQ|A", "20260803"), stats)
    accumulate_day_stats(cas_day("NSE_EQ|A", "20260803"), stats)  # duplicate rows count once
    accumulate_day_stats(cas_day("NSE_INDEX|N", "20260803"), stats)  # not cash equity
    accumulate_day_stats(full_day("NSE_EQ|B", "20260803"), stats)  # not in CAS
    cas = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)["closing_auction"]
    assert (cas["instrument_days"], cas["instruments"], cas["flat_bars"]) == (1, 1, 13)


def test_short_market_session_is_detected_not_blamed_on_instruments() -> None:
    # Diwali Muhurat: every instrument has ~60 bars. That is a real short session,
    # not per-instrument data loss, and must not be scored as incompleteness.
    stats: dict[tuple[str, str], DayStats] = {}
    for instrument in ("A", "B", "C"):
        accumulate_day_stats(full_day(instrument, "20241101", bars=60), stats)
        accumulate_day_stats(full_day(instrument, "20241104"), stats)

    short = identify_short_session_dates(stats, NORMAL_SESSION_MINUTES)
    assert short == {"20241101"}

    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["short_session_dates"] == ["20241101"]
    # The short day is excluded from completeness, so the lake still reads clean.
    assert metrics["day_completeness"] == 1.0
    assert classify_historical_quality(metrics)["classification"] == RESEARCH_CLEAN


def test_single_instrument_shortfall_is_not_a_market_holiday() -> None:
    # Only A is short on 20240102; the median across instruments is full, so this
    # is A's data loss and must count against completeness.
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats(full_day("A", "20240102", bars=60), stats)
    accumulate_day_stats(full_day("B", "20240102"), stats)
    accumulate_day_stats(full_day("C", "20240102"), stats)

    assert identify_short_session_dates(stats, NORMAL_SESSION_MINUTES) == set()
    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["day_completeness"] < 1.0
    assert classify_historical_quality(metrics)["classification"] != RESEARCH_CLEAN


def test_missing_trading_day_reduces_coverage() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    for date in ("20240102", "20240103"):
        for instrument in ("A", "B"):
            accumulate_day_stats(full_day(instrument, date), stats)
    # A is missing an entire day that B has.
    accumulate_day_stats(full_day("B", "20240104"), stats)

    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["day_coverage"] < 1.0
    rows = {row["instrument_key"]: row for row in metrics["per_instrument"]}
    assert rows["A"]["missing_full_session_days"] == 1
    assert rows["A"]["missing_sample"] == ["20240104"]
    assert rows["B"]["missing_full_session_days"] == 0


def test_suspect_overnight_jump_flags_possible_unadjusted_action() -> None:
    # A 1:1 bonus that was NOT back-adjusted shows as a ~50% overnight drop.
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats(full_day("A", "20240102", close=2000.0), stats)
    accumulate_day_stats(full_day("A", "20240103", close=1000.0), stats)

    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["suspect_jump_rate"] > 0.0
    result = classify_historical_quality(metrics)
    assert result["classification"] != RESEARCH_CLEAN
    assert any("unadjusted corporate action" in note for note in result["notes"])


def test_clean_lake_classifies_research_clean() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    for date in ("20240102", "20240103", "20240104"):
        for instrument in ("A", "B"):
            accumulate_day_stats(full_day(instrument, date), stats)
    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    result = classify_historical_quality(metrics)
    assert result["classification"] == RESEARCH_CLEAN
    assert result["notes"] == []


def test_empty_lake_is_rejected() -> None:
    metrics = summarize_lake({}, expected_bars=NORMAL_SESSION_MINUTES)
    result = classify_historical_quality(metrics)
    assert result["classification"] == REJECTED
    assert not quality_allows_backtest({"classification": REJECTED, "alpha_allowed": False})


def test_structural_corruption_is_rejected_outright() -> None:
    corrupt = {"total_bars": 1000, "instruments": 2, "invalid_ohlc_rate": 0.5, "bad_timestamp_rate": 0.0}
    assert classify_historical_quality(corrupt)["classification"] == REJECTED
    bad_time = {"total_bars": 1000, "instruments": 2, "invalid_ohlc_rate": 0.0, "bad_timestamp_rate": 0.5}
    assert classify_historical_quality(bad_time)["classification"] == REJECTED


def test_partial_and_ops_only_tiers() -> None:
    partial = {
        "total_bars": 100_000, "instruments": 5,
        "day_completeness": 0.90, "day_coverage": 0.90,
        "invalid_ohlc_rate": 0.0, "duplicate_rate": 0.0, "out_of_session_rate": 0.0,
        "zero_volume_rate": 0.05, "bad_timestamp_rate": 0.0, "suspect_jump_rate": 0.0,
    }
    assert classify_historical_quality(partial)["classification"] == PARTIAL

    sparse = {**partial, "day_completeness": 0.30, "day_coverage": 0.30}
    assert classify_historical_quality(sparse)["classification"] == OPS_ONLY


def test_quality_allows_backtest_contract() -> None:
    assert quality_allows_backtest({"classification": RESEARCH_CLEAN, "alpha_allowed": True})
    assert not quality_allows_backtest({"classification": RESEARCH_CLEAN, "alpha_allowed": False})
    assert not quality_allows_backtest({"classification": PARTIAL, "alpha_allowed": True})
    assert not quality_allows_backtest(None)


def test_iter_lake_records_reads_jsonl_and_skips_corrupt_lines(tmp_path: Path) -> None:
    path = tmp_path / "part.jsonl"
    path.write_text(
        json.dumps(bar("A", "20240102", 0)) + "\n"
        + "{not json}\n"
        + "\n"
        + json.dumps(bar("A", "20240102", 1)) + "\n",
        encoding="utf-8",
    )
    assert len(list(iter_lake_records(path))) == 2


def test_audit_end_to_end_over_a_real_lake_layout(tmp_path: Path) -> None:
    root = tmp_path / "market_data"
    for instrument, safe in (("NSE_EQ|X", "NSE_EQ_X"), ("NSE_EQ|Y", "NSE_EQ_Y")):
        target = root / "intraday_minutes_1" / safe / "date=20260830"
        target.mkdir(parents=True)
        rows = []
        for date in ("20240102", "20240103"):
            rows.extend(full_day(instrument, date))
        (target / "2024-01.jsonl").write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
        )

    payload = audit_historical_lake(lake_root=root, unit="minutes", interval=1)
    assert payload["classification"] == RESEARCH_CLEAN
    assert payload["alpha_allowed"] is True
    assert payload["metrics"]["instruments"] == 2
    assert payload["metrics"]["total_bars"] == 2 * 2 * NORMAL_SESSION_MINUTES
    assert payload["metrics"]["files_read"] == 2
    assert "backtest_input" in payload["recommended_use"]


def test_audit_missing_lake_root_is_rejected(tmp_path: Path) -> None:
    payload = audit_historical_lake(lake_root=tmp_path / "nope", unit="minutes", interval=1)
    assert payload["classification"] == REJECTED
    assert payload["alpha_allowed"] is False


def test_indices_are_exempt_from_the_zero_volume_check() -> None:
    # Regression: indices report no traded volume by construction, so scoring
    # them for it marked every index bar as suspect. On a real 12-instrument
    # lake with 4 indices this alone produced a 33% "zero volume" rate and
    # demoted a clean lake to PARTIAL.
    stats: dict[tuple[str, str], DayStats] = {}
    for date in ("20240102", "20240103"):
        accumulate_day_stats(full_day("NSE_EQ|X", date), stats)
        accumulate_day_stats(
            [{**b, "volume": 0} for b in full_day("NSE_INDEX|Nifty 50", date)], stats
        )

    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["index_instruments"] == 1
    # Half the bars carry zero volume, but all of them are index bars.
    assert metrics["zero_volume_rate"] == 0.0
    assert classify_historical_quality(metrics)["classification"] == RESEARCH_CLEAN


def test_traded_instrument_zero_volume_still_counts() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    accumulate_day_stats([{**b, "volume": 0} for b in full_day("NSE_EQ|THIN", "20240102")], stats)
    accumulate_day_stats(full_day("NSE_EQ|LIQUID", "20240102"), stats)
    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["zero_volume_rate"] > CLEAN_MAX_ZERO_VOLUME_RATE
    assert classify_historical_quality(metrics)["classification"] != RESEARCH_CLEAN


def test_special_sessions_are_exempt_from_the_out_of_session_check() -> None:
    # Regression: Diwali Muhurat trades in the EVENING (~18:00-19:00 IST). Judged
    # against normal 09:15-15:30 hours, an entire legitimate session reads as
    # out-of-hours data corruption.
    stats: dict[tuple[str, str], DayStats] = {}
    for instrument in ("NSE_EQ|A", "NSE_EQ|B", "NSE_EQ|C"):
        accumulate_day_stats(full_day(instrument, "20241104"), stats)
        muhurat = [
            {
                **bar(instrument, "20241101", 0),
                "ts": f"2024-11-01T{18 + (i // 60):02d}:{i % 60:02d}:00+05:30",
            }
            for i in range(60)
        ]
        accumulate_day_stats(muhurat, stats)

    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["short_session_dates"] == ["20241101"]
    # Every Muhurat bar sits outside normal hours, yet the rate stays clean
    # because those bars are scored against the special-session date, not the
    # normal-session denominator.
    assert metrics["out_of_session_rate"] == 0.0
    assert classify_historical_quality(metrics)["classification"] == RESEARCH_CLEAN


def test_out_of_session_bars_on_a_normal_day_still_count() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    for instrument in ("NSE_EQ|A", "NSE_EQ|B", "NSE_EQ|C"):
        rows = full_day(instrument, "20240102")
        rows.append({**bar(instrument, "20240102", 0), "ts": "2024-01-02T18:30:00+05:30"})
        accumulate_day_stats(rows, stats)
    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["short_session_dates"] == []
    assert metrics["out_of_session_rate"] > 0.0


def test_isolated_upstream_bad_bars_do_not_block_a_clean_lake() -> None:
    # Two defective bars in ~5M is Upstox's own data (both 2024-06-25 opening
    # bars, where low > open), not something this repo can fix. A gate that stays
    # red forever over it would simply be ignored. Driven through the classifier
    # directly because the tolerance is a RATE -- a fixture lake small enough to
    # build in a test cannot express 4e-7.
    clean_shape = {
        "total_bars": 5_155_796,
        "instruments": 12,
        "day_completeness": 0.9999,
        "day_coverage": 0.996,
        "duplicate_rate": 0.0,
        "out_of_session_rate": 0.0,
        "zero_volume_rate": 0.001,
        "bad_timestamp_rate": 0.0,
        "suspect_jump_rate": 0.0,
    }
    isolated = {**clean_shape, "invalid_ohlc_bars": 2, "invalid_ohlc_rate": 2 / 5_155_796}
    assert isolated["invalid_ohlc_rate"] <= CLEAN_MAX_INVALID_OHLC_RATE
    assert classify_historical_quality(isolated)["classification"] == RESEARCH_CLEAN

    # Above the clean tolerance but below outright corruption: demoted, with the
    # absolute bar count in the note so the reader can judge severity.
    elevated = {**clean_shape, "invalid_ohlc_bars": 1_000, "invalid_ohlc_rate": 1_000 / 5_155_796}
    result = classify_historical_quality(elevated)
    assert result["classification"] != RESEARCH_CLEAN
    assert any("invalid_ohlc_bars=1000" in note for note in result["notes"])

    # Gross corruption short-circuits to REJECTED with its own reason.
    systemic = {**clean_shape, "invalid_ohlc_bars": 60_000, "invalid_ohlc_rate": 60_000 / 5_155_796}
    rejected = classify_historical_quality(systemic)
    assert rejected["classification"] == REJECTED
    assert "OHLC invariants" in rejected["reason"]


def test_summarize_reports_absolute_invalid_bar_count() -> None:
    stats: dict[tuple[str, str], DayStats] = {}
    for instrument in ("NSE_EQ|A", "NSE_EQ|B"):
        accumulate_day_stats(full_day(instrument, "20240102"), stats)
    stats[("NSE_EQ|A", "20240102")].invalid_ohlc = 3
    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["invalid_ohlc_bars"] == 3


def test_daily_bars_are_exempt_from_the_session_hours_check() -> None:
    # Regression: daily candles are stamped 00:00 -- the timestamp is a date, not
    # a time -- so judging them against 09:15-15:30 marked 76% of the NIFTY 50
    # daily lake as out-of-session for data that was entirely correct.
    from data.research.historical_data_quality_gate import unit_has_session_hours

    assert unit_has_session_hours("minutes")
    assert unit_has_session_hours("hours")
    assert not unit_has_session_hours("days")
    assert not unit_has_session_hours("weeks")

    stats: dict[tuple[str, str], DayStats] = {}
    for date in ("20240102", "20240103"):
        for instrument in ("NSE_EQ|A", "NSE_EQ|B"):
            accumulate_day_stats(
                [{**bar(instrument, date, 0), "ts": f"{date[:4]}-{date[4:6]}-{date[6:]}T00:00:00+05:30"}],
                stats,
            )
    # Every bar sits outside intraday hours, yet a daily lake must still be clean.
    assert summarize_lake(stats, expected_bars=1, unit="minutes")["out_of_session_rate"] > 0.0
    assert summarize_lake(stats, expected_bars=1, unit="days")["out_of_session_rate"] == 0.0


def test_coverage_ignores_dates_before_an_instrument_listed() -> None:
    # Regression: a stock listed in 2023 has no 2016 bars because it did not
    # exist. Counting that as missing data dropped the NIFTY 50 daily lake to
    # 0.957 coverage purely because JIOFIN, ETERNAL and MAXHEALTH are recent.
    stats: dict[tuple[str, str], DayStats] = {}
    dates = ("20240102", "20240103", "20240104")
    for date in dates:
        accumulate_day_stats(full_day("NSE_EQ|OLD", date), stats)
    accumulate_day_stats(full_day("NSE_EQ|NEW", dates[-1]), stats)  # listed on the last date

    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["day_coverage"] == 1.0
    assert metrics["pre_listing_absent_days"] == 2
    rows = {row["instrument_key"]: row for row in metrics["per_instrument"]}
    assert rows["NSE_EQ|NEW"]["missing_full_session_days"] == 0
    assert rows["NSE_EQ|NEW"]["first_observed"] == dates[-1]


def test_interior_gaps_still_count_against_coverage() -> None:
    # A date missing INSIDE an instrument's observed lifetime is real data loss
    # and must not be excused by the listing-date logic.
    stats: dict[tuple[str, str], DayStats] = {}
    for date in ("20240102", "20240103", "20240104"):
        accumulate_day_stats(full_day("NSE_EQ|A", date), stats)
    accumulate_day_stats(full_day("NSE_EQ|B", "20240102"), stats)
    accumulate_day_stats(full_day("NSE_EQ|B", "20240104"), stats)  # 03 missing mid-life

    metrics = summarize_lake(stats, expected_bars=NORMAL_SESSION_MINUTES)
    assert metrics["day_coverage"] < 1.0
    rows = {row["instrument_key"]: row for row in metrics["per_instrument"]}
    assert rows["NSE_EQ|B"]["missing_full_session_days"] == 1
    assert metrics["worst_missing_instruments"][0]["instrument_key"] == "NSE_EQ|B"


def test_auditing_one_unit_does_not_overwrite_the_governing_signal(tmp_path) -> None:
    """The hazard this scoping exists to remove. Every unit used to write the same
    signal path, so auditing the MINUTE lake silently redefined data quality for
    the daily-bar studies the ranker actually gates on -- and a lake mid-backfill
    reads PARTIAL, which sets alpha_allowed=false for every candidate in the repo."""
    from data.research.historical_data_quality_gate import write_historical_quality_report

    signal = tmp_path / "research_historical_data_quality.json"
    signal.write_text(json.dumps({"classification": "RESEARCH_CLEAN", "alpha_allowed": True}))

    written = write_historical_quality_report(
        {"classification": "PARTIAL", "alpha_allowed": False},
        analytics_root=tmp_path / "analytics", signal_path=signal,
        unit="minutes", interval=1)

    assert "signal" not in written
    assert json.loads(signal.read_text())["alpha_allowed"] is True
    unit_signal = json.loads(Path(written["unit_signal"]).read_text())
    assert unit_signal["classification"] == "PARTIAL"


def test_promoting_the_signal_is_available_but_deliberate(tmp_path) -> None:
    """Not a lockout: a desk that means to promote a unit's verdict still can."""
    from data.research.historical_data_quality_gate import write_historical_quality_report

    signal = tmp_path / "research_historical_data_quality.json"
    written = write_historical_quality_report(
        {"classification": "RESEARCH_CLEAN", "alpha_allowed": True},
        analytics_root=tmp_path / "analytics", signal_path=signal,
        unit="days", interval=1, promote_signal=True)

    assert written["signal"] == str(signal)
    assert json.loads(signal.read_text())["alpha_allowed"] is True


def test_each_unit_gets_its_own_artifacts(tmp_path) -> None:
    """Minute and daily verdicts must be able to coexist and disagree."""
    from data.research.historical_data_quality_gate import write_historical_quality_report

    signal = tmp_path / "sig.json"
    minutes = write_historical_quality_report(
        {"classification": "PARTIAL"}, analytics_root=tmp_path / "a",
        signal_path=signal, unit="minutes", interval=1)
    days = write_historical_quality_report(
        {"classification": "RESEARCH_CLEAN"}, analytics_root=tmp_path / "a",
        signal_path=signal, unit="days", interval=1)

    assert minutes["latest"] != days["latest"]
    assert json.loads(Path(minutes["latest"]).read_text())["classification"] == "PARTIAL"
    assert json.loads(Path(days["latest"]).read_text())["classification"] == "RESEARCH_CLEAN"


def test_session_window_is_per_exchange_and_per_era(tmp_path: Path) -> None:
    """NFO ran to 15:39 from 2026-08-03 while NSE cash stayed at 15:29. A 15:35
    options bar is in-session after the change, out before it, and a 15:35 cash
    bar is out on both dates."""
    from data.research import historical_data_quality_gate as gate

    timings = tmp_path / "session_timings.json"
    timings.write_text(json.dumps({"sessions": {
        "NSE": [["20150601", 555, 929]],
        "NFO": [["20150601", 555, 929], ["20260803", 555, 939]],
    }}))
    gate.set_session_timings(gate.load_session_timings(timings))
    try:
        late = 15 * 60 + 35 - (9 * 60 + 15)
        stats: dict = {}
        accumulate_day_stats([
            bar("NSE_FO|1", "20260731", late), bar("NSE_FO|1", "20260803", late),
            bar("NSE_EQ|A", "20260803", late), bar("MCX_FO|1", "20260803", late),
        ], stats)
        assert stats[("NSE_FO|1", "20260731")].out_of_session == 1
        assert stats[("NSE_FO|1", "20260803")].out_of_session == 0
        assert stats[("NSE_EQ|A", "20260803")].out_of_session == 1
        assert stats[("MCX_FO|1", "20260803")].out_of_session == 1  # unmapped -> constant window
        assert gate.session_window("NSE_FO|1", "20100101") == (555, 929)  # before first change point
    finally:
        gate.set_session_timings({})


def test_missing_timings_file_falls_back_to_the_constant_window(tmp_path: Path) -> None:
    from data.research import historical_data_quality_gate as gate

    gate.set_session_timings(gate.load_session_timings(tmp_path / "absent.json"))
    assert gate.session_window("NSE_FO|1", "20260803") == (9 * 60 + 15, 15 * 60 + 29)


def test_a_cell_scoped_audit_sees_a_missing_day_only_through_the_full_lake_calendar(tmp_path: Path) -> None:
    """MFT-185: one cell's data quality is judged on its own names and dates, but
    one name alone cannot define the calendar: Y lacks 20240103 entirely, and a
    scoped audit that derives dates from Y's own bars would never expect that day."""
    root = tmp_path / "market_data"
    days = {"NSE_EQ|X": ("20240102", "20240103", "20240104"), "NSE_EQ|Y": ("20240102", "20240104")}
    for instrument, dates in days.items():
        target = root / "intraday_minutes_1" / instrument.replace("|", "_")
        target.mkdir(parents=True)
        rows = [row for date in dates for row in full_day(instrument, date)]
        (target / "2024-01.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    full = audit_historical_lake(lake_root=root)["metrics"]
    calendar = {k: full[k] for k in ("calendar_dates", "short_session_dates")}
    assert calendar["calendar_dates"] == ["20240102", "20240103", "20240104"]

    blind = audit_historical_lake(lake_root=root, instruments={"NSE_EQ|Y"})
    assert blind["metrics"]["day_coverage"] == 1.0  # why a calendar must be borrowed
    scoped = audit_historical_lake(lake_root=root, instruments={"NSE_EQ|Y"}, calendar=calendar)
    assert scoped["metrics"]["instruments"] == 1
    assert abs(scoped["metrics"]["day_coverage"] - 2 / 3) < 1e-9
    assert scoped["classification"] != RESEARCH_CLEAN

    clean = audit_historical_lake(lake_root=root, instruments={"NSE_EQ|X"}, calendar=calendar)
    assert clean["classification"] == RESEARCH_CLEAN and clean["scope"] == "cell"
    windowed = audit_historical_lake(lake_root=root, instruments={"NSE_EQ|Y"}, calendar=calendar,
                                     start_date="20240104", end_date="20240104")
    assert windowed["metrics"]["day_coverage"] == 1.0 and windowed["metrics"]["total_bars"] == NORMAL_SESSION_MINUTES
