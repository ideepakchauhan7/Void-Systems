"""MFT-223: the option order-book recorder's offline logic, and its SQL when ClickHouse is up."""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime

import pytest

from data.research import quote_recorder as q


def test_demo_selection_recentering_frames_decode_and_fill_cost() -> None:
    q.demo()


def _tick(key, minute, *, ltp=0.0, delta=0.0, bid=0.0, ask=0.0, depth=30):
    base = int(datetime(2026, 10, 6, 9, 15, tzinfo=q.IST).timestamp() * 1000)
    m = q.pb.FeedResponse(type=q.pb.live_feed, currentTs=base + minute * 60_000)
    f = m.feeds[key]
    f.requestMode = q.pb.full_d30
    mf = f.fullFeed.marketFF
    mf.ltpc.ltp, mf.optionGreeks.delta = ltp, delta
    for i in range(depth if bid else 0):
        level = mf.marketLevel.bidAskQuote.add()
        level.bidP, level.bidQ, level.askP, level.askQ = bid - .05 * i, 65, ask + .05 * i, 65
    return m.SerializeToString(), (base + minute * 60_000) * 10**6


def test_live_moneyness_spreads_and_corrections_against_a_throwaway_database(monkeypatch) -> None:
    """Spot moves from 25,000 to 25,200: the SAME 25,000 contracts must read ATM at
    first, then the call ITM (-4 steps, delta 0.75) and the put OTM (+4 steps)."""
    try:
        client = q.clickhouse()
        client.command("SELECT 1")
    except Exception:  # noqa: BLE001
        pytest.skip("ClickHouse not running on 127.0.0.1:8123")
    db = f"void_md_test_{os.getpid()}"
    monkeypatch.setattr(q, "CH_DB", db)
    try:
        q.ensure_schema(client)
        day = date(2026, 10, 6)
        ce = q.Contract("NSE_FO|1", "NIFTY", "nifty_weekly", "CE", 65, "full_d30", "2026-10-06", 25000.0, 0,
                        q.INDEXES["NIFTY"], 50.0)
        pe = q.Contract("NSE_FO|2", "NIFTY", "nifty_weekly", "PE", 65, "full_d30", "2026-10-06", 25000.0, 0,
                        q.INDEXES["NIFTY"], 50.0)
        idx = q.Contract(q.INDEXES["NIFTY"], "NIFTY", "underlying", "INDEX", 1, "full")
        meta = {c.key: c for c in (ce, pe, idx)}
        client.insert(f"{db}.subscriptions", q.subscription_rows([ce, pe, idx], day, "open", "x"),
                      column_names=q.SUBSCRIPTION_COLUMNS)
        rows = []
        for minute, spot, ce_delta, pe_delta in ((0, 25000.0, 0.5, -0.5), (1, 25000.0, 0.5, -0.5),
                                                 (2, 25200.0, 0.75, -0.25)):
            for payload, ns in (_tick(idx.key, minute, ltp=spot),
                                _tick(ce.key, minute, ltp=100, delta=ce_delta, bid=99.5, ask=100.5),
                                _tick(pe.key, minute, ltp=100, delta=pe_delta, bid=99.5, ask=100.5)):
                rows += q.decode(payload, ns + 1_000_000, meta, ("f", 0))[2]
        client.insert(f"{db}.book_ticks", rows, column_names=q.TICK_COLUMNS)

        live = client.query(f"""SELECT toMinute(exch_ts), option_type, spot, otm_steps, itm, delta_bucket
                                FROM {db}.book_moneyness ORDER BY exch_ts, option_type""").result_rows
        assert live[0][1:] == ("CE", 25000.0, 0.0, 0, "3_ATM_0.50")
        assert live[-2][1:] == ("CE", 25200.0, -4.0, 1, "2_ITM_0.75")
        assert live[-1][1:] == ("PE", 25200.0, 4.0, 0, "4_OTM_0.25")

        by_delta = {(r[1], r[2]): r for r in client.query(q.spreads_sql([1, 2], "delta"),
                                                          parameters={"d1": day, "d2": day}).result_rows}
        assert set(by_delta) == {("CE", "3_ATM_0.50"), ("CE", "2_ITM_0.75"), ("PE", "3_ATM_0.50"),
                                 ("PE", "4_OTM_0.25")}, "calls and puts are never pooled"
        assert by_delta[("CE", "3_ATM_0.50")][3] == 2 and by_delta[("CE", "2_ITM_0.75")][3] == 1
        assert by_delta[("PE", "4_OTM_0.25")][4][1] == pytest.approx(50.0)
        assert by_delta[("PE", "4_OTM_0.25")][6][1] == pytest.approx(52.5)
        by_steps = {(r[1], r[2]) for r in client.query(q.spreads_sql([1], "steps"),
                                                       parameters={"d1": day, "d2": day}).result_rows}
        assert by_steps == {("CE", 0), ("CE", -4), ("PE", 0), ("PE", 4)}

        client.insert(f"{db}.book_corrections",
                      [[uuid.uuid4(), ce.key, datetime(2026, 10, 6, 9, 17, tzinfo=q.IST),
                        datetime(2026, 10, 6, 9, 17, 30, tzinfo=q.IST), "exclude", "test", "pytest"]],
                      column_names=["correction_id", "instrument_key", "ts_from", "ts_to", "action", "reason",
                                    "corrected_by"])
        assert client.query(f"SELECT count() FROM {db}.book_moneyness WHERE option_type = 'CE'").result_rows[0][0] == 2
        assert client.query(f"SELECT count() FROM {db}.book_ticks").result_rows[0][0] == 9, "ticks are never edited"
    finally:
        client.command(f"DROP DATABASE IF EXISTS {db}")
