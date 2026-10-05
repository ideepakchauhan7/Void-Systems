"""Audits the historical intraday candle lake before it is used for backtests.

`data_quality_gate.py` audits LIVE tick recordings -- disconnects, stale ticks,
session span. It knows nothing about the historical candle lake, so a backtest
could until now run against silently broken history and still report a clean
gate. This module closes that hole with the checks that actually matter for
back-adjusted candle data, and emits the same
RESEARCH_CLEAN/PARTIAL/OPS_ONLY/REJECTED contract the ranker consumes.

Two design choices worth knowing:

* No hardcoded holiday calendar. Indian market holidays move yearly and a stale
  calendar would itself become a source of false gaps. Instead the trading-day
  set is derived from the data: a date present for most instruments but absent
  for one is that instrument's gap; a date absent for every instrument is a
  market holiday and is not counted against anyone.

* Short sessions are detected, not punished. Diwali Muhurat is a legitimate
  ~1-hour session (~60 one-minute bars against a normal 375). Judged against a
  fixed expectation every Muhurat day would look corrupt, so a date whose bar
  count is low across the WHOLE universe is classified as a short market session
  and excluded from completeness scoring -- while still being reported, because
  anything computing ADV or bar counts must exclude those days too.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator
from zoneinfo import ZoneInfo

from data.research.backfill import write_atomic_json


IST = ZoneInfo("Asia/Kolkata")

RESEARCH_CLEAN = "RESEARCH_CLEAN"
PARTIAL = "PARTIAL"
OPS_ONLY = "OPS_ONLY"
REJECTED = "REJECTED"

DEFAULT_LAKE_ROOT = Path("research/data/lake/normalized/market_data")
DEFAULT_ANALYTICS_ROOT = Path("research/data/analytics/research")
DEFAULT_SIGNAL_PATH = Path("intelligence/agents/signals/research_historical_data_quality.json")

# NSE normal equity session: 09:15:00 through 15:29:00 inclusive = 375 one-minute bars.
SESSION_START_MINUTE = 9 * 60 + 15
SESSION_END_MINUTE = 15 * 60 + 29
NORMAL_SESSION_MINUTES = SESSION_END_MINUTE - SESSION_START_MINUTE + 1

# The session window is per-segment and per-era, not a constant: NSE extended the
# equity-derivatives session to 15:40 on 2026-08-03 while cash stayed at 15:30.
# `session_timings.json` holds per-exchange change points built from Upstox
# /v2/market/timings by `upstox_market_info.py --build-timings`; without it, or
# before its first change point, the constant window above applies. MCX is left
# unmapped on purpose -- Upstox reports 23:30 for January 2018, when MCX actually
# ran to 23:55 in winter, so its history is today's rule back-applied.
DEFAULT_SESSION_TIMINGS = Path("research/data/universe/session_timings.json")
SEGMENT_EXCHANGE = {"NSE_EQ": "NSE", "NSE_INDEX": "NSE", "NSE_FO": "NFO", "BSE_EQ": "BSE",
                    "BSE_INDEX": "BSE", "BSE_FO": "BFO", "NCD_FO": "CDS", "BCD_FO": "BCD"}
_SESSION_CHANGES: dict[str, tuple[list[str], list[tuple[int, int]]]] = {}


def load_session_timings(path: Path = DEFAULT_SESSION_TIMINGS) -> dict[str, list[list[Any]]]:
    return json.loads(path.read_text())["sessions"] if path.is_file() else {}


def set_session_timings(sessions: dict[str, list[list[Any]]]) -> None:
    """`sessions` maps exchange -> [[YYYYMMDD, first_minute, last_minute], ...] sorted
    by date; each entry holds from its date until the next one."""
    global _SESSION_CHANGES
    _SESSION_CHANGES = {ex: ([p[0] for p in pts], [(p[1], p[2]) for p in pts]) for ex, pts in sessions.items()}


def session_window(instrument_key: str, date_key: str) -> tuple[int, int]:
    """(first, last) bar minute-of-day, inclusive, for this instrument on this date."""
    changes = _SESSION_CHANGES.get(SEGMENT_EXCHANGE.get(instrument_key.split("|", 1)[0], ""))
    if changes:
        i = bisect_right(changes[0], date_key) - 1
        if i >= 0:
            return changes[1][i]
    return SESSION_START_MINUTE, SESSION_END_MINUTE


# NSE Closing Auction Session (SEBI HO/47/11/11(3)2025-MRD-POD2/I/2765/2026, from
# 2026-08-03, MFT-227): cash stocks with derivatives stop continuous trading at 15:15
# and close by auction; the lake then holds forward-filled zero-volume bars for
# 15:15-15:27 and the auction print in the 15:28/15:29 bar. Those bars are not
# tradable prices. Which stocks are in CAS is read from the data (all 13 window bars
# at zero volume), not from an F&O list that would go stale. Reported only: the
# bars are real exchange output, so they do not fail the gate.
CLOSING_AUCTION_START = "20260803"
CLOSING_AUCTION_FIRST_MINUTE = 15 * 60 + 15
CLOSING_AUCTION_LAST_MINUTE = 15 * 60 + 27
CLOSING_AUCTION_BARS = CLOSING_AUCTION_LAST_MINUTE - CLOSING_AUCTION_FIRST_MINUTE + 1


# A date whose median bar count across the universe falls below this fraction of
# the expected count is treated as a short MARKET session (e.g. Muhurat), not as
# per-instrument data loss.
SHORT_SESSION_MEDIAN_RATIO = 0.5

# Clean thresholds.
CLEAN_MIN_DAY_COMPLETENESS = 0.98
CLEAN_MIN_DAY_COVERAGE = 0.99
# Not zero. Upstox's own history carries occasional single-bar defects (e.g. two
# opening bars on 2024-06-25 where low > open, out of 5.16M bars). Demanding
# literally zero would leave the gate permanently red over upstream glitches
# nobody here can fix, and a gate that never passes gets ignored. This tolerance
# still catches systemic corruption, which runs orders of magnitude higher, and
# the absolute bar count is always reported alongside the rate.
CLEAN_MAX_INVALID_OHLC_RATE = 1e-5
CLEAN_MAX_DUPLICATE_RATE = 0.0
CLEAN_MAX_OUT_OF_SESSION_RATE = 0.001
CLEAN_MAX_ZERO_VOLUME_RATE = 0.20
CLEAN_MAX_JUMP_RATE = 0.001
# Overnight close->open move beyond this is flagged as a possible unadjusted
# corporate action. Back-adjusted data should never show one.
SUSPECT_JUMP_RATIO = 0.25


def is_index_instrument(instrument_key: str) -> bool:
    """Indices report no traded volume -- there are no shares changing hands, only
    a computed level. Scoring them for zero volume would mark every index bar in
    the lake as suspect."""
    return "_INDEX|" in instrument_key


@dataclass
class DayStats:
    instrument_key: str
    date_key: str
    bars: int = 0
    invalid_ohlc: int = 0
    duplicate_timestamps: int = 0
    out_of_session: int = 0
    zero_volume: int = 0
    closing_auction_flat: int = 0
    bad_timestamps: int = 0
    first_close: float | None = None
    last_close: float | None = None
    # MFT-013: duplicate detection needs "have we seen this exact bar time
    # before, for this instrument-day" -- this used to be a set[str] of full
    # ISO timestamp strings, and it froze a 15GB machine auditing the real
    # 879-instrument minute lake: ~879 x ~1,150 days x up to 375 bars/day
    # DayStats objects, each retaining up to 375 separate Python string
    # objects (~30KB/day), summed to tens of GB never released until the
    # whole multi-year audit finished. `stats` is already keyed by
    # (instrument, date_key), so every timestamp within one DayStats shares
    # the same calendar date -- the only remaining distinguishing part of a
    # minute-or-coarser candle's timestamp is its minute-of-day, an integer
    # in [0, 1439]. A single fixed-width bitmask (one Python int, ~200 bytes
    # regardless of how many bars are seen) replaces the per-day string set
    # and is exact: two bars landing on the same minute-of-day for the same
    # instrument-date genuinely are duplicates of what a "1-minute candle"
    # at that time represents.
    seen_minute_mask: int = 0
    # A timestamp that fails to parse (see _minute_of_day) has no valid
    # minute to hash into the bitmask above. Malformed timestamps are rare
    # by construction -- CLEAN_MAX_* gates on their rate being tiny -- but
    # measured while re-running the real `days` lake (2,460 instruments x
    # ~11 years -> ~6.6M DayStats objects, far more than the minute lake's
    # ~1M, since daily history simply spans more calendar time), giving
    # EVERY object its own eagerly-allocated empty set() cost ~1.4GB on its
    # own -- an empty CPython set is not free (~216 bytes) and the field is
    # unused in the overwhelming majority of objects. Lazily allocated
    # instead: None until the rare parse-failure path actually needs it,
    # which is the whole point of "rare by construction."
    unparseable_timestamps_seen: set[str] | None = None


def expected_bars_for(unit: str, interval: int) -> int:
    """Bars in a normal NSE session for this candle size. Non-minute units fall
    back to 1 so completeness scoring degrades to presence/absence rather than
    producing a nonsense ratio."""
    if unit == "minutes" and interval > 0:
        return max(1, NORMAL_SESSION_MINUTES // interval)
    if unit == "hours" and interval > 0:
        return max(1, (NORMAL_SESSION_MINUTES // 60) // interval)
    return 1


def iter_lake_records(path: Path) -> Iterator[dict[str, Any]]:
    """Reads one lake part file. The lake writes parquet when pandas/pyarrow are
    installed and JSONL otherwise, so both must be readable."""
    if path.suffix == ".jsonl":
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict):
                    yield row
    elif path.suffix == ".parquet":
        try:
            import pandas as pd

            for row in pd.read_parquet(path).to_dict(orient="records"):
                yield row
        except Exception:
            return


def iter_dataset_files(root: Path, dataset: str) -> list[Path]:
    base = root / dataset
    if not base.exists():
        return []
    return sorted(p for p in base.rglob("*") if p.suffix in {".jsonl", ".parquet"})


def discover_datasets(root: Path) -> list[str]:
    """Dataset names under the lake root, e.g. intraday_minutes_1/NSE_EQ_INE002A01018."""
    if not root.exists():
        return []
    datasets = []
    for candle_dir in sorted(root.iterdir()):
        if not candle_dir.is_dir():
            continue
        for instrument_dir in sorted(candle_dir.iterdir()):
            if instrument_dir.is_dir():
                datasets.append(f"{candle_dir.name}/{instrument_dir.name}")
    return datasets


def _minute_of_day(timestamp: str) -> int | None:
    """Minute-of-day from an ISO timestamp, or None if unparseable. Timestamps are
    expected to carry the IST offset; a naive or foreign-offset timestamp is a
    defect worth counting rather than silently normalising."""
    try:
        parsed = datetime.fromisoformat(str(timestamp))
    except Exception:
        return None
    if parsed.utcoffset() is None:
        return None
    if parsed.utcoffset().total_seconds() != 19800:  # +05:30
        return None
    return parsed.hour * 60 + parsed.minute


def _date_key_of(timestamp: str) -> str | None:
    try:
        return datetime.fromisoformat(str(timestamp)).strftime("%Y%m%d")
    except Exception:
        return None


def _finite(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def unit_has_session_hours(unit: str) -> bool:
    """Whether a bar of this size sits at a meaningful clock time.

    Daily and coarser candles are stamped at 00:00 -- the timestamp is a date,
    not a time -- so judging them against 09:15-15:30 marks every bar as
    out-of-session. On the 11-year NIFTY 50 daily lake that produced a 76%
    out-of-session rate for data that is entirely correct.
    """
    return unit in {"minutes", "hours"}


def accumulate_day_stats(records: Iterable[dict[str, Any]], stats: dict[tuple[str, str], DayStats]) -> None:
    """Folds candle records into per-(instrument, date) statistics. Records are
    accumulated rather than held so a multi-year lake can be audited in one pass."""
    # Rows arrive grouped by (instrument, date), so the window is looked up once
    # per group rather than per bar, and nothing is added to DayStats.
    window_key: tuple[str, str] | None = None
    first_minute, last_minute = SESSION_START_MINUTE, SESSION_END_MINUTE
    for row in records:
        instrument = str(row.get("instrument_key", ""))
        timestamp = str(row.get("ts", ""))
        date_key = _date_key_of(timestamp)
        if not instrument or not date_key:
            continue
        key = (instrument, date_key)
        day = stats.get(key)
        if day is None:
            day = DayStats(instrument_key=instrument, date_key=date_key)
            stats[key] = day

        day.bars += 1
        minute = _minute_of_day(timestamp)
        repeat = True
        if minute is None:
            day.bad_timestamps += 1
            if day.unparseable_timestamps_seen is None:
                day.unparseable_timestamps_seen = set()
            if timestamp in day.unparseable_timestamps_seen:
                day.duplicate_timestamps += 1
            else:
                day.unparseable_timestamps_seen.add(timestamp)
        else:
            bit = 1 << minute
            if day.seen_minute_mask & bit:
                day.duplicate_timestamps += 1
            else:
                day.seen_minute_mask |= bit
                repeat = False
            if key != window_key:
                window_key = key
                first_minute, last_minute = session_window(instrument, date_key)
            if minute < first_minute or minute > last_minute:
                day.out_of_session += 1

        open_, high, low, close = (_finite(row.get(k)) for k in ("open", "high", "low", "close"))
        if None in (open_, high, low, close) or min(open_, high, low, close) <= 0.0:
            day.invalid_ohlc += 1
        elif high < max(open_, close) or low > min(open_, close) or high < low:
            day.invalid_ohlc += 1

        volume = _finite(row.get("volume"))
        if volume is not None and volume <= 0.0:
            day.zero_volume += 1
            if (not repeat and CLOSING_AUCTION_FIRST_MINUTE <= minute <= CLOSING_AUCTION_LAST_MINUTE
                    and date_key >= CLOSING_AUCTION_START and instrument.startswith("NSE_EQ|")):
                day.closing_auction_flat += 1

        if close is not None:
            if day.first_close is None:
                day.first_close = close
            day.last_close = close


def identify_short_session_dates(stats: dict[tuple[str, str], DayStats], expected_bars: int) -> set[str]:
    """Dates where the MEDIAN bar count across instruments is far below a normal
    session. Market-wide shortfall means a special session, not data loss."""
    by_date: dict[str, list[int]] = defaultdict(list)
    for (_, date_key), day in stats.items():
        by_date[date_key].append(day.bars)
    short: set[str] = set()
    threshold = expected_bars * SHORT_SESSION_MEDIAN_RATIO
    for date_key, counts in by_date.items():
        counts.sort()
        median = counts[len(counts) // 2]
        if median < threshold:
            short.add(date_key)
    return short


def summarize_lake(
    stats: dict[tuple[str, str], DayStats], *, expected_bars: int, unit: str = "minutes",
    calendar: dict[str, list[str]] | None = None,
    expected_sessions_by_instrument: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """`calendar` (MFT-185, scoped audits): the full lake's `calendar_dates` and
    `short_session_dates`. A few instruments cannot define the market calendar --
    one name's half-missing day would read as a short session, and a day it lacks
    entirely would not be expected at all -- so a scoped audit borrows both."""
    if not stats:
        return {
            "instruments": 0,
            "instrument_days": 0,
            "total_bars": 0,
            "trading_dates": 0,
            "short_session_dates": [],
            "day_completeness": 0.0,
            "day_coverage": 0.0,
            "pre_listing_absent_days": 0,
            "invalid_ohlc_bars": 0,
            "invalid_ohlc_rate": 0.0,
            "duplicate_rate": 0.0,
            "out_of_session_rate": 0.0,
            "zero_volume_rate": 0.0,
            "index_instruments": 0,
            "bad_timestamp_rate": 0.0,
            "suspect_jump_rate": 0.0,
            "expected_bars_per_day": expected_bars,
            "per_instrument": [],
            "worst_missing_instruments": [],
        }

    if calendar is None:
        short_dates = identify_short_session_dates(stats, expected_bars)
        all_dates = {date_key for (_, date_key) in stats}
    else:
        short_dates = set(calendar["short_session_dates"])
        all_dates = set(calendar["calendar_dates"])
    instruments = sorted(
        {instrument for (instrument, _) in stats}
        | (set(expected_sessions_by_instrument) if expected_sessions_by_instrument is not None else set())
    )
    # Full-session dates are the universe's trading calendar for coverage scoring.
    full_dates = all_dates - short_dates

    total_bars = sum(day.bars for day in stats.values())
    invalid = sum(day.invalid_ohlc for day in stats.values())
    duplicates = sum(day.duplicate_timestamps for day in stats.values())
    bad_timestamps = sum(day.bad_timestamps for day in stats.values())

    # Out-of-session is only meaningful on NORMAL sessions. Special sessions keep
    # their own hours -- Diwali Muhurat trades in the evening, around 18:00-19:00
    # IST -- so scoring them against 09:15-15:30 would flag an entire legitimate
    # session as out of hours.
    if unit_has_session_hours(unit):
        out_of_session = sum(day.out_of_session for (_, date_key), day in stats.items() if date_key not in short_dates)
        normal_session_bars = sum(day.bars for (_, date_key), day in stats.items() if date_key not in short_dates)
    else:
        out_of_session, normal_session_bars = 0, 0

    # Zero volume is only meaningful for traded instruments, never for indices.
    zero_volume = sum(day.zero_volume for (inst, _), day in stats.items() if not is_index_instrument(inst))
    traded_bars = sum(day.bars for (inst, _), day in stats.items() if not is_index_instrument(inst))

    # Completeness: use documented instrument lifecycle intervals when supplied;
    # otherwise preserve the established observed-universe calendar behavior.
    completeness_num = 0
    completeness_den = 0
    if expected_sessions_by_instrument is None:
        for (_, date_key), day in stats.items():
            if date_key in short_dates:
                continue
            completeness_num += min(day.bars, expected_bars)
            completeness_den += expected_bars
    else:
        for instrument, sessions in expected_sessions_by_instrument.items():
            for date_key in sessions:
                day = stats.get((instrument, date_key))
                completeness_num += min(day.bars, expected_bars) if day is not None else 0
                completeness_den += expected_bars

    # Coverage: does each instrument have every full-session trading date?
    per_instrument: list[dict[str, Any]] = []
    coverage_present = 0
    coverage_expected = 0
    suspect_jumps = 0
    jump_observations = 0
    pre_listing_total = 0
    for instrument in instruments:
        days = {date_key: day for (inst, date_key), day in stats.items() if inst == instrument}
        present_full = {d for d in days if d in full_dates}

        # Coverage is scored only over an instrument's OBSERVED lifetime. A stock
        # listed in 2023 has no 2016 bars because it did not exist, which is not a
        # data defect -- counting it as one makes the gate cry wolf the moment any
        # recently listed name enters the universe (JIOFIN, ETERNAL and MAXHEALTH
        # alone dropped the NIFTY 50 daily lake to 0.957 coverage). Absence before
        # the first observation is reported separately instead.
        # Only LEADING absence is excused. Absence after an instrument's first
        # observation still counts: a live name whose data stops partway through,
        # or ends early, is a fetch failure far more often than a delisting, and
        # exempting the tail as well would hide exactly that.
        if expected_sessions_by_instrument is not None:
            expected = set(expected_sessions_by_instrument.get(instrument, set()))
        elif present_full:
            first_seen = min(present_full)
            expected = {d for d in full_dates if d >= first_seen}
            pre_listing_total += len(full_dates) - len(expected)
        else:
            expected = set()
        missing = sorted(expected - present_full)
        coverage_present += len(present_full & expected)
        coverage_expected += len(expected)

        # Overnight continuity: a large close->open move on back-adjusted data
        # suggests an unapplied corporate action.
        ordered = [days[d] for d in sorted(days)]
        instrument_jumps = 0
        for previous, current in zip(ordered, ordered[1:]):
            if previous.last_close and current.first_close and previous.last_close > 0:
                jump_observations += 1
                ratio = abs(current.first_close - previous.last_close) / previous.last_close
                if ratio > SUSPECT_JUMP_RATIO:
                    instrument_jumps += 1
        suspect_jumps += instrument_jumps

        instrument_bars = sum(day.bars for day in days.values())
        per_instrument.append({
            "instrument_key": instrument,
            "days": len(days),
            "bars": instrument_bars,
            "missing_full_session_days": len(missing),
            "expected_lifecycle_sessions": len(expected),
            "first_observed": min(present_full) if present_full else None,
            "missing_sample": missing[:10],
            "invalid_ohlc": sum(day.invalid_ohlc for day in days.values()),
            "duplicate_timestamps": sum(day.duplicate_timestamps for day in days.values()),
            "zero_volume_bars": sum(day.zero_volume for day in days.values()),
            "suspect_overnight_jumps": instrument_jumps,
        })

    def rate(numerator: int, denominator: int) -> float:
        return numerator / denominator if denominator else 0.0

    auction_days = [key for key, day in stats.items() if day.closing_auction_flat >= CLOSING_AUCTION_BARS]

    return {
        "instruments": len(instruments),
        "instrument_days": len(stats),
        "total_bars": total_bars,
        "trading_dates": len(all_dates),
        "full_session_dates": len(full_dates),
        "short_session_dates": sorted(short_dates),
        "calendar_dates": sorted(all_dates),
        "observed_last_date": max((d for (_, d) in stats), default=""),
        "day_completeness": rate(completeness_num, completeness_den),
        "day_coverage": rate(coverage_present, coverage_expected),
        "expected_lifecycle_sessions": coverage_expected if expected_sessions_by_instrument is not None else None,
        "missing_verified_active_session_candles": (
            coverage_expected - coverage_present if expected_sessions_by_instrument is not None else None
        ),
        "pre_listing_absent_days": pre_listing_total,
        "invalid_ohlc_bars": invalid,
        "invalid_ohlc_rate": rate(invalid, total_bars),
        "duplicate_rate": rate(duplicates, total_bars),
        "out_of_session_rate": rate(out_of_session, normal_session_bars),
        "zero_volume_rate": rate(zero_volume, traded_bars),
        "index_instruments": sum(1 for i in instruments if is_index_instrument(i)),
        "bad_timestamp_rate": rate(bad_timestamps, total_bars),
        "suspect_jump_rate": rate(suspect_jumps, jump_observations),
        "expected_bars_per_day": expected_bars,
        "closing_auction": {
            "start": CLOSING_AUCTION_START,
            "flat_window": "15:15-15:27",
            "instrument_days": len(auction_days),
            "instruments": len({inst for inst, _ in auction_days}),
            "flat_bars": sum(stats[key].closing_auction_flat for key in auction_days),
        },
        "per_instrument": sorted(per_instrument, key=lambda row: row["instrument_key"])[:50],
        "worst_missing_instruments": sorted(
            per_instrument,
            key=lambda row: (-row["missing_full_session_days"], row["instrument_key"]),
        )[:50],
    }


def classify_historical_quality(metrics: dict[str, Any]) -> dict[str, Any]:
    notes: list[str] = []
    total_bars = int(metrics.get("total_bars", 0) or 0)
    instruments = int(metrics.get("instruments", 0) or 0)
    completeness = float(metrics.get("day_completeness", 0.0) or 0.0)
    coverage = float(metrics.get("day_coverage", 0.0) or 0.0)
    invalid_rate = float(metrics.get("invalid_ohlc_rate", 0.0) or 0.0)
    duplicate_rate = float(metrics.get("duplicate_rate", 0.0) or 0.0)
    out_of_session_rate = float(metrics.get("out_of_session_rate", 0.0) or 0.0)
    zero_volume_rate = float(metrics.get("zero_volume_rate", 0.0) or 0.0)
    bad_timestamp_rate = float(metrics.get("bad_timestamp_rate", 0.0) or 0.0)
    jump_rate = float(metrics.get("suspect_jump_rate", 0.0) or 0.0)

    if total_bars == 0 or instruments == 0:
        return {
            "classification": REJECTED,
            "reason": "No historical candles found in the lake.",
            "notes": ["Run infrastructure/ops/scripts/intraday_data_backfill.sh before backtesting."],
        }

    # Structural corruption is disqualifying regardless of volume of data.
    if invalid_rate > 0.01:
        return {
            "classification": REJECTED,
            "reason": "Too many bars violate OHLC invariants.",
            "notes": [f"invalid_ohlc_rate={invalid_rate:.5f}"],
        }
    if bad_timestamp_rate > 0.01:
        return {
            "classification": REJECTED,
            "reason": "Too many bars carry unparseable or non-IST timestamps.",
            "notes": [f"bad_timestamp_rate={bad_timestamp_rate:.5f}"],
        }

    clean = (
        completeness >= CLEAN_MIN_DAY_COMPLETENESS
        and coverage >= CLEAN_MIN_DAY_COVERAGE
        and invalid_rate <= CLEAN_MAX_INVALID_OHLC_RATE
        and duplicate_rate <= CLEAN_MAX_DUPLICATE_RATE
        and out_of_session_rate <= CLEAN_MAX_OUT_OF_SESSION_RATE
        and zero_volume_rate <= CLEAN_MAX_ZERO_VOLUME_RATE
        and jump_rate <= CLEAN_MAX_JUMP_RATE
    )
    if clean:
        return {
            "classification": RESEARCH_CLEAN,
            "reason": "Historical candle lake passed all backtest-quality thresholds.",
            "notes": [],
        }

    if completeness < CLEAN_MIN_DAY_COMPLETENESS:
        notes.append(f"day_completeness={completeness:.4f} below {CLEAN_MIN_DAY_COMPLETENESS}")
    if coverage < CLEAN_MIN_DAY_COVERAGE:
        notes.append(f"day_coverage={coverage:.4f} below {CLEAN_MIN_DAY_COVERAGE}")
    if invalid_rate > CLEAN_MAX_INVALID_OHLC_RATE:
        notes.append(
            f"invalid_ohlc_bars={int(metrics.get('invalid_ohlc_bars', 0))} "
            f"(rate={invalid_rate:.3e}) above {CLEAN_MAX_INVALID_OHLC_RATE:.1e}"
        )
    if duplicate_rate > CLEAN_MAX_DUPLICATE_RATE:
        notes.append(f"duplicate_rate={duplicate_rate:.3e} above {CLEAN_MAX_DUPLICATE_RATE}")
    if out_of_session_rate > CLEAN_MAX_OUT_OF_SESSION_RATE:
        notes.append(f"out_of_session_rate={out_of_session_rate:.3e} above {CLEAN_MAX_OUT_OF_SESSION_RATE:.1e}")
    if zero_volume_rate > CLEAN_MAX_ZERO_VOLUME_RATE:
        notes.append(
            f"zero_volume_rate={zero_volume_rate:.4f} above {CLEAN_MAX_ZERO_VOLUME_RATE} "
            "across traded instruments (indices excluded); thin or stale names"
        )
    if jump_rate > CLEAN_MAX_JUMP_RATE:
        notes.append(
            f"suspect_jump_rate={jump_rate:.6f} above {CLEAN_MAX_JUMP_RATE}; "
            "possible unadjusted corporate action in back-adjusted series"
        )
    if metrics.get("short_session_dates"):
        notes.append(
            f"short_session_dates={len(metrics['short_session_dates'])} detected (e.g. Muhurat); "
            "exclude these before computing ADV or bar counts"
        )

    if completeness >= 0.80 and coverage >= 0.80:
        return {
            "classification": PARTIAL,
            "reason": "Lake is usable for exploratory research but fails clean backtest thresholds.",
            "notes": notes,
        }

    return {
        "classification": OPS_ONLY,
        "reason": "Lake coverage is too sparse for research; useful only to validate the backfill itself.",
        "notes": notes or ["Insufficient day coverage or completeness."],
    }


def recommended_use(classification: str) -> list[str]:
    if classification == RESEARCH_CLEAN:
        return ["backtest_input", "signal_half_life_estimation", "purged_walk_forward_cv", "capacity_estimation"]
    if classification == PARTIAL:
        return ["exploratory_research", "feature_prototyping"]
    if classification == OPS_ONLY:
        return ["backfill_validation"]
    return ["ignore_for_research"]


def audit_historical_lake(
    *,
    lake_root: Path = DEFAULT_LAKE_ROOT,
    unit: str = "minutes",
    interval: int = 1,
    session_timings: Path = DEFAULT_SESSION_TIMINGS,
    instruments: set[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    calendar: dict[str, list[str]] | None = None,
    lifecycle_manifest: Path | None = None,
) -> dict[str, Any]:
    """MFT-185 scoped audit: `instruments` (keys such as NSE_EQ|INE002A01018) and
    an inclusive YYYYMMDD window restrict the audit to one cell's own data, with
    `calendar` borrowed from the unit's latest full audit (see summarize_lake).

    MFT-013: multiprocessing across instruments was tried and reverted.
    Each dataset's records only ever produce keys scoped to its own
    instrument, so the computation looked embarrassingly parallel -- but
    measured on the real lake, a ProcessPoolExecutor split made things
    WORSE, not better: ~110-115% CPU (barely more than one core actually
    active), higher wall time than sequential, and higher peak memory.
    The bottleneck is not compute, it is IPC -- each worker has to pickle
    hundreds of thousands of DayStats objects back through a pipe, and the
    parent has to unpickle and reconstruct all of them again, which is
    strictly more total work than doing it once sequentially. A design
    that would actually help exists (have each worker return only small
    per-instrument aggregates, mirroring what summarize_lake() needs,
    rather than the full per-day object graph) but is a real
    re-architecture of summarize_lake()/identify_short_session_dates()
    (which need cross-instrument, per-date alignment for short-session
    detection) -- a correctness-sensitive change out of proportion to an
    S-sized backlog item whose actual job is running this gate safely, not
    speeding it up. Recorded here rather than silently dropped so the next
    person who reaches for `multiprocessing` on this function does not
    repeat the same measurement.
    """
    set_session_timings(load_session_timings(session_timings))
    candle_dir = f"intraday_{unit}_{interval}"
    datasets = [d for d in discover_datasets(lake_root) if d.startswith(candle_dir + "/")]
    if instruments is not None:
        wanted = {key.replace("|", "_") for key in instruments}
        datasets = [d for d in datasets if d.split("/", 1)[1] in wanted]
    lo, hi = start_date or "00000000", end_date or "99999999"

    def in_window(records: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        for row in records:
            if lo <= (_date_key_of(str(row.get("ts", ""))) or "") <= hi:
                yield row

    stats: dict[tuple[str, str], DayStats] = {}
    files_read = 0
    for dataset in datasets:
        for path in iter_dataset_files(lake_root, dataset):
            accumulate_day_stats(in_window(iter_lake_records(path)), stats)
            files_read += 1
    lifecycle_expected: dict[str, set[str]] | None = None
    lifecycle_issues: list[dict[str, str]] = []
    lifecycle_status = "NOT_PROVIDED"
    lifecycle_manifest_sha256 = None
    lifecycle_error = None
    lifecycle_exclusion_causes: dict[str, int] = {}
    if lifecycle_manifest is not None:
        from data.research.instrument_lifecycle import (
            LifecycleEvidenceError,
            build_expected_sessions,
            load_lifecycle_manifest,
        )

        try:
            if unit != "days":
                raise LifecycleEvidenceError("instrument lifecycle coverage is supported only for daily bars")
            manifest = load_lifecycle_manifest(lifecycle_manifest)
            lifecycle_manifest_sha256 = hashlib.sha256(lifecycle_manifest.read_bytes()).hexdigest()
            requested_keys = instruments if instruments is not None else set(manifest["universe_instrument_keys"])
            lifecycle_expected, lifecycle_issues = build_expected_sessions(
                manifest, requested_keys, start_date=start_date, end_date=end_date,
            )
            lifecycle_lo = max(start_date or manifest["coverage"]["start_date"], manifest["coverage"]["start_date"])
            lifecycle_hi = min(end_date or manifest["coverage"]["through_date"], manifest["coverage"]["through_date"])
            lifecycle_exclusion_causes = {
                "pre_listing_sessions": 0,
                "between_active_intervals": 0,
                "after_last_active_interval": 0,
                "documented_suspension_sessions": 0,
            }
            lifecycle_rows = {row["instrument_key"]: row for row in manifest["instruments"]}
            for key in requested_keys:
                row = lifecycle_rows.get(key)
                if row is None:
                    continue
                active = row["active_intervals"]
                suspensions = row.get("suspensions", [])
                for day in manifest["sessions_by_segment"][row["segment"]]:
                    if not lifecycle_lo <= day <= lifecycle_hi:
                        continue
                    in_active = any(interval["start_date"] <= day <= interval["end_date"] for interval in active)
                    if in_active:
                        if any(span["start_date"] <= day <= span["end_date"] for span in suspensions):
                            lifecycle_exclusion_causes["documented_suspension_sessions"] += 1
                        continue
                    if day < min(interval["start_date"] for interval in active):
                        lifecycle_exclusion_causes["pre_listing_sessions"] += 1
                    elif day > max(interval["end_date"] for interval in active):
                        lifecycle_exclusion_causes["after_last_active_interval"] += 1
                    else:
                        lifecycle_exclusion_causes["between_active_intervals"] += 1
            session_dates = sorted({
                day for dates in manifest["sessions_by_segment"].values() for day in dates
                if lifecycle_lo <= day <= lifecycle_hi
            })
            calendar = {"calendar_dates": session_dates, "short_session_dates": []}
            lifecycle_status = "VERIFIED" if not lifecycle_issues else "INCOMPLETE"
        except (LifecycleEvidenceError, OSError) as exc:
            lifecycle_status = "REJECTED"
            lifecycle_error = str(exc)

    if calendar is not None:
        calendar = {key: [d for d in dates if lo <= d <= hi] for key, dates in calendar.items()}

    expected_bars = expected_bars_for(unit, interval)
    metrics = summarize_lake(
        stats, expected_bars=expected_bars, unit=unit, calendar=calendar,
        expected_sessions_by_instrument=lifecycle_expected,
    )
    if lifecycle_manifest is not None:
        metrics["lifecycle_status"] = lifecycle_status
        metrics["lifecycle_manifest"] = str(lifecycle_manifest)
        metrics["lifecycle_manifest_sha256"] = lifecycle_manifest_sha256
        metrics["lifecycle_unresolved_count"] = len(lifecycle_issues)
        metrics["lifecycle_unresolved_sample"] = lifecycle_issues[:50]
        metrics["coverage_by_cause"] = {
            "missing_candle_on_verified_active_session": metrics.get("missing_verified_active_session_candles"),
            **lifecycle_exclusion_causes,
            "unknown_or_unmapped_instruments": sum(
                issue["reason"] == "unknown_lifecycle_or_missing_mapping" for issue in lifecycle_issues
            ),
            "source_coverage_gaps": sum(
                issue["reason"] == "source_coverage_does_not_cover_audit_window" for issue in lifecycle_issues
            ),
        }
        if lifecycle_error:
            metrics["lifecycle_validation_error"] = lifecycle_error
    metrics["files_read"] = files_read
    metrics["datasets"] = len(datasets)
    metrics["session_timings"] = str(session_timings) if _SESSION_CHANGES else "constant 09:15-15:29"
    quality = classify_historical_quality(metrics)
    if lifecycle_status == "REJECTED":
        quality = {"classification": REJECTED,
                   "reason": f"Lifecycle evidence was rejected: {lifecycle_error}",
                   "notes": ["Lifecycle evidence is required to change active-session expectations."]}
    elif lifecycle_status == "INCOMPLETE" and quality["classification"] != REJECTED:
        quality = {"classification": PARTIAL,
                   "reason": "Lifecycle coverage is incomplete; unknown instruments or source dates remain fail-closed.",
                   "notes": [f"lifecycle_unresolved_count={len(lifecycle_issues)}", *quality["notes"]]}
    return {
        "generated_at": datetime.now(IST).isoformat(),
        "scope": "historical_intraday_candles" if instruments is None else "cell",
        "candle_unit": unit,
        "candle_interval": interval,
        "classification": quality["classification"],
        "alpha_allowed": quality["classification"] == RESEARCH_CLEAN,
        "reason": quality["reason"],
        "recommended_use": recommended_use(quality["classification"]),
        "metrics": metrics,
        "thresholds": {
            "clean_min_day_completeness": CLEAN_MIN_DAY_COMPLETENESS,
            "clean_min_day_coverage": CLEAN_MIN_DAY_COVERAGE,
            "clean_max_invalid_ohlc_rate": CLEAN_MAX_INVALID_OHLC_RATE,
            "clean_max_duplicate_rate": CLEAN_MAX_DUPLICATE_RATE,
            "clean_max_out_of_session_rate": CLEAN_MAX_OUT_OF_SESSION_RATE,
            "clean_max_zero_volume_rate": CLEAN_MAX_ZERO_VOLUME_RATE,
            "clean_max_suspect_jump_rate": CLEAN_MAX_JUMP_RATE,
            "expected_bars_per_day": expected_bars,
            "lifecycle_required_when_supplied": True,
        },
        "notes": quality["notes"],
    }


def unit_suffix(unit: str, interval: int) -> str:
    return f"{unit}_{interval}"


def write_historical_quality_report(
    payload: dict[str, Any],
    *,
    analytics_root: Path = DEFAULT_ANALYTICS_ROOT,
    signal_path: Path = DEFAULT_SIGNAL_PATH,
    unit: str = "minutes",
    interval: int = 1,
    promote_signal: bool = False,
) -> dict[str, str]:
    """Writes to historical_* paths deliberately: the live-session gate owns
    data_quality_latest.json, and one overwriting the other would make whichever
    ran last silently define 'data quality' for the whole pipeline.

    THE SAME HAZARD RECURS BETWEEN UNITS, and until 2026-09-05 it was live. Every
    unit wrote the same three paths, so auditing the MINUTE lake silently redefined
    data quality for the DAILY-bar studies that the ranker actually gates on -- the
    hazard CLAUDE.md recorded as "two gates on one path".

    Every artifact is now unit-scoped, and the canonical governing signal is
    written ONLY on `promote_signal`. The default is not merely tidier, it is the
    difference between working and broken: a lake mid-backfill reads `PARTIAL`,
    `PARTIAL` sets `alpha_allowed=false`, and that blocks EVERY candidate in the
    repo. Auditing a new unit must not be able to do that by accident.

    Note what is deliberately NOT done: the canonical signal is not the worst
    classification across units. That sounds conservative and is wrong here --
    it would block eleven years of daily-bar evidence because a minute lake being
    backfilled today is incomplete.
    """
    date_key = datetime.now(IST).strftime("%Y%m%d")
    suffix = unit_suffix(unit, interval)
    report_path = analytics_root / f"historical_data_quality_{suffix}_{date_key}.json"
    latest_path = analytics_root / f"historical_data_quality_{suffix}_latest.json"
    unit_signal_path = signal_path.with_name(
        f"{signal_path.stem}_{suffix}{signal_path.suffix}")
    write_atomic_json(report_path, payload)
    write_atomic_json(latest_path, payload)
    write_atomic_json(unit_signal_path, payload)
    written = {"report": str(report_path), "latest": str(latest_path),
               "unit_signal": str(unit_signal_path)}
    if promote_signal:
        write_atomic_json(signal_path, payload)
        written["signal"] = str(signal_path)
    return written


def quality_allows_backtest(report: dict[str, Any] | None) -> bool:
    return bool(report and report.get("classification") == RESEARCH_CLEAN and report.get("alpha_allowed") is True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit the historical intraday candle lake before backtesting.")
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--unit", default="minutes")
    parser.add_argument("--interval", type=int, default=1)
    parser.add_argument("--session-timings", type=Path, default=DEFAULT_SESSION_TIMINGS)
    parser.add_argument("--lifecycle-manifest", type=Path,
                        help="verified daily instrument lifecycle and session calendar manifest")
    parser.add_argument("--analytics-root", type=Path, default=DEFAULT_ANALYTICS_ROOT)
    parser.add_argument("--signal-path", type=Path, default=DEFAULT_SIGNAL_PATH)
    parser.add_argument("--no-write", action="store_true", help="Print the report without writing artifacts.")
    parser.add_argument("--promote-signal", action="store_true",
                        help="Also write the canonical signal the ranker gates on. Off by default: "
                             "a PARTIAL from any one unit sets alpha_allowed=false and blocks every "
                             "candidate in the repo, so promoting must be deliberate.")
    parser.add_argument("--cell-out", type=Path,
                        help="MFT-185 scoped audit of one cell: write ONLY this file (never the shared "
                             "signal). Needs --instruments-file.")
    parser.add_argument("--instruments-file", type=Path,
                        help="JSON list of instrument keys, or a JSON object with an `instrument_keys` list")
    parser.add_argument("--start-date", help="YYYYMMDD, inclusive")
    parser.add_argument("--end-date", help="YYYYMMDD, inclusive")
    args = parser.parse_args(argv)

    if args.cell_out:
        return _scoped_main(args)
    payload = audit_historical_lake(lake_root=args.lake_root, unit=args.unit, interval=args.interval,
                                    session_timings=args.session_timings,
                                    lifecycle_manifest=args.lifecycle_manifest)
    payload["unit"] = args.unit
    payload["interval"] = args.interval
    if not args.no_write:
        paths = write_historical_quality_report(
            payload, analytics_root=args.analytics_root, signal_path=args.signal_path,
            unit=args.unit, interval=args.interval, promote_signal=args.promote_signal)
        payload["artifacts"] = paths

    metrics = payload["metrics"]
    print(json.dumps({
        "classification": payload["classification"],
        "alpha_allowed": payload["alpha_allowed"],
        "instruments": metrics["instruments"],
        "total_bars": metrics["total_bars"],
        "day_completeness": round(metrics["day_completeness"], 4),
        "day_coverage": round(metrics["day_coverage"], 4),
        "short_session_dates": len(metrics["short_session_dates"]),
        "notes": payload["notes"],
    }, indent=2, sort_keys=True))
    return 0 if payload["classification"] in {RESEARCH_CLEAN, PARTIAL} else 1


def _scoped_main(args: argparse.Namespace) -> int:
    if args.promote_signal or not args.instruments_file:
        raise SystemExit("--cell-out needs --instruments-file and never promotes the shared signal")
    listed = json.loads(args.instruments_file.read_text())
    keys = set(listed["instrument_keys"] if isinstance(listed, dict) else listed)
    suffix = unit_suffix(args.unit, args.interval)
    full_path = args.analytics_root / f"historical_data_quality_{suffix}_latest.json"
    full = json.loads(full_path.read_text()) if full_path.is_file() else {}
    full_metrics = full.get("metrics", {})
    if "calendar_dates" not in full_metrics:
        # Fail closed: without the market calendar a scoped audit cannot see a missing day.
        raise SystemExit(f"{full_path} has no calendar_dates; run the full audit for this unit first")
    calendar = {k: full_metrics[k] for k in ("calendar_dates", "short_session_dates")}
    payload = audit_historical_lake(lake_root=args.lake_root, unit=args.unit, interval=args.interval,
                                    session_timings=args.session_timings, instruments=keys,
                                    start_date=args.start_date, end_date=args.end_date, calendar=calendar,
                                    lifecycle_manifest=args.lifecycle_manifest)
    if payload["metrics"].get("observed_last_date", "") > max(calendar["calendar_dates"], default=""):
        payload.update(classification=REJECTED, alpha_allowed=False,
                       reason=f"cell data runs past the full audit's calendar ({full_path}); rerun the full audit")
    payload.update(unit=args.unit, interval=args.interval, instruments_requested=len(keys),
                   instruments_file=str(args.instruments_file), start_date=args.start_date,
                   end_date=args.end_date, calendar_source=str(full_path),
                   calendar_generated_at=full.get("generated_at"))
    if not args.no_write:
        write_atomic_json(args.cell_out, payload)
    print(json.dumps({k: payload[k] for k in ("classification", "alpha_allowed", "reason")}, indent=2))
    return 0 if payload["classification"] == RESEARCH_CLEAN else 1


if __name__ == "__main__":
    raise SystemExit(main())
