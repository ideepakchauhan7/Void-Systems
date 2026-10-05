"""MFT-223: the option order-book recorder's offline logic, and its SQL when ClickHouse is up."""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime

import pytest

from data.research import quote_recorder as q


def test_demo_selection_recentering_frames_decode_and_fill_cost() -> None:
    q.demo()


def test_spreads_and_corrections_against_a_throwaway_database(monkeypatch) -> None:
    try:
        client = q.clickhouse()
        client.command("SELECT 1")
    except Exception:  # noqa: BLE001
        pytest.skip("ClickHouse not running on 127.0.0.1:8123")
    db = f"void_md_test_{os.getpid()}"
    monkeypatch.setattr(q, "CH_DB", db)
    try:
        q.ensure_schema(client)
        k = q.Contract("NSE_FO|1", "NIFTY", "nifty_weekly", "CE", 65, "full_d30", "2026-10-06", 25000.0, 0)
        day = date(2026, 10, 6)
        client.insert(f"{db}.subscriptions", q.subscription_rows([k], day, "open", "x"),
                      column_names=q.SUBSCRIPTION_COLUMNS)
        base = int(datetime(2026, 10, 6, 9, 15, tzinfo=q.IST).timestamp() * 1000)
        rows = []
        for minute in range(3):
            m = q.pb.FeedResponse(type=q.pb.live_feed, currentTs=base + minute * 60_000)
            f = m.feeds[k.key]
            f.requestMode = q.pb.full_d30
            for i in range(30):
                level = f.fullFeed.marketFF.marketLevel.bidAskQuote.add()
                level.bidP, level.bidQ, level.askP, level.askQ = 99.5 - .05 * i, 65, 100.5 + .05 * i, 65
            rows += q.decode(m.SerializeToString(), (base + minute * 60_000) * 10**6, {k.key: k}, ("f", 0))[2]
        client.insert(f"{db}.book_ticks", rows, column_names=q.TICK_COLUMNS)
        result = client.query(q.spreads_sql([1, 2]), parameters={"d1": day, "d2": day}).result_rows
        assert len(result) == 1 and result[0][3] == 3
        assert result[0][4][1] == pytest.approx(50.0) and result[0][6][1] == pytest.approx(52.5)
        client.insert(f"{db}.book_corrections",
                      [[uuid.uuid4(), k.key, datetime(2026, 10, 6, 9, 16, tzinfo=q.IST),
                        datetime(2026, 10, 6, 9, 16, 30, tzinfo=q.IST), "exclude", "test", "pytest"]],
                      column_names=["correction_id", "instrument_key", "ts_from", "ts_to", "action", "reason",
                                    "corrected_by"])
        assert client.query(f"SELECT count() FROM {db}.book_clean").result_rows[0][0] == 2
        assert client.query(f"SELECT count() FROM {db}.book_ticks").result_rows[0][0] == 3
    finally:
        client.command(f"DROP DATABASE IF EXISTS {db}")
