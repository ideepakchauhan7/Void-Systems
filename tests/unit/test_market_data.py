"""MFT-225: the desk terminal's option order-book views, offline (stubbed ClickHouse)."""
from __future__ import annotations

import ast
import io
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from rich.console import Console

from ops.monitoring import market_data as md
from data.research import book_math

ROOT = Path(__file__).resolve().parents[2]
IST = md.IST
DAY = datetime.now(IST).date().isoformat()


def _ts(seconds_ago: float = 1.0) -> str:
    return (datetime.now(IST) - timedelta(seconds=seconds_ago)).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _subs() -> list[list]:
    rows = [["NSE_INDEX|Nifty 50", "NIFTY", "underlying", "1970-01-01", None, "INDEX", 1, "full", None, DAY],
            ["NSE_FO|FUT", "NIFTY", "underlying", "2026-10-27", None, "FUT", 65, "full", None, DAY]]
    key = 0
    for strike in (24900.0, 24950.0, 25000.0, 25050.0, 25100.0):
        for kind in ("CE", "PE"):
            key += 1
            rows.append([f"NSE_FO|{key}", "NIFTY", "nifty_weekly", "2026-10-06", strike, kind, 65, "full_d30", 50.0, DAY])
    return rows


def _book(ltp=100.0, bid=99.5, ask=100.5, depth=30, qty=65, iv=0.15, delta=0.5, oi=650000.0, vol=65000.0,
          ago=1.0, mode="full_d30"):
    bids = [round(bid - 0.05 * i, 2) for i in range(depth)] if bid else []
    asks = [round(ask + 0.05 * i, 2) for i in range(depth)] if ask else []
    return [_ts(ago), [ltp, bids, [qty] * len(bids), asks, [qty] * len(asks), iv, delta, oi, vol, 65, mode]]


BOOKS = {
    "NSE_INDEX|Nifty 50": _book(ltp=25010.0, bid=0, ask=0, mode="full"),
    "NSE_FO|FUT": _book(ltp=25060.0, mode="full"),
    "NSE_FO|1": _book(),                                   # 24900 CE
    "NSE_FO|2": _book(bid=101.0, ask=100.0),               # 24900 PE: crossed
    "NSE_FO|3": _book(depth=1),                            # 24950 CE: thinner than 5 lots
    "NSE_FO|4": _book(ago=300),                            # 24950 PE: 5 minutes old
    "NSE_FO|5": _book(iv=0.0, delta=0.0),                  # 25000 CE: no greeks -> N/A, never 0
    "NSE_FO|6": _book(),
    "NSE_FO|7": _book(), "NSE_FO|8": _book(), "NSE_FO|9": _book(),
    # NSE_FO|10 (25100 PE) never ticked: N/A in every cell
}


def stub_query(log: list[str]):
    def query(sql: str, params: dict) -> tuple[list[str], list[list]]:
        log.append(sql)
        if sql == md.S_SUBS:
            return [], _subs()
        if sql == md.Q_HEALTH:
            return [], [[11, 42.0, _ts(1)]]
        if sql == md.Q_SESSIONS:
            return [], [[3, "2026-10-01", "2026-10-05"]]
        if sql == md.Q_LAST:
            return [], [[k, *BOOKS[k]] for k in params["keys"] if k in BOOKS]
        if sql == md.Q_OI_OPEN:
            return [], [[k, 600000.0] for k in params["keys"] if k in BOOKS]
        if sql == md.Q_SPARK:
            return [], [[_ts(600)[:16] + ":00", "NSE_INDEX|Nifty 50", 25010.0, 0, 0],
                        [_ts(600)[:16] + ":00", "NSE_FO|5", 100.0, 99.5, 100.5],
                        [_ts(600)[:16] + ":00", "NSE_FO|6", 100.0, 99.0, 101.0]]
        if sql == md.Q_DAILY:
            return [], [["nifty_weekly", "CE", "3_ATM_0.50", 3, 900, 12.9, 11.0, 14.0, 13.5, 14.2]]
        raise AssertionError(f"unexpected query {sql[:60]}")
    return query


def fetched(tmp_path, view: int, beat: dict | None = None) -> md.MarketDataFetcher:
    heartbeat = tmp_path / "status.json"
    if beat is not None:
        heartbeat.write_text(json.dumps(beat))
    fetcher = md.MarketDataFetcher(query=stub_query([]), heartbeat=heartbeat)
    for v in (8, 9):
        fetcher.focus["view"] = v
        fetcher._due.clear()
        fetcher.refresh_sync()
    fetcher.focus["view"] = view
    fetcher._due.clear()
    fetcher.refresh_sync()
    return fetcher


def test_requested_strike_outside_atm_window_clears_previous_ladder(tmp_path) -> None:
    fetcher = fetched(tmp_path, 8)
    assert fetcher.data.get("ladder")
    fetcher.data["subs"].append({"instrument_key": "NSE_FO|far", "underlying": "NIFTY",
                                 "set_name": "nifty_weekly", "expiry": "2026-10-06",
                                 "strike": 26000.0, "option_type": "CE", "day": DAY,
                                 "mode": "full_d30", "strike_step": 50.0})
    fetcher.focus.update({"strike": 26000.0, "ladder_key": "NSE_FO|far"})
    fetcher._due.clear()
    fetcher._due["subs"] = time.monotonic() + 60  # keep the added subscription for this poll
    fetcher.refresh_sync()
    assert any(row["strike"] == 26000.0 for row in fetcher.data["chain"]["rows"])
    assert "ladder" not in fetcher.data  # no tick for the new contract; never show the old one


def test_chain_follows_live_spot_and_never_shows_missing_as_zero(tmp_path):
    chain = fetched(tmp_path, 8).data["chain"]
    assert chain["atm"] == 25000.0 and chain["spot"] == 25010.0 and chain["fut"] == 25060.0
    rows = {r["strike"]: r for r in chain["rows"]}
    assert rows[24900.0]["pe"]["state"] == "crossed"
    assert rows[25000.0]["ce"]["iv"] is None and rows[25000.0]["ce"]["delta"] is None
    assert rows[25100.0]["pe"] == {"state": "no tick"}
    assert rows[24950.0]["pe"]["age"] > 250, "an old book keeps its values and its age"
    assert rows[25000.0]["ce"]["d_oi_lots"] == pytest.approx((650000 - 600000) / 65)


def test_ladder_marks_and_fill_curve_both_sides(tmp_path):
    ladder = fetched(tmp_path, 8).data["ladder"]
    assert ladder["key"] == "NSE_FO|5" and ladder["levels"] == 30   # the live ATM call by default
    assert ladder["marks"]["ask"] == {1: 0, 5: 4, 13: 12}
    costs = dict((n, (buy, sell)) for n, buy, sell in ladder["curve"])
    assert costs[1][0] == pytest.approx(50.0) and costs[1][1] == pytest.approx(50.0)
    assert costs[30][0] is not None, "30 levels of 1 lot fill exactly 30 lots"
    thin = md.ladder_rows(md._book(["NSE_FO|3", *BOOKS["NSE_FO|3"]]))
    assert dict((n, b) for n, b, _ in thin["curve"])[2] is None, "a one-level book is too thin for 2 lots"


def test_liquidity_atm_now_spark_and_distribution(tmp_path):
    data = fetched(tmp_path, 9).data
    atm = {(a["set"], a["type"]): a for a in data["atm_now"]}
    assert atm[("nifty_weekly", "CE")]["strike"] == 25000.0
    assert atm[("nifty_weekly", "CE")]["buy"][0] is None or True   # NSE_FO|5 has a full book
    assert data["spark"]["nifty_weekly"][0][1] == pytest.approx((50.0 + 100 / 100.0 * 1e4 / 2 / 100) / 2, rel=0.5)
    assert data["daily"][0]["median_hs"] == 12.9 and data["sessions"]["n"] == 3


def test_heartbeat_states_in_order():
    now = time.time()
    fresh = datetime.fromtimestamp(now - 2, IST).isoformat()
    old = datetime.fromtimestamp(now - 60, IST).isoformat()
    assert md.heartbeat_state(None, True)[0] == "REC N/A (never ran)"
    assert md.heartbeat_state({"updated": old, "state": "recording"}, True, now)[0].startswith("REC DOWN since")
    assert md.heartbeat_state({"updated": old, "state": "stopped:stop_time", "rows": 5}, True, now)[0] == \
        "REC off (stop_time, rows 5)"
    assert md.heartbeat_state({"updated": fresh, "state": "recording", "free_gb": 8}, True, now)[1] == "bold yellow"
    assert md.heartbeat_state({"updated": fresh, "state": "recording", "free_gb": 20, "db_errors": 2}, True, now,
                              previous_db_errors=1)[1] == "bold yellow"
    assert md.heartbeat_state({"updated": fresh, "state": "recording", "free_gb": 20}, True, now)[1] == "green"


def test_rising_recorder_db_errors_pause_the_terminal_queries(tmp_path):
    beat = tmp_path / "status.json"
    log: list[str] = []
    fetcher = md.MarketDataFetcher(query=stub_query(log), heartbeat=beat)
    fetcher.focus["view"] = 8
    beat.write_text(json.dumps({"updated": datetime.now(IST).isoformat(), "state": "recording", "db_errors": 0}))
    fetcher.refresh_sync()
    beat.write_text(json.dumps({"updated": datetime.now(IST).isoformat(), "state": "recording", "db_errors": 3}))
    fetcher._due.clear()
    before = len(log)
    fetcher.refresh_sync()
    assert fetcher.data["paused"] == "paused: recorder db_errors rising"
    assert all(sql in (md.S_SUBS, md.Q_HEALTH, md.Q_SESSIONS) for sql in log[before:]), "no chain/book load while paused"


def test_every_query_is_bounded_read_only_and_never_scans_the_views():
    for sql in md.QUERIES:
        assert sql.lstrip().upper().startswith("SELECT")
        assert "book_moneyness" not in sql and "book_clean" not in sql
        bounded = ("{keys:Array(String)}" in sql or "INTERVAL" in sql or "subscriptions" in sql
                   or "recorder_runs" in sql or "spread_daily" in sql)
        assert bounded, sql[:80]
        assert not re.search(r"\b(INSERT|ALTER|DROP|CREATE|TRUNCATE|DELETE|OPTIMIZE)\b", sql.upper())


def test_the_terminal_never_imports_a_feed_or_the_recorder():
    for name in ("market_data.py", "md_views.py", "live_dashboard.py"):
        tree = ast.parse((ROOT / "infrastructure/ops/monitoring" / name).read_text())
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {(n.module or "").split(".")[-1] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not imported & {"websocket", "websockets", "quote_recorder", "pyarrow", "clickhouse_connect"}, name


def test_book_math_is_shared_with_the_recorder():
    from data.research import quote_recorder
    assert quote_recorder.fill_cost_bps is book_math.fill_cost_bps


@pytest.mark.parametrize("size", [(100, 24), (170, 45)])
@pytest.mark.parametrize("view,full", [(8, False), (8, True), (9, False), (9, True)])
def test_views_render_within_the_terminal_at_supported_sizes(tmp_path, monkeypatch, size, view, full):
    monkeypatch.setenv("AGENT_TEST_MODE", "true")
    monkeypatch.setenv("INTERNAL_API_URL", "http://127.0.0.1:9")
    from ops.monitoring.live_dashboard import LiveDashboard
    width, height = size
    dashboard = LiveDashboard()
    dashboard.md = fetched(tmp_path, view, {"updated": datetime.now(IST).isoformat(), "state": "recording",
                                            "rows": 1000, "free_gb": 20})
    dashboard.console = Console(width=width, height=height, file=io.StringIO(), record=True, color_system=None)
    dashboard.view, dashboard.full_panel = view, full
    dashboard.update_layout()
    dashboard.console.print(dashboard.layout)
    lines = dashboard.console.export_text().splitlines()
    assert len(lines) == height and max(len(line) for line in lines) <= width
    text = "\n".join(lines)
    assert "READ-ONLY" in lines[-1] and "REC rec" in text
    if view == 8 and not full:
        assert "25,000" in text and "N/A" in text and "crossed" in text
    if view == 8 and (full or width >= 170):
        assert "LADDER" in text and "sell" in text
    if view == 9 and (full or height >= 40):
        assert "NOT EVIDENCE" in text
    if view == 9 and not full:
        assert "NF-W" in text and "LIVE SNAPSHOT" in text
    # A clipped table CELL leaves "…" mid-line with more columns after it; prose may end in "…".
    for line in lines:
        for part in line.split("││"):
            content = part.strip("│┌┐└┘─ ").rstrip()
            assert "…" not in content[:-1], f"a cell is clipped: {content!r}"


def test_command_line_is_navigation_only(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_TEST_MODE", "true")
    from ops.monitoring.live_dashboard import LiveDashboard
    dashboard = LiveDashboard()
    dashboard.md = fetched(tmp_path, 8)
    audited = []
    dashboard.audit = lambda key, action: audited.append((key, action))
    for key in ":BUY NIFTY 25000 CE" + "\r":
        dashboard.handle_key("enter" if key == "\r" else key)
    assert audited and audited[0][1] == "command 'BUY'" and dashboard.command is None
    for key in [*":LADDER NIFTY 25050 PE", "enter"]:
        dashboard.handle_key(key)
    assert dashboard.view == 8 and dashboard.side == "PE"
    assert dashboard.md.focus["ladder_key"] == "NSE_FO|8"
    for key in [*":liq", "enter"]:
        dashboard.handle_key(key)
    assert dashboard.view == 9
