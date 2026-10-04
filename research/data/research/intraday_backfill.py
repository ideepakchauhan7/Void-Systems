"""Resumable intraday (sub-day) candle backfill for the mid-frequency research lake.

Every gate downstream of research -- data_quality_gate.py, tick_feature_builder.py,
alpha_candidate_ranker.py, the mid-frequency research gates in CLAUDE.md -- assumes
history that matches the strategy horizon (minutes-to-hours). The rest of the
research pipeline is wired for DAILY bars (historical_interval: "day" in
config.yaml, intelligence/agents/layer3_data/historical_data_agent.py, HistoricalOHLCCollector
in collectors.py). This module fills that gap: it pulls 1-minute (by default)
candles from the Upstox V3 historical-candle API, which serves minute data back
to January 2022, and lands them in research/data/lake/normalized/market_data/intraday_*/.

V3 restricts a single request to at most one calendar month of minute-level
history, so a multi-year pull is chunked month by month. Progress is tracked in
the same BackfillState/sqlite catalog the daily backfill.py uses, so a killed or
rate-limited run resumes from the last completed (instrument, month) pair instead
of restarting.

Usage:
    python3 -m data.research.intraday_backfill --start 2022-01-01
    python3 -m data.research.intraday_backfill --symbols RELIANCE,TCS --segment NSE_EQ
    python3 -m data.research.intraday_backfill --instrument-keys "NSE_EQ|INE002A01018"
    python3 -m data.research.intraday_backfill --dry-run   # resolve + chunk only, no network
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Protocol
from zoneinfo import ZoneInfo

from data.research.backfill import BackfillResult, BackfillState, parse_iso_date, write_summary
from data.research.data_lake import DataLakeWriter


IST = ZoneInfo("Asia/Kolkata")

# Upstox V3 default: minute-level history is served back to January 2022.
DEFAULT_START = date(2022, 1, 1)

# Segments the instrument master uses for spot equities and indices -- the two
# kinds of instrument this backfill resolves symbols against by default. F&O
# contract keys are deliberately excluded: they expire monthly and are not
# stable identifiers to hold years of history under.
EQUITY_SEGMENT = "NSE_EQ"
INDEX_SEGMENT = "NSE_INDEX"
DEFAULT_PIT_ENTITIES = Path("research/data/lake/reference/pit_panel/entities.jsonl")


class CandleClient(Protocol):
    async def historical_candles_v3(
        self, instrument_key: str, unit: str, interval: int, from_date: date, to_date: date
    ) -> tuple[list[dict[str, Any]], str]: ...


def safe_key(instrument_key: str) -> str:
    """Filesystem/dataset-safe form of an instrument key, e.g. NSE_EQ|INE002A01018
    -> NSE_EQ_INE002A01018."""
    return instrument_key.replace("|", "_").replace(" ", "_")


def load_first_trade_dates(path: str | Path = DEFAULT_PIT_ENTITIES) -> dict[str, date]:
    """Load independently observed NSE first-trade dates for current ISIN keys."""
    dates: dict[str, date] = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return dates
    for line in lines:
        try:
            row = json.loads(line)
            first_date = date.fromisoformat(str(row["first_date"]))
            for isin in row.get("isins", []):
                dates[f"NSE_EQ|{isin}"] = first_date
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            continue
    return dates


def validate_candles(
    candles: list[dict[str, Any]], window_start: date, window_end: date, first_trade_date: date | None
) -> str:
    """Reject vendor rows outside the requested or independently observed lifetime."""
    for candle in candles:
        try:
            candle_date = datetime.fromisoformat(str(candle["ts"]).replace("Z", "+00:00")).date()
        except (KeyError, TypeError, ValueError):
            return "invalid_candle_timestamp"
        if first_trade_date is not None and candle_date < first_trade_date:
            return f"pre_listing_candle:{candle_date}:first_trade_date={first_trade_date}"
        if candle_date < window_start or candle_date > window_end:
            return f"candle_outside_requested_window:{candle_date}"
    return ""


def iter_month_windows(start: date, end: date) -> Iterable[tuple[date, date]]:
    """Chunk [start, end] into calendar-month windows, each clipped to the overall
    range. A calendar month is always within the V3 "1 month" limit for 1-15
    minute intervals, regardless of month length, so this never needs to know the
    interval to stay safe."""
    if start > end:
        return
    cursor = start
    while cursor <= end:
        if cursor.month == 12:
            next_month_start = date(cursor.year + 1, 1, 1)
        else:
            next_month_start = date(cursor.year, cursor.month + 1, 1)
        month_end = min(end, next_month_start - timedelta(days=1))
        yield cursor, month_end
        cursor = month_end + timedelta(days=1)


def iter_month_span_windows(start: date, end: date, *, months: int) -> Iterable[tuple[date, date]]:
    """Chunk into windows spanning `months` calendar months each."""
    if start > end or months <= 0:
        return
    cursor = start
    while cursor <= end:
        total = cursor.month - 1 + months
        year = cursor.year + total // 12
        month = total % 12 + 1
        next_start = date(year, month, 1)
        window_end = min(end, next_start - timedelta(days=1))
        yield cursor, window_end
        cursor = window_end + timedelta(days=1)


def max_window_months(unit: str, interval: int) -> int:
    """Largest span V3 will serve in a single request, per its documented limits.

    Chunking everything by calendar month is safe but wasteful: daily candles are
    served a DECADE at a time, so a 10-year daily pull is 1 request per instrument
    rather than 120. At one request per second across a 50-name universe that is
    the difference between roughly a minute and three hours.
    """
    if unit == "minutes":
        return 1 if interval <= 15 else 3   # 1 month / 1 quarter
    if unit == "hours":
        return 3                            # 1 quarter
    return 120                              # days, weeks, months: 1 decade or unlimited


def iter_request_windows(start: date, end: date, *, unit: str, interval: int) -> Iterable[tuple[date, date]]:
    months = max_window_months(unit, interval)
    if months == 1:
        return iter_month_windows(start, end)
    return iter_month_span_windows(start, end, months=months)


def _load_instrument_index(instruments_path: str | Path) -> dict[tuple[str, str], str]:
    """Build a (segment, symbol) -> instrument_key map from the Upstox instrument
    master. Loaded once per process; callers should reuse the result rather than
    calling this per symbol."""
    path = Path(instruments_path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    rows = data.get("instruments", []) if isinstance(data, dict) else []
    index: dict[tuple[str, str], str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        segment = str(row.get("segment", ""))
        symbol = str(row.get("symbol", ""))
        key = str(row.get("instrument_key", ""))
        if segment and symbol and key:
            index[(segment, symbol)] = key
    return index


def resolve_instrument_keys(
    symbols: list[str], segment: str, *, instruments_path: str | Path = "research/data/reference_data/instruments.json"
) -> tuple[list[str], list[str]]:
    """Resolve trading symbols to instrument_keys for one segment. Returns
    (resolved_keys, unresolved_symbols). Order of resolved_keys follows symbols."""
    index = _load_instrument_index(instruments_path)
    resolved: list[str] = []
    unresolved: list[str] = []
    for symbol in symbols:
        key = index.get((segment, symbol))
        if key:
            resolved.append(key)
        else:
            unresolved.append(symbol)
    return resolved, unresolved


def default_universe(
    config_path: str | Path = "config.yaml", *, instruments_path: str | Path = "research/data/reference_data/instruments.json"
) -> tuple[list[str], list[str]]:
    """Default backfill universe: config.yaml's research_data.option_chain_equities
    and option_chain_indices -- the equities/indices the desk already tracks
    option chains for -- resolved to stable NSE_EQ / NSE_INDEX instrument keys.
    Returns (resolved_keys, unresolved_symbols)."""
    try:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except Exception:
        return [], []
    research_cfg = cfg.get("research_data", {}) if isinstance(cfg, dict) else {}
    equities = list(research_cfg.get("option_chain_equities", []) or [])
    indices = list(research_cfg.get("option_chain_indices", []) or [])
    eq_keys, eq_missing = resolve_instrument_keys(equities, EQUITY_SEGMENT, instruments_path=instruments_path)
    idx_keys, idx_missing = resolve_instrument_keys(indices, INDEX_SEGMENT, instruments_path=instruments_path)
    return eq_keys + idx_keys, eq_missing + idx_missing


class RateLimiter:
    """Paces requests to at most `rps` per second by delaying each call until the
    minimum gap since the last one has elapsed. Deliberately conservative:
    Upstox's "Other Standard APIs" bucket (historical candles included) allows
    50/sec, 500/min, 2000/30min combined with other endpoints in that bucket, so
    the default of 1/sec (60/min, 1800/30min) stays well clear of all three
    limits with margin for other agents sharing the same quota."""

    def __init__(self, rps: float = 1.0) -> None:
        self.min_gap = 1.0 / max(0.01, rps)
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last
            if elapsed < self.min_gap:
                await asyncio.sleep(self.min_gap - elapsed)
            self._last = time.monotonic()


async def fetch_window_with_retry(
    client: CandleClient,
    instrument_key: str,
    unit: str,
    interval: int,
    window_start: date,
    window_end: date,
    *,
    limiter: RateLimiter,
    retries: int = 3,
    backoff_seconds: float = 2.0,
) -> tuple[list[dict[str, Any]], str]:
    """Fetch one (instrument, month) window with rate limiting and exponential
    backoff on failure. Returns (candles, error_reason); error_reason is empty on
    success (including a legitimately empty month, e.g. before listing)."""
    last_reason = ""
    for attempt in range(max(1, retries)):
        await limiter.wait()
        candles, reason = await client.historical_candles_v3(instrument_key, unit, interval, window_start, window_end)
        if not reason:
            return candles, ""
        last_reason = reason
        if attempt < retries - 1:
            await asyncio.sleep(backoff_seconds * (2**attempt))
    return [], last_reason


class IntradayCandleBackfill:
    def __init__(
        self,
        lake: DataLakeWriter,
        state: BackfillState,
        client: CandleClient,
        *,
        unit: str = "minutes",
        interval: int = 1,
        rps: float = 1.0,
        retries: int = 3,
        first_trade_dates: dict[str, date] | None = None,
    ) -> None:
        self.lake = lake
        self.state = state
        self.client = client
        self.unit = unit
        self.interval = interval
        self.limiter = RateLimiter(rps)
        self.retries = retries
        self.first_trade_dates = first_trade_dates

    def dataset_for(self, instrument_key: str) -> str:
        return f"market_data/intraday_{self.unit}_{self.interval}/{safe_key(instrument_key)}"

    @staticmethod
    def _candle_signature(candle: dict[str, Any]) -> tuple[Any, ...]:
        """Identity for an unchanged OHLCV observation in an overlapping snapshot.

        Keep the timestamp and all economic fields in the signature: a vendor
        correction at an existing timestamp remains a distinct observation and
        is left for the quality gate to flag/review.
        """
        values: list[Any] = [str(candle.get("instrument_key", "")), str(candle.get("ts", ""))]
        for field in ("open", "high", "low", "close", "volume", "oi"):
            value = candle.get(field)
            try:
                value = float(value) if value is not None else None
                if value is not None and not math.isfinite(value):
                    value = None
            except (TypeError, ValueError):
                value = str(value)
            values.append(value)
        return tuple(values)

    def _exclude_existing_exact_candles(
        self, dataset: str, month_name: str, candles: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Avoid re-writing identical bars already present in monthly snapshots."""
        base = self.lake.normalized_root / dataset
        existing: set[tuple[Any, ...]] = set()
        if base.exists():
            for path in base.rglob("*"):
                if path.suffix not in {".parquet", ".jsonl"} or path.stem.split("_", 1)[0] != month_name:
                    continue
                try:
                    if path.suffix == ".parquet":
                        import pandas as pd

                        records = pd.read_parquet(path).to_dict(orient="records")
                    else:
                        with path.open(encoding="utf-8") as handle:
                            records = [json.loads(line) for line in handle if line.strip()]
                except Exception as error:
                    raise RuntimeError(f"cannot check existing backfill snapshot {path}: {error}") from error
                existing.update(self._candle_signature(row) for row in records)

        unseen: list[dict[str, Any]] = []
        for candle in candles:
            signature = self._candle_signature(candle)
            if signature not in existing:
                unseen.append(candle)
                existing.add(signature)
        return unseen

    async def backfill_instrument(
        self, instrument_key: str, start: date, end: date, *, resume: bool = True, limit_windows: int = 0
    ) -> list[BackfillResult]:
        dataset = self.dataset_for(instrument_key)
        first_trade_date = None if self.first_trade_dates is None else self.first_trade_dates.get(instrument_key)
        if self.first_trade_dates is not None and instrument_key.startswith("NSE_EQ|") and first_trade_date is None:
            result = BackfillResult(
                dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", "missing_nse_first_trade_date"
            )
            self.state.record(result)
            return [result]
        if first_trade_date is not None:
            start = max(start, first_trade_date)
        windows = list(iter_request_windows(start, end, unit=self.unit, interval=self.interval))
        if limit_windows:
            windows = windows[:limit_windows]
        results: list[BackfillResult] = []
        for window_start, window_end in windows:
            if resume and self.state.completed(dataset, window_start, window_end):
                continue
            candles, reason = await fetch_window_with_retry(
                self.client,
                instrument_key,
                self.unit,
                self.interval,
                window_start,
                window_end,
                limiter=self.limiter,
                retries=self.retries,
            )
            if reason:
                result = BackfillResult(dataset, window_start.isoformat(), window_end.isoformat(), "BLOCKED", 0, "", reason)
            else:
                reason = validate_candles(candles, window_start, window_end, first_trade_date)
                if reason:
                    result = BackfillResult(
                        dataset, window_start.isoformat(), window_end.isoformat(), "BLOCKED", 0, "", reason
                    )
                else:
                    month_name = f"{window_start:%Y-%m}"
                    novel_candles = self._exclude_existing_exact_candles(dataset, month_name, candles)
                    if novel_candles:
                        write = self.lake.write_parquet_or_jsonl(dataset, novel_candles, name=month_name)
                        result = BackfillResult(
                            dataset, window_start.isoformat(), window_end.isoformat(), "OK", write.rows, str(write.path)
                        )
                    else:
                        status = "OK" if candles else "EMPTY"
                        detail = "all_candles_already_present_exactly" if candles else ""
                        result = BackfillResult(
                            dataset, window_start.isoformat(), window_end.isoformat(), status, 0, "", detail
                        )
            self.state.record(result)
            results.append(result)
        return results

    async def backfill_universe(
        self,
        instrument_keys: list[str],
        start: date,
        end: date,
        *,
        resume: bool = True,
        limit_windows: int = 0,
        limit_instruments: int = 0,
    ) -> list[BackfillResult]:
        keys = instrument_keys[:limit_instruments] if limit_instruments else instrument_keys
        results: list[BackfillResult] = []
        for instrument_key in keys:
            results.extend(
                await self.backfill_instrument(instrument_key, start, end, resume=resume, limit_windows=limit_windows)
            )
        return results


async def run_backfill(args: argparse.Namespace) -> list[BackfillResult]:
    start = parse_iso_date(args.start)
    end = parse_iso_date(args.end)
    first_trade_dates = load_first_trade_dates(args.pit_entities_path)

    if args.instrument_keys:
        instrument_keys = [key.strip() for key in args.instrument_keys.split(",") if key.strip()]
        unresolved: list[str] = []
    elif args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
        instrument_keys, unresolved = resolve_instrument_keys(symbols, args.segment, instruments_path=args.instruments_path)
    else:
        instrument_keys, unresolved = default_universe(args.config_path, instruments_path=args.instruments_path)

    if unresolved:
        print(json.dumps({"warning": "unresolved_symbols", "symbols": unresolved}, sort_keys=True))

    if args.dry_run:
        window_counts = {
            key: len(
                list(
                    iter_request_windows(
                        max(start, first_trade_dates.get(key, start)),
                        end,
                        unit=args.unit,
                        interval=args.interval,
                    )
                )
            )
            for key in instrument_keys
        }
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "instrument_count": len(instrument_keys),
                    "instrument_keys": instrument_keys,
                    "window_counts": window_counts,
                    "total_requests": sum(window_counts.values()),
                    "estimated_seconds_at_rps": round(sum(window_counts.values()) / max(0.01, args.rps), 1),
                },
                sort_keys=True,
            )
        )
        return []

    from data.research.collectors import UpstoxResearchClient

    lake = DataLakeWriter(args.lake_root)
    state = BackfillState(args.state_db)
    client = UpstoxResearchClient()
    if not client.available():
        print(json.dumps({"error": "missing_upstox_access_token", "hint": "export UPSTOX_ACCESS_TOKEN"}, sort_keys=True))
        return []

    runner = IntradayCandleBackfill(
        lake,
        state,
        client,
        unit=args.unit,
        interval=args.interval,
        rps=args.rps,
        retries=args.retries,
        first_trade_dates=first_trade_dates,
    )
    results = await runner.backfill_universe(
        instrument_keys,
        start,
        end,
        resume=not args.no_resume,
        limit_windows=args.limit_windows,
        limit_instruments=args.limit_instruments,
    )
    date_key = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    summary_path = Path(args.summary_dir) / f"intraday_backfill_{date_key}.json"
    write_summary(results, summary_path)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Resumable intraday candle backfill from the Upstox V3 historical-candle API.")
    today = datetime.now(IST).date()
    parser.add_argument("--start", default=DEFAULT_START.isoformat(), help="First date to backfill (V3 minute data starts 2022-01-01).")
    parser.add_argument("--end", default=today.isoformat())
    parser.add_argument("--symbols", default="", help="Comma-separated trading symbols, e.g. RELIANCE,TCS. Resolved via the instrument master.")
    parser.add_argument("--segment", default=EQUITY_SEGMENT, help="Instrument-master segment used to resolve --symbols (default NSE_EQ).")
    parser.add_argument("--instrument-keys", default="", help="Comma-separated instrument keys, bypassing symbol resolution entirely.")
    parser.add_argument("--unit", default="minutes", choices=("minutes", "hours", "days", "weeks", "months"))
    parser.add_argument("--interval", type=int, default=1)
    parser.add_argument("--rps", type=float, default=1.0, help="Requests per second (default conservative: 1.0).")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--lake-root", default="research/data/lake")
    parser.add_argument("--state-db", default="research/data/lake/catalog/backfill.sqlite")
    parser.add_argument("--summary-dir", default="research/data/analytics/research/backfills")
    parser.add_argument("--instruments-path", default="research/data/reference_data/instruments.json")
    parser.add_argument("--pit-entities-path", default=str(DEFAULT_PIT_ENTITIES))
    parser.add_argument("--config-path", default="config.yaml")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--limit-instruments", type=int, default=0, help="Cap instrument count (0 = all). For smoke testing.")
    parser.add_argument("--limit-windows", type=int, default=0, help="Cap months per instrument (0 = all). For smoke testing.")
    parser.add_argument("--dry-run", action="store_true", help="Resolve instruments and print the chunk plan; no network calls.")
    args = parser.parse_args()

    results = asyncio.run(run_backfill(args))
    if args.dry_run:
        return 0
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    print(json.dumps({"results": len(results), "status_counts": counts}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
