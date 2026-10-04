from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path

from data.research.backfill import BackfillState
from data.research.collectors import _token
from data.research.data_lake import DataLakeWriter
from data.research.intraday_backfill import (
    IntradayCandleBackfill,
    RateLimiter,
    default_universe,
    fetch_window_with_retry,
    iter_month_windows,
    load_first_trade_dates,
    resolve_instrument_keys,
    safe_key,
)
from agents.shared.upstox_token_vault import encrypt_token_envelope


def _write_instruments(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"ts_ns": 0, "instruments": rows}), encoding="utf-8")


SAMPLE_INSTRUMENTS = [
    {"segment": "NSE_EQ", "symbol": "RELIANCE", "instrument_key": "NSE_EQ|INE002A01018"},
    {"segment": "NSE_EQ", "symbol": "TCS", "instrument_key": "NSE_EQ|INE467B01029"},
    {"segment": "NSE_INDEX", "symbol": "NIFTY", "instrument_key": "NSE_INDEX|Nifty 50"},
    {"segment": "NSE_FO", "symbol": "RELIANCE", "instrument_key": "NSE_FO|66071"},
]


def test_iter_month_windows_chunks_by_calendar_month() -> None:
    windows = list(iter_month_windows(date(2022, 1, 15), date(2022, 3, 10)))
    assert windows == [
        (date(2022, 1, 15), date(2022, 1, 31)),
        (date(2022, 2, 1), date(2022, 2, 28)),
        (date(2022, 3, 1), date(2022, 3, 10)),
    ]


def test_iter_month_windows_single_day() -> None:
    assert list(iter_month_windows(date(2022, 5, 5), date(2022, 5, 5))) == [(date(2022, 5, 5), date(2022, 5, 5))]


def test_iter_month_windows_empty_range_yields_nothing() -> None:
    assert list(iter_month_windows(date(2022, 5, 5), date(2022, 5, 4))) == []


def test_safe_key_replaces_pipe_and_space() -> None:
    assert safe_key("NSE_INDEX|Nifty 50") == "NSE_INDEX_Nifty_50"


def test_load_first_trade_dates_maps_every_entity_isin(tmp_path: Path) -> None:
    path = tmp_path / "entities.jsonl"
    path.write_text(
        json.dumps({"first_date": "2022-05-24", "isins": ["INE_OLD", "INE_NEW"]}) + "\n",
        encoding="utf-8",
    )
    assert load_first_trade_dates(path) == {
        "NSE_EQ|INE_OLD": date(2022, 5, 24),
        "NSE_EQ|INE_NEW": date(2022, 5, 24),
    }


def test_resolve_instrument_keys_skips_wrong_segment(tmp_path: Path) -> None:
    instruments_path = tmp_path / "instruments.json"
    _write_instruments(instruments_path, SAMPLE_INSTRUMENTS)

    resolved, unresolved = resolve_instrument_keys(
        ["RELIANCE", "TCS", "UNKNOWN_SYMBOL"], "NSE_EQ", instruments_path=instruments_path
    )
    assert resolved == ["NSE_EQ|INE002A01018", "NSE_EQ|INE467B01029"]
    assert unresolved == ["UNKNOWN_SYMBOL"]

    # RELIANCE also exists under NSE_FO in the fixture; resolving against NSE_EQ
    # must not pick up the F&O contract key -- F&O keys expire monthly and are
    # not stable identifiers to hold years of history under.
    assert "NSE_FO|66071" not in resolved


def test_default_universe_reads_research_data_config(tmp_path: Path) -> None:
    instruments_path = tmp_path / "instruments.json"
    _write_instruments(instruments_path, SAMPLE_INSTRUMENTS)
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        json.dumps({"research_data": {"option_chain_equities": ["RELIANCE", "TCS"], "option_chain_indices": ["NIFTY"]}}),
        encoding="utf-8",
    )

    keys, unresolved = default_universe(config_path, instruments_path=instruments_path)
    assert keys == ["NSE_EQ|INE002A01018", "NSE_EQ|INE467B01029", "NSE_INDEX|Nifty 50"]
    assert unresolved == []


def test_default_universe_missing_config_returns_empty(tmp_path: Path) -> None:
    keys, unresolved = default_universe(tmp_path / "missing.yaml", instruments_path=tmp_path / "missing.json")
    assert keys == []
    assert unresolved == []


def test_token_reads_encrypted_vault_without_plaintext_export(tmp_path: Path, monkeypatch) -> None:
    secret = "test-upstox-api-secret"
    token_path = tmp_path / "upstox_token.enc"
    token_path.write_text(encrypt_token_envelope(json.dumps({"access_token": "vault-token"}), secret), encoding="utf-8")
    # _token() loads ./.env and falls back to ./runtime/upstox_token.*, both
    # relative to CWD. From the repo root that re-injected the REAL token into
    # os.environ (unscoped by monkeypatch) and printed it on assertion failure.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("UPSTOX_SECRET_KEY", secret)
    monkeypatch.setenv("UPSTOX_TOKEN_FILE", str(token_path))
    assert _token() == "vault-token"


class _FakeClient:
    """Duck-types CandleClient. Returns one fixed candle per call and counts
    invocations so tests can assert on retry/backoff and resumability behavior."""

    def __init__(self, *, fail_times: int = 0, error: str = "http_500") -> None:
        self.fail_times = fail_times
        self.error = error
        self.calls: list[tuple[str, date, date]] = []

    async def historical_candles_v3(self, instrument_key, unit, interval, from_date, to_date):
        self.calls.append((instrument_key, from_date, to_date))
        if len(self.calls) <= self.fail_times:
            return [], self.error
        return (
            [
                {
                    "instrument_key": instrument_key,
                    "unit": unit,
                    "interval": interval,
                    "ts": f"{from_date.isoformat()}T09:15:00+05:30",
                    "open": 100.0,
                    "high": 101.0,
                    "low": 99.5,
                    "close": 100.5,
                    "volume": 1000,
                    "oi": 0,
                }
            ],
            "",
        )


def test_fetch_window_with_retry_succeeds_after_transient_failures() -> None:
    async def run():
        client = _FakeClient(fail_times=2)
        limiter = RateLimiter(rps=1000.0)  # fast for the test
        candles, reason = await fetch_window_with_retry(
            client, "NSE_EQ|X", "minutes", 1, date(2022, 1, 1), date(2022, 1, 31),
            limiter=limiter, retries=3, backoff_seconds=0.001,
        )
        assert reason == ""
        assert len(candles) == 1
        assert len(client.calls) == 3

    asyncio.run(run())


def test_fetch_window_with_retry_gives_up_after_exhausting_retries() -> None:
    async def run():
        client = _FakeClient(fail_times=10, error="http_429")
        limiter = RateLimiter(rps=1000.0)
        candles, reason = await fetch_window_with_retry(
            client, "NSE_EQ|X", "minutes", 1, date(2022, 1, 1), date(2022, 1, 31),
            limiter=limiter, retries=2, backoff_seconds=0.001,
        )
        assert candles == []
        assert reason == "http_429"
        assert len(client.calls) == 2

    asyncio.run(run())


def test_backfill_instrument_writes_and_records_state(tmp_path: Path) -> None:
    async def run():
        lake = DataLakeWriter(tmp_path / "lake")
        state = BackfillState(tmp_path / "backfill.sqlite")
        client = _FakeClient()
        runner = IntradayCandleBackfill(lake, state, client, unit="minutes", interval=1, rps=1000.0)

        results = await runner.backfill_instrument("NSE_EQ|INE002A01018", date(2022, 1, 1), date(2022, 2, 15))
        assert len(results) == 2  # January window + partial February window
        assert all(r.status == "OK" for r in results)
        assert all(r.rows == 1 for r in results)

        dataset = runner.dataset_for("NSE_EQ|INE002A01018")
        assert dataset == "market_data/intraday_minutes_1/NSE_EQ_INE002A01018"
        assert state.completed(dataset, date(2022, 1, 1), date(2022, 1, 31))
        assert state.completed(dataset, date(2022, 2, 1), date(2022, 2, 15))

    asyncio.run(run())


def test_overlapping_backfill_skips_identical_candles_but_keeps_vendor_revisions(tmp_path: Path) -> None:
    class RevisedClient(_FakeClient):
        def __init__(self):
            super().__init__()
            self.close = 100.5

        async def historical_candles_v3(self, instrument_key, unit, interval, from_date, to_date):
            candles, reason = await super().historical_candles_v3(instrument_key, unit, interval, from_date, to_date)
            if candles:
                candles[0]["close"] = self.close
            return candles, reason

    async def run():
        lake = DataLakeWriter(tmp_path / "lake")
        state = BackfillState(tmp_path / "backfill.sqlite")
        client = RevisedClient()
        runner = IntradayCandleBackfill(lake, state, client, unit="minutes", interval=1, rps=1000.0)
        start, end = date(2022, 1, 1), date(2022, 1, 31)

        first = await runner.backfill_instrument("NSE_EQ|X", start, end, resume=False)
        second = await runner.backfill_instrument("NSE_EQ|X", start, end, resume=False)
        assert first[0].rows == 1
        assert second[0].rows == 0
        assert second[0].reason == "all_candles_already_present_exactly"

        client.close = 101.0
        revised = await runner.backfill_instrument("NSE_EQ|X", start, end, resume=False)
        assert revised[0].rows == 1
        files = list((lake.normalized_root / runner.dataset_for("NSE_EQ|X")).rglob("*.parquet"))
        assert len(files) == 2

    asyncio.run(run())


def test_backfill_starts_at_independent_first_trade_date(tmp_path: Path) -> None:
    async def run():
        lake = DataLakeWriter(tmp_path / "lake")
        state = BackfillState(tmp_path / "backfill.sqlite")
        client = _FakeClient()
        runner = IntradayCandleBackfill(
            lake,
            state,
            client,
            unit="days",
            interval=1,
            rps=1000.0,
            first_trade_dates={"NSE_EQ|NEW": date(2022, 5, 24)},
        )

        results = await runner.backfill_instrument("NSE_EQ|NEW", date(2015, 1, 1), date(2022, 6, 30))
        assert results[0].status == "OK"
        assert client.calls[0][1] == date(2022, 5, 24)

    asyncio.run(run())


def test_backfill_blocks_vendor_candle_before_listing(tmp_path: Path) -> None:
    class BadClient(_FakeClient):
        async def historical_candles_v3(self, instrument_key, unit, interval, from_date, to_date):
            candles, reason = await super().historical_candles_v3(
                instrument_key, unit, interval, from_date, to_date
            )
            candles[0]["ts"] = "2020-01-01T09:15:00+05:30"
            return candles, reason

    async def run():
        lake = DataLakeWriter(tmp_path / "lake")
        state = BackfillState(tmp_path / "backfill.sqlite")
        runner = IntradayCandleBackfill(
            lake,
            state,
            BadClient(),
            unit="days",
            interval=1,
            rps=1000.0,
            first_trade_dates={"NSE_EQ|NEW": date(2022, 5, 24)},
        )
        results = await runner.backfill_instrument("NSE_EQ|NEW", date(2015, 1, 1), date(2022, 6, 30))
        assert results[0].status == "BLOCKED"
        assert results[0].reason.startswith("pre_listing_candle:")

    asyncio.run(run())


def test_backfill_instrument_resumes_and_skips_completed_windows(tmp_path: Path) -> None:
    async def run():
        lake = DataLakeWriter(tmp_path / "lake")
        state = BackfillState(tmp_path / "backfill.sqlite")
        client = _FakeClient()
        runner = IntradayCandleBackfill(lake, state, client, unit="minutes", interval=1, rps=1000.0)

        await runner.backfill_instrument("NSE_EQ|X", date(2022, 1, 1), date(2022, 3, 31))
        calls_after_first_run = len(client.calls)
        assert calls_after_first_run == 3  # Jan, Feb, Mar

        # Re-running the same range with resume=True must not re-fetch any window.
        results = await runner.backfill_instrument("NSE_EQ|X", date(2022, 1, 1), date(2022, 3, 31), resume=True)
        assert results == []
        assert len(client.calls) == calls_after_first_run

    asyncio.run(run())


def test_backfill_instrument_records_blocked_status_on_failure(tmp_path: Path) -> None:
    async def run():
        lake = DataLakeWriter(tmp_path / "lake")
        state = BackfillState(tmp_path / "backfill.sqlite")
        client = _FakeClient(fail_times=100, error="http_401")
        runner = IntradayCandleBackfill(lake, state, client, unit="minutes", interval=1, rps=1000.0, retries=1)

        results = await runner.backfill_instrument("NSE_EQ|X", date(2022, 1, 1), date(2022, 1, 31))
        assert len(results) == 1
        assert results[0].status == "BLOCKED"
        assert results[0].reason == "http_401"
        # A BLOCKED window must not count as completed -- otherwise a real outage
        # would look identical to "nothing to do" on the next resumed run.
        dataset = runner.dataset_for("NSE_EQ|X")
        assert not state.completed(dataset, date(2022, 1, 1), date(2022, 1, 31))

    asyncio.run(run())


def test_backfill_universe_limits_instruments_and_windows(tmp_path: Path) -> None:
    async def run():
        lake = DataLakeWriter(tmp_path / "lake")
        state = BackfillState(tmp_path / "backfill.sqlite")
        client = _FakeClient()
        runner = IntradayCandleBackfill(lake, state, client, unit="minutes", interval=1, rps=1000.0)

        results = await runner.backfill_universe(
            ["NSE_EQ|A", "NSE_EQ|B", "NSE_EQ|C"],
            date(2022, 1, 1),
            date(2022, 6, 30),
            limit_instruments=2,
            limit_windows=1,
        )
        # 2 instruments x 1 window each
        assert len(results) == 2
        assert {r.dataset for r in results} == {runner.dataset_for("NSE_EQ|A"), runner.dataset_for("NSE_EQ|B")}

    asyncio.run(run())


def test_daily_requests_span_a_decade_not_a_month() -> None:
    # V3 serves daily candles a decade at a time. Chunking them monthly is safe
    # but turns a 10-year 50-name pull into 6,000 requests instead of 100.
    from data.research.intraday_backfill import iter_request_windows, max_window_months

    assert max_window_months("minutes", 1) == 1
    assert max_window_months("minutes", 30) == 3
    assert max_window_months("hours", 1) == 3
    assert max_window_months("days", 1) == 120

    daily = list(iter_request_windows(date(2016, 1, 1), date(2026, 1, 1), unit="days", interval=1))
    assert len(daily) == 2
    minutely = list(iter_request_windows(date(2022, 1, 1), date(2022, 6, 30), unit="minutes", interval=1))
    assert len(minutely) == 6


def test_request_windows_tile_the_range_without_gaps_or_overlap() -> None:
    from data.research.intraday_backfill import iter_request_windows

    for unit, interval in (("minutes", 1), ("minutes", 30), ("days", 1)):
        windows = list(iter_request_windows(date(2020, 3, 15), date(2026, 7, 4), unit=unit, interval=interval))
        assert windows[0][0] == date(2020, 3, 15)
        assert windows[-1][1] == date(2026, 7, 4)
        for earlier, later in zip(windows, windows[1:]):
            assert later[0] == earlier[1] + timedelta(days=1)
