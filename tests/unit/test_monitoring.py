from __future__ import annotations

import asyncio
import io
import os
import pty
import termios
import time

from rich.console import Console


def _dashboard(monkeypatch, *, width: int = 150, height: int = 45, **data):
    monkeypatch.setenv("AGENT_TEST_MODE", "true")
    monkeypatch.setenv("INTERNAL_API_URL", "http://127.0.0.1:9")  # no discovery probing
    from ops.monitoring.live_dashboard import LiveDashboard

    dashboard = LiveDashboard(mode="paper")
    dashboard.console = Console(width=width, height=height, file=io.StringIO())
    dashboard.fetcher.data = dict(data)
    now = time.time()
    dashboard.fetcher.last_update = {key: now for key in data}
    return dashboard


def _screen(dashboard) -> str:
    dashboard.update_layout()
    console = Console(width=dashboard.console.width, height=dashboard.console.height, file=io.StringIO(), record=True)
    console.print(dashboard.layout)
    return console.export_text()


def test_dashboard_renders_every_view_without_data(monkeypatch) -> None:
    from ops.monitoring.live_dashboard import VIEWS, layout_child_names

    dashboard = _dashboard(monkeypatch)
    for view in VIEWS:
        dashboard.view = view
        screen = _screen(dashboard)
        assert "MODE UNKNOWN" in screen  # never defaults to PAPER without the engine saying so
    assert layout_child_names(dashboard.layout) == ["header", "body", "status", "footer"]


def test_mode_comes_from_the_engine_not_the_cli_flag(monkeypatch) -> None:
    dashboard = _dashboard(monkeypatch, health={"mode": "live", "paper_trade": False})
    screen = _screen(dashboard)
    assert " LIVE " in screen
    assert "LAUNCHED AS PAPER" in screen


def test_stale_and_offline_engine_are_labelled(monkeypatch) -> None:
    dashboard = _dashboard(monkeypatch, health={"mode": "paper", "paper_trade": True})
    dashboard.fetcher.last_update["health"] = time.time() - 10
    assert "STALE" in _screen(dashboard)
    dashboard.fetcher.last_update = {}
    dashboard.fetcher.errors = {"health": "URLError: refused"}
    screen = _screen(dashboard)
    assert "OFFLINE" in screen and "URLError: refused" in screen


def test_missing_values_are_na_never_zero(monkeypatch) -> None:
    dashboard = _dashboard(monkeypatch, health={"mode": "paper", "latency": {"end_to_end": {"count": 0, "p50_us": 0, "p99_us": 0}}},
                           risk={"orders": 0, "fill_rate": 0.0, "reject_rate": 0.0}, pnl={})
    dashboard.view = 3
    screen = _screen(dashboard)
    assert "N/A (no samples)" in screen and "0/0 µs" not in screen
    assert "₹0" not in screen  # absent P&L is not zero P&L
    assert "0.0% / 0.0%" not in screen  # no orders means no rate


def test_dead_feed_is_not_reported_ok(monkeypatch) -> None:
    # The engine sets last_tick_timestamp to now when no tick has ever arrived.
    dashboard = _dashboard(monkeypatch, health={"mode": "paper", "tick_count_per_minute": 0, "last_tick_timestamp": time.time_ns()})
    assert "NO TICKS" in _screen(dashboard)


def test_disabled_actions_call_nothing_and_are_audited(monkeypatch) -> None:
    import urllib.request

    import ops.monitoring.live_dashboard as ld

    dashboard = _dashboard(monkeypatch)
    audits = []
    monkeypatch.setattr(ld, "log_agent", lambda *a, **k: audits.append(k))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network call")))
    for key in ["p", "s", "c", "x", "K"]:
        dashboard.handle_key(key)
    dashboard.handle_key("k")  # lowercase k is navigation, never the kill switch
    assert [a["key"] for a in audits] == ["p", "s", "c", "x", "K"]
    assert all(a["executed"] is False for a in audits)
    assert dashboard.running


def test_ladder_command_keeps_requested_strike_across_chain_switch(monkeypatch) -> None:
    dashboard = _dashboard(monkeypatch)
    dashboard.md.data = {
        "chains": [("nifty_weekly", "NIFTY", "2026-10-15"),
                   ("banknifty_monthly", "BANKNIFTY", "2026-10-29")],
        "subs": [{"instrument_key": "BANK-PE", "set_name": "banknifty_monthly",
                  "underlying": "BANKNIFTY", "expiry": "2026-10-29",
                  "strike": 50000.0, "option_type": "PE"}],
        "chain": {"position": 0, "underlying": "NIFTY", "rows": [{"strike": 25000.0}]},
    }
    dashboard.run_command("LADDER BANKNIFTY 50000 PE")
    assert dashboard.chain_index == 1 and dashboard.md.focus["ladder_key"] == "BANK-PE"

    def refresh() -> None:
        dashboard.md.data["chain"] = {"position": 1, "underlying": "BANKNIFTY",
                                      "rows": [{"strike": 49900.0},
                                               {"strike": 50000.0, "ce_key": "BANK-CE", "pe_key": "BANK-PE"}]}
        dashboard.running = False

    async def inline(func) -> None:
        func()

    dashboard.md.refresh_sync = refresh
    monkeypatch.setattr(asyncio, "to_thread", inline)
    asyncio.run(dashboard.md_poll_loop())
    assert dashboard.chain_sel == 1
    dashboard.handle_key("h")
    assert dashboard.md.focus["strike"] == 50000.0 and dashboard.md.focus["ladder_key"] == "BANK-CE"
    dashboard.handle_key("[")
    assert dashboard.md.focus["strike"] is None and dashboard.md.focus["ladder_key"] is None


def test_quit_needs_a_second_press_only_when_live(monkeypatch) -> None:
    live = _dashboard(monkeypatch, health={"mode": "live", "paper_trade": False})
    live.handle_key("q")
    assert live.running
    live.handle_key("q")
    assert not live.running
    paper = _dashboard(monkeypatch, health={"mode": "paper", "paper_trade": True})
    paper.handle_key("q")
    assert not paper.running


def test_raw_terminal_restores_attributes_after_an_exception() -> None:
    from ops.monitoring.live_dashboard import raw_terminal

    master, slave = pty.openpty()
    try:
        before = termios.tcgetattr(slave)
        try:
            with raw_terminal(slave):
                assert not termios.tcgetattr(slave)[3] & termios.ICANON
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        assert termios.tcgetattr(slave) == before
    finally:
        os.close(master)
        os.close(slave)


def test_malformed_payloads_and_small_terminals_do_not_crash(monkeypatch) -> None:
    from ops.monitoring.live_dashboard import VIEWS

    dashboard = _dashboard(monkeypatch, health="garbage", orders={"orders": "x"}, positions=[1, 2],
                           ranked={"a": 1}, risk=None, pnl=[None], alerts="nope", system=7)
    for view in VIEWS:
        dashboard.view = view
        _screen(dashboard)
    small = _dashboard(monkeypatch, width=60, height=20)
    assert "needs 100x24" in _screen(small)


def test_poller_keeps_the_last_good_value_when_a_read_fails(monkeypatch) -> None:
    dashboard = _dashboard(monkeypatch)
    monkeypatch.delenv("AGENT_TEST_MODE")
    replies = iter([{"mode": "paper"}, {}, {}, {}, {}])

    def fake_get(endpoint):
        try:
            return next(replies)
        except StopIteration:
            raise OSError("engine gone") from None

    monkeypatch.setattr(dashboard.fetcher, "_get", fake_get)
    dashboard.fetcher.refresh_sync()
    assert dashboard.fetcher.data["health"] == {"mode": "paper"}
    dashboard.fetcher.refresh_sync()
    assert dashboard.fetcher.data["health"] == {"mode": "paper"}  # kept, and shown STALE once old
    assert "engine gone" in dashboard.fetcher.errors["health"]


def test_prices_are_never_truncated_at_any_supported_width(monkeypatch) -> None:
    # Found by the pty end-to-end run: at 160 columns prices rendered as "1,334…".
    health = {"mode": "paper", "instruments": {"NSE_EQ|INE002A01018": {"bid": 1334.2, "ask": 1334.4, "mid": 1334.3,
              "ltp": 1334.3, "bid_qty": 520, "ask_qty": 310, "seq": 88121}}}
    orders = {"orders": [{"client_order_id": 7, "symbol": "NSE_EQ|INE002A01018", "side": "BUY", "status": "OPEN",
                          "qty": 10, "filled_qty": 0, "leaves_qty": 10, "price": 12345.65}]}
    for width in (100, 160, 220):
        screen = _screen(_dashboard(monkeypatch, width=width, height=40, health=health, orders=orders))
        for figure in ("1,334.20", "1,334.40", "12,345.65", "88121"):
            assert figure in screen, (width, figure)


MFT126_HEALTH = {
    "mode": "paper", "paper_trade": True,
    "strategy": {"active": "observe_only", "observe_only": True, "constructible": True},
    "market_data_queue": {"depth": 3, "capacity": 4095},
    "gateway": {"kind": "paper", "last_reject": "NONE", "rejects_by_reason": {}},
    "instruments": {
        "NSE_EQ|AAA": {"bid": 100.0, "ask": 100.1, "bids": [[100.0, 50], [99.9, 70]], "asks": [[100.1, 40], [100.2, 90]]},
        "NSE_EQ|BBB": {"bid": 200.0, "ask": 200.2, "bids": [[200.0, 5]], "asks": [[200.2, 6]]},
    },
}


def test_depth_ladder_marks_our_resting_order_and_switches_symbol(monkeypatch) -> None:
    orders = {"orders": [{"client_order_id": 1, "symbol": "NSE_EQ|AAA", "side": "BUY", "status": "OPEN",
                          "qty": 5, "filled_qty": 0, "leaves_qty": 5, "price": 99.9}]}
    dashboard = _dashboard(monkeypatch, width=220, health=MFT126_HEALTH, orders=orders)
    screen = _screen(dashboard)
    assert "DEPTH · AAA" in screen and "99.90" in screen and "◀ our BUY" in screen
    dashboard.handle_key("]")
    assert "DEPTH · BBB" in _screen(dashboard)


def test_depth_ladder_is_na_on_an_engine_without_depth(monkeypatch) -> None:
    health = {"mode": "paper", "instruments": {"NSE_EQ|AAA": {"bid": 100.0, "ask": 100.1}}}
    assert "does not publish depth" in _screen(_dashboard(monkeypatch, width=220, health=health))


def test_positions_use_engine_per_symbol_pnl(monkeypatch) -> None:
    positions = {"positions": {"NSE_EQ|AAA": {"qty": 10, "mark_price": 105.0, "value": 1050.0},
                               "NSE_EQ|RRR": {"qty": 7, "mark_price": 50.0, "value": 350.0}}}
    pnl = {"by_symbol": {
        "NSE_EQ|AAA": {"net_qty": 10, "avg_price": 100.0, "avg_known": True, "mark_price": 105.0,
                       "realized_pnl_paise": 12345, "unrealized_pnl_paise": 5000},
        "NSE_EQ|RRR": {"net_qty": 7, "avg_price": 0.0, "avg_known": False, "mark_price": 50.0,
                       "realized_pnl_paise": 0, "unrealized_pnl_paise": 35000},
        "NSE_EQ|FLAT": {"net_qty": 0, "avg_price": 0.0, "avg_known": False, "mark_price": 80.0,
                        "realized_pnl_paise": -2500, "unrealized_pnl_paise": 0}}}
    dashboard = _dashboard(monkeypatch, width=220, positions=positions, pnl=pnl)
    dashboard.view = 3
    screen = _screen(dashboard)
    aaa = next(line for line in screen.splitlines() if "AAA" in line)
    assert "100.00" in aaa and "₹50" in aaa and "₹123" in aaa  # avg, unrealized, realized from the engine
    flat = next(line for line in screen.splitlines() if "FLAT" in line)
    assert "-₹25" in flat  # closed today: realized P&L still shown
    rrr = next(line for line in screen.splitlines() if "RRR" in line).split("││")[0]  # positions panel only
    assert rrr.count("N/A") == 2 and "₹350" in rrr  # restored lot: AVG and UNREAL unknown, value still real
    assert "from the engine" in screen
    # Found against real engine output: a restored position with no book has no mark, and the
    # engine then reports value 0. Unknown mark means unknown value, never a false zero.
    nomark = _dashboard(monkeypatch, width=220, positions={"positions": {"NSE_FO|1": {"qty": 1, "mark_price": 0, "value": 0}}},
                        pnl={"by_symbol": {"NSE_FO|1": {"net_qty": 1, "avg_known": False, "realized_pnl_paise": 0}}})
    nomark.view = 3
    row = next(line for line in _screen(nomark).splitlines() if " 1 " in line and "+1" in line).split("││")[0]
    assert "N/A" in row and row.count("₹0") <= 1  # only REALIZED may be a genuine ₹0


def test_header_and_status_show_engine_strategy_gateway_and_queue(monkeypatch) -> None:
    screen = _screen(_dashboard(monkeypatch, width=220, health=MFT126_HEALTH))
    assert "observe_only (observe-only)" in screen
    assert "GATEWAY paper" in screen
    assert "md queue 3/4,095" in screen
    unbuildable = dict(MFT126_HEALTH, strategy={"active": "old_hft", "observe_only": False, "constructible": False},
                       gateway={"kind": "upstox", "last_reject": "DAILY_LOSS"})
    screen = _screen(_dashboard(monkeypatch, width=220, health=unbuildable))
    assert "NOT CONSTRUCTIBLE" in screen and "last reject DAILY_LOSS" in screen


def _fake_proc(tmp_path, pid: int, argv: list[str], cwd) -> None:
    entry = tmp_path / "proc" / str(pid)
    entry.mkdir(parents=True)
    (entry / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    (entry / "cwd").symlink_to(cwd)


def test_find_engine_reads_config_and_port_from_the_engines_own_argv(tmp_path) -> None:
    from ops.monitoring.live_dashboard import engine_config, find_engine

    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "config.json").write_text(
        '{"max_gross_exposure": 100000.0, "log_dir": "run/logs", "health_port": 18081}', encoding="utf-8")
    _fake_proc(tmp_path, 10, ["/usr/bin/python3", "x.py", "--config=nope"], tmp_path)
    assert find_engine(tmp_path / "proc") is None  # only the engine binaries count
    _fake_proc(tmp_path, 20, ["./build/trading_firm", "--config=run/config.json", "--health-port=18140"], tmp_path)
    _fake_proc(tmp_path, 15, ["./build/trading_engine", "--config", "other.json"], tmp_path)
    engine = find_engine(tmp_path / "proc")
    assert engine["pid"] == 20 and engine["count"] == 2 and engine["cli_port"] == 18140
    assert engine["config"] == str(tmp_path / "run" / "config.json")
    cfg = engine_config(engine)
    assert cfg["limits"] == {"max_gross_exposure": 100000.0}
    assert cfg["log_dir"] == str(tmp_path / "run" / "logs")


def test_poller_follows_the_engines_port_unless_the_operator_pinned_one(monkeypatch) -> None:
    fetcher = _dashboard(monkeypatch).fetcher
    monkeypatch.delenv("INTERNAL_API_URL")
    fetcher.adopt_engine({"cli_port": 18140}, {"health_port": 18081})
    assert fetcher.base_url == "http://127.0.0.1:18140"
    fetcher.adopt_engine({"cli_port": None}, {"health_port": 18081})
    assert fetcher.base_url == "http://127.0.0.1:18081"
    monkeypatch.setenv("INTERNAL_API_URL", "http://127.0.0.1:9")
    fetcher.adopt_engine({"cli_port": 18140}, None)
    assert fetcher.base_url == "http://127.0.0.1:18081"


def test_limits_come_from_the_running_engines_config_never_config_yaml(monkeypatch) -> None:
    dashboard = _dashboard(monkeypatch, width=220, risk={"gross_exposure_paise": 5_000_000})
    dashboard.view = 3
    screen = _screen(dashboard)
    assert "no trading_firm process found" in screen
    assert "5,000,000" not in screen  # config.yaml's limit must not stand in for the engine's
    dashboard.fetcher.data.update(
        engine_proc={"pid": 42, "count": 1},
        engine_config={"path": "runtime/s/config.json", "readable": True,
                       "limits": {"max_gross_exposure": 100000.0, "max_order_value": 100000.0, "max_position_qty": 5}})
    screen = _screen(dashboard)
    assert "50.0% of ₹100,000" in screen
    assert "runtime/s/config.json" in screen and "engine pid 42" in screen


def test_status_shows_drops_and_reconnects_from_metrics(monkeypatch) -> None:
    from ops.monitoring.live_dashboard import parse_metrics

    metrics = parse_metrics("# HELP x\nvoid_systems_dropped_messages_total 3\nvoid_systems_reconnects_total 2\nother 9\n")
    assert metrics == {"void_systems_dropped_messages_total": 3.0, "void_systems_reconnects_total": 2.0}
    assert "drops/reconnects 3/2" in _screen(_dashboard(monkeypatch, width=220, metrics=metrics))
    assert "drops/reconnects N/A (no /metrics)" in _screen(_dashboard(monkeypatch, width=220))


def test_execution_view_shows_stages_rejects_and_order_events(tmp_path, monkeypatch) -> None:
    from ops.monitoring.live_dashboard import trade_events

    log = tmp_path / "trades.log"
    log.write_text(
        '{"ts_wall_ns":1790051696759384698,"event":"order_accepted","cl_ord_id":1,"symbol":"NSE_FO|68407","side":"BUY","qty":1,"price_paise":2346155}\n'
        '{"ts_wall_ns":1790051775080752210,"event":"fill","cl_ord_id":1,"symbol":"NSE_FO|68407","qty":1,"price_paise":2346535}\n'
        '{"ts_wall_ns":1790051775080752211,"event":"pnl_update"}\n', encoding="utf-8")
    events = trade_events(log)
    assert [e["event"] for e in events] == ["fill", "order_accepted"]  # newest first, no pnl rows
    assert events[0]["side"] == "BUY"  # fills carry no side; joined from order_accepted
    health = {"mode": "paper", "latency": {"end_to_end": {"count": 11, "p50_us": 10, "p95_us": 25, "p99_us": 25, "avg_us": 7.1},
                                           # the engine's real shape for an unsampled stage: every field 0
                                           "fill": {"avg_us": 0, "count": 0, "p50_us": 0, "p95_us": 0, "p99_us": 0, "total_us": 0}},
              "gateway": {"kind": "paper", "last_reject": "MAX_ORDER_VALUE", "rejects_by_reason": {"MAX_ORDER_VALUE": 4}}}
    dashboard = _dashboard(monkeypatch, width=220, height=60, health=health, risk={"orders": 5, "fills": 1, "cancels": 0, "rejects": 4},
                           trade_events=events, log_dir=str(tmp_path))
    dashboard.view = 2
    lines = _screen(dashboard).splitlines()
    row = {name: next(l for l in lines if l.lstrip("│ ").startswith(name + " ")) for name in ("end_to_end", "fill")}
    assert "25" in row["end_to_end"].split("│")[1] and "N/A" not in row["end_to_end"].split("│")[1]
    assert "N/A" in row["fill"].split("│")[1]  # zero samples is not a 0 µs latency
    screen = "\n".join(lines)
    assert "MAX_ORDER_VALUE" in screen and "23,465.35" in screen and "BUY" in screen


def test_logs_view_merges_newest_first_and_redacts_secrets(tmp_path, monkeypatch) -> None:
    from ops.monitoring.live_dashboard import read_engine_logs

    (tmp_path / "system.log").write_text('{"ts_wall_ns":2,"level":"INFO","event":"startup","access_token":"abc123"}\n', encoding="utf-8")
    (tmp_path / "errors.log").write_text('{"ts_wall_ns":3,"level":"ERROR","event":"feed_disconnect"}\n', encoding="utf-8")
    rows = read_engine_logs(tmp_path)
    assert [r["event"] for r in rows] == ["feed_disconnect", "startup"]
    dashboard = _dashboard(monkeypatch, width=220, engine_logs=rows, log_dir=str(tmp_path))
    dashboard.view = 4
    screen = _screen(dashboard)
    assert "feed_disconnect" in screen and "access_token=<redacted>" in screen
    assert "abc123" not in screen


def test_log_filter_cycles_and_keeps_old_errors_behind_an_info_flood(tmp_path, monkeypatch) -> None:
    from ops.monitoring.live_dashboard import read_engine_logs

    (tmp_path / "errors.log").write_text('{"ts_wall_ns":1,"level":"ERROR","event":"feed_disconnect"}\n', encoding="utf-8")
    (tmp_path / "system.log").write_text("".join(
        f'{{"ts_wall_ns":{i + 10},"level":"INFO","event":"tick_batch_{i}"}}\n' for i in range(200)), encoding="utf-8")
    rows = read_engine_logs(tmp_path)
    assert any(r["event"] == "feed_disconnect" for r in rows)  # 200 newer INFO lines do not evict it
    dashboard = _dashboard(monkeypatch, width=220, engine_logs=rows, log_dir=str(tmp_path))
    dashboard.view = 4
    assert "filter ALL" in _screen(dashboard)
    dashboard.handle_key("f")
    dashboard.handle_key("f")
    screen = _screen(dashboard)
    assert "filter ERROR (1/61)" in screen and "feed_disconnect" in screen and "tick_batch" not in screen
    dashboard.handle_key("f")
    assert "filter ALL" in _screen(dashboard)


def test_orders_panel_keeps_filled_orders_visible(monkeypatch) -> None:
    # The engine's /internal/orders lists OPEN orders only: an order that fills
    # vanishes from it, so the panel must also show today's orders from trades.log.
    from ops.monitoring.live_dashboard import order_history

    events = [
        {"ts_wall_ns": 3, "event": "fill", "cl_ord_id": 2, "side": "BUY", "qty": 1, "price_paise": 2331260},
        {"ts_wall_ns": 2, "event": "order_accepted", "cl_ord_id": 2, "symbol": "NSE_FO|68407", "side": "BUY", "qty": 1, "price_paise": 2331260},
        {"ts_wall_ns": 1, "event": "order_accepted", "cl_ord_id": 1, "symbol": "NSE_FO|68407", "side": "BUY", "qty": 2, "price_paise": 2328135},
        {"ts_wall_ns": 4, "event": "fill", "cl_ord_id": 1, "side": "BUY", "qty": 1, "price_paise": 2328135},
        {"ts_wall_ns": 5, "event": "order_accepted", "cl_ord_id": 3, "symbol": "NSE_FO|68407", "side": "SELL", "qty": 1, "price_paise": 2330000},
        {"ts_wall_ns": 6, "event": "order_rejected", "cl_ord_id": 3},
    ]
    history = order_history(events)
    assert [(o["cl_ord_id"], o["status"]) for o in history] == [(3, "REJECTED"), (2, "FILLED"), (1, "PARTIAL")]
    dashboard = _dashboard(monkeypatch, width=220, height=50, orders={"orders": [], "count": 0},
                           trade_events=events, order_history=history)
    screen = _screen(dashboard)
    assert "OPEN (0)" in screen and "TODAY (3)" in screen
    assert "FILLED" in screen and "PARTIAL" in screen and "REJECTED" in screen and "23,312.60" in screen


def test_order_history_is_built_from_the_whole_log_not_the_event_window(monkeypatch, tmp_path) -> None:
    # 2026-09-28: history came from the newest 40 events, so an order whose 50 small fills
    # filled that window lost its order_accepted row (PARTIAL, qty 0, price N/A) and older orders vanished.
    import json

    monkeypatch.setenv("AGENT_TEST_MODE", "true")
    from ops.monitoring.live_dashboard import DashboardDataFetcher

    rows = [{"ts_wall_ns": 1, "event": "order_accepted", "cl_ord_id": 1, "symbol": "X", "side": "BUY", "qty": 5, "price_paise": 100},
            {"ts_wall_ns": 2, "event": "fill", "cl_ord_id": 1, "qty": 5, "price_paise": 100},
            {"ts_wall_ns": 3, "event": "order_accepted", "cl_ord_id": 2, "symbol": "Y", "side": "BUY", "qty": 50, "price_paise": 100}]
    rows += [{"ts_wall_ns": 4 + i, "event": "fill", "cl_ord_id": 2, "qty": 1, "price_paise": 100} for i in range(50)]
    (tmp_path / "trades.log").write_text("".join(json.dumps(r) + "\n" for r in rows))
    fetcher = DashboardDataFetcher()
    fetcher.data = {"engine_config": {"log_dir": str(tmp_path)}}
    fetcher.refresh_sync()
    assert len(fetcher.data["trade_events"]) == 40
    assert [(o["cl_ord_id"], o["status"], o["qty"]) for o in fetcher.data["order_history"]] == [(2, "FILLED", 50), (1, "FILLED", 5)]


def test_fill_rate_is_shown_as_fills_per_order(monkeypatch) -> None:
    # the engine's fill_rate counts fill events, so 47 orders with 112 partial fills read "238.3%"
    dashboard = _dashboard(monkeypatch, width=220, height=50, risk={"orders": 47, "fills": 112, "fill_rate": 112 / 47, "reject_rate": 0.0})
    dashboard.view = 3
    screen = _screen(dashboard)
    assert "Fills per order / Reject rate" in screen and "2.38 / 0.0%" in screen and "238" not in screen


def test_feed_is_never_ok_while_the_engine_is_stale(monkeypatch) -> None:
    # 2026-09-24: 76 min after the session ended the header still said "FEED OK" in green.
    health = {"mode": "paper", "tick_count_per_minute": 233, "last_tick_timestamp": time.time_ns()}
    dashboard = _dashboard(monkeypatch, width=220, health=health)
    assert "FEED OK" in _screen(dashboard)
    dashboard.fetcher.last_update["health"] = time.time() - 76 * 60
    screen = _screen(dashboard)
    assert "FEED OK" not in screen and "UNKNOWN (engine stale" in screen


def test_an_exited_engines_session_stays_in_view(monkeypatch) -> None:
    from ops.monitoring.live_dashboard import carry_engine_config

    last = {"path": "runtime/s/config.json", "readable": True, "log_dir": "runtime/s/logs",
            "limits": {"max_gross_exposure": 100000.0}}
    assert carry_engine_config({"pid": 1}, {"path": "new"}, last) == {"path": "new"}  # a live engine wins
    assert carry_engine_config(None, None, None) is None                               # never saw one
    kept = carry_engine_config(None, None, last)
    assert kept["exited"] is True and kept["log_dir"] == "runtime/s/logs"
    dashboard = _dashboard(monkeypatch, width=220, engine_config=kept, log_dir="runtime/s/logs",
                           engine_logs=[{"ts_wall_ns": 1, "level": "INFO", "event": "startup"}])
    dashboard.view = 4
    assert "engine exited: last session's logs" in _screen(dashboard)
    dashboard.view = 3
    assert "LAST engine's config runtime/s/config.json" in _screen(dashboard)


def test_arrow_keys_are_parsed() -> None:
    from ops.monitoring.live_dashboard import split_keys

    assert split_keys("j\x1b[Ak\x1b[Bq") == (["j", "up", "k", "down", "q"], "")
    assert split_keys("\x1b") == ([], "\x1b")
    first, pending = split_keys("\x1b[")
    assert first == [] and pending == "\x1b["
    assert split_keys(pending + "A") == (["up"], "")


def test_pnl_panel_colors() -> None:
    from ops.monitoring.live_dashboard import LiveDashboard

    assert LiveDashboard.pnl_color(100) == "bright_green"
    assert LiveDashboard.pnl_color(-100) == "bright_red"
    assert LiveDashboard.pnl_color(0) == "white"


def test_risk_panel_thresholds() -> None:
    from ops.monitoring.live_dashboard import LiveDashboard

    assert LiveDashboard.risk_color(50) == "bright_green"
    assert LiveDashboard.risk_color(75) == "bright_yellow"
    assert LiveDashboard.risk_color(90) == "bright_red"
    assert "bright_red" in LiveDashboard.risk_color(100)


def test_prometheus_metrics_exported() -> None:
    os.environ["AGENT_TEST_MODE"] = "true"
    from ops.monitoring.prometheus_exporter import PrometheusExporter

    exporter = PrometheusExporter()
    asyncio.run(exporter.collect_and_export(once=True))
    body = exporter.sink.render_text().decode()
    for name in [
        "pnl_today_net_inr",
        "dll_used_pct",
        "tick_to_trade_us_p99",
        "risk_stage_us_p99",
        "fill_stage_us_p99",
        "end_to_end_us_p99",
        "hft_orders_count",
        "risk_locked",
        "agents_healthy_count",
        "cpu_usage_pct",
        "alpha_proposals_pending",
    ]:
        assert name in body


def test_trading_metrics_preserve_unknowns_and_core_units() -> None:
    import math

    from prometheus_client import CollectorRegistry, generate_latest
    from ops.monitoring.prometheus_exporter import MetricSink, PrometheusExporter

    class API:
        async def get_pnl(self):
            return {"daily_pnl_paise": 12345, "unrealized_pnl_paise": 500,
                    "weekly_pnl_paise": 12300}

        async def get_positions(self):
            return {"positions": {"A": {}, "B": {}}, "count": 2}

    registry = CollectorRegistry()
    exporter = PrometheusExporter.__new__(PrometheusExporter)
    exporter.api = API()
    exporter.sink = MetricSink(registry=registry)
    asyncio.run(exporter._collect_trading())
    values = exporter.sink.values
    assert values["open_positions_count", ()] == 2
    assert values["pnl_unrealized_inr", ()] == 5
    assert values["pnl_week_inr", ()] == 123
    assert math.isnan(values["pnl_today_net_inr", ()])
    assert math.isnan(values["trades_total_today", ()])
    assert b"trades_total_today NaN" in generate_latest(registry)
    assert b"trades_total_today_total" not in generate_latest(registry)

    async def failed():
        raise ConnectionError("engine unavailable")

    exporter.api.get_pnl = failed
    exporter.api.get_positions = failed
    asyncio.run(exporter._collect_trading())
    assert math.isnan(values["open_positions_count", ()])
    assert math.isnan(values["pnl_unrealized_inr", ()])
    assert "open_positions_count NaN" in exporter.sink.render_text().decode()


def test_daily_trade_metric_can_reset() -> None:
    from prometheus_client import CollectorRegistry, generate_latest
    from ops.monitoring.prometheus_exporter import MetricSink

    registry = CollectorRegistry()
    sink = MetricSink(registry=registry)
    for count in (10, 0, 1):
        sink.set("trades_total_today", count)
    assert b"trades_total_today 1.0" in generate_latest(registry)


def test_risk_metrics_convert_core_paise_to_rupees(tmp_path, monkeypatch) -> None:
    import math

    from prometheus_client import CollectorRegistry
    from ops.monitoring import prometheus_exporter

    class API:
        async def get_risk_metrics(self):
            return {"daily_loss_limit_paise": 100000, "gross_exposure_paise": 250000}

    monkeypatch.setattr(prometheus_exporter, "ROOT", tmp_path)
    monkeypatch.setattr(prometheus_exporter, "ALERT_PATHS", [])
    exporter = prometheus_exporter.PrometheusExporter.__new__(prometheus_exporter.PrometheusExporter)
    exporter.api = API()
    exporter.sink = prometheus_exporter.MetricSink(registry=CollectorRegistry())
    asyncio.run(exporter._collect_risk())
    assert exporter.sink.values["dll_limit_inr", ()] == 1000
    assert exporter.sink.values["gross_exposure_inr", ()] == 2500

    async def missing():
        return {}

    exporter.api.get_risk_metrics = missing
    asyncio.run(exporter._collect_risk())
    assert math.isnan(exporter.sink.values["dll_limit_inr", ()])
    assert math.isnan(exporter.sink.values["gross_exposure_inr", ()])


def test_hermes_latency_observes_each_log_row_once(tmp_path, monkeypatch) -> None:
    import json

    from prometheus_client import CollectorRegistry, generate_latest
    from ops.monitoring import prometheus_exporter

    monkeypatch.setattr(prometheus_exporter, "ROOT", tmp_path)
    log_dir = tmp_path / "intelligence/agents/logs"
    log_dir.mkdir(parents=True)
    log_path = log_dir / "orchestrator.jsonl"
    log_path.write_text("")
    registry = CollectorRegistry()
    exporter = prometheus_exporter.PrometheusExporter.__new__(prometheus_exporter.PrometheusExporter)
    exporter.sink = prometheus_exporter.MetricSink(registry=registry)
    exporter._hermes_cursor = None
    exporter._hermes_calls = 0
    exporter._hermes_timeouts = 0
    asyncio.run(exporter._collect_agents())
    row = json.dumps({"message": "hermes completed", "duration_s": 0.2}) + "\n"
    with log_path.open("a") as stream:
        stream.write(row)
    asyncio.run(exporter._collect_agents())
    asyncio.run(exporter._collect_agents())
    assert b"hermes_latency_seconds_count 1.0" in generate_latest(registry)
    with log_path.open("a") as stream:
        stream.write(row)
    asyncio.run(exporter._collect_agents())
    assert b"hermes_latency_seconds_count 2.0" in generate_latest(registry)
    with log_path.open("a") as stream:
        stream.write(row * 5000)
    asyncio.run(exporter._collect_agents())
    assert exporter.sink.values["hermes_calls_total", ()] == 5002
    with log_path.open("a") as stream:
        stream.write(json.dumps({"message": "hermes timeout"}) + "\n")
    asyncio.run(exporter._collect_agents())
    assert exporter.sink.values["hermes_timeouts_total", ()] == 1


def test_telegram_commands() -> None:
    os.environ["AGENT_TEST_MODE"] = "true"
    from ops.monitoring.telegram_monitor import TelegramMonitor

    async def run() -> None:
        monitor = TelegramMonitor()
        try:
            for command in ["/pnl", "/positions", "/risk", "/latency", "/agents", "/strategies", "/signals", "/health", "/today"]:
                response = await monitor.command(command)
                assert isinstance(response, str)
                assert response
            kill = await monitor.command("/killswitch")
            assert "Read-only" in kill
        finally:
            await monitor.close()

    asyncio.run(run())


def test_execution_view_shows_the_sandbox_shadow(monkeypatch) -> None:
    from ops.monitoring.live_dashboard import sandbox_shadow_rows

    assert sandbox_shadow_rows({}) == [("Sandbox shadow", "N/A", "grey50")]
    assert sandbox_shadow_rows({"sandbox_shadow": {"enabled": False, "reason": "no_sandbox_token"}})[0][1] == \
        "off (no_sandbox_token)"
    shadow = {"enabled": True, "queued": 3, "accepted": 2, "rejected": 0, "rate_limited": 1, "dropped": 0,
              "cancelled": 1, "cancel_failed": 1, "ack_samples": 2, "ack_p50_us": 45100, "ack_p95_us": 124799,
              "ack_p99_us": 124799, "ack_max_us": 124799, "last_error": "HTTP 429 "}
    rows = {label: (value, style) for label, value, style in sandbox_shadow_rows({"sandbox_shadow": shadow})}
    assert rows["Ack ms p50 / p95"][0] == "45.1 / 124.8"
    assert rows["Cancel failed"] == ("1", "red")          # an order left open on the sandbox is loud
    assert rows["Rate-limited 429"] == ("1", "yellow")
    assert rows["Rejected"] == ("0", None)

    dashboard = _dashboard(monkeypatch, width=220, health={"mode": "paper", "sandbox_shadow": shadow})
    dashboard.view = 2
    screen = _screen(dashboard)
    assert "Upstox sandbox shadow" in screen and "45.1 / 124.8" in screen


def test_risk_view_judges_the_daily_limit_on_intraday_pnl_and_shows_the_delivery_book(monkeypatch) -> None:
    # MFT-162: a ₹40k delivery drop is judged by the portfolio limits, not the ₹15k daily loss limit.
    cap = 500_000_000  # ₹5M in paise
    risk = {"daily_pnl_paise": -4_150_000, "intraday_pnl_paise": -150_000, "daily_loss_limit_paise": 1_500_000,
            "flatten_pending": 1, "flatten_pending_symbols": [{"symbol": "NSE_EQ|INE1", "cause": "kill: t"}],
            "portfolio": {"locked": True, "reason": "kill switch: t", "capital_paise": cap,
                          "equity_paise": cap - 50_000_000, "peak_equity_paise": cap,
                          "day_baseline_paise": cap - 40_000_000, "max_drawdown_pct": 25.0,
                          "max_day_loss_pct": 7.0, "paced_intents": 3}}
    positions = {"positions": {"NSE_EQ|INE1": {"qty": 10, "mark_price": 100.0, "value": 1000.0, "product": "DELIVERY"},
                               "NSE_EQ|INE2": {"qty": 5, "mark_price": 50.0, "value": 250.0, "product": "INTRADAY"}}}
    dashboard = _dashboard(monkeypatch, width=220, health={"mode": "paper"}, risk=risk, positions=positions,
                           pnl={"daily_pnl_paise": -4_150_000})
    dashboard.view = 3
    screen = _screen(dashboard)
    assert "10.0% of ₹15,000" in screen          # ₹1,500 intraday loss, not the ₹41,500 total
    assert "BOOK LOCKED kill switch: t · FLATTEN PENDING 1" in screen
    assert "10.0% of 25%" in screen and "2.0% of 7%" in screen  # from the peak, from the day's open
    assert "Flatten pending" in screen and "1: INE1" in screen
    assert "Paced orders queued" in screen
    lines = screen.splitlines()
    assert "CNC" in next(line for line in lines if "INE1" in line and "+10" in line)
    assert "MIS" in next(line for line in lines if "INE2" in line and "+5" in line)
    # An engine without the split still shows the old bar, and says nothing about the book.
    old = _dashboard(monkeypatch, width=220, pnl={"daily_pnl_paise": -150_000},
                     risk={"daily_loss_limit_paise": 1_500_000})
    old.view = 3
    screen = _screen(old)
    assert "10.0% of ₹15,000" in screen and "Intraday P&L" not in screen
    assert "Delivery book" in screen and "BOOK LOCKED" not in screen


def test_research_view_shows_the_pilot_status_and_relative_stop(monkeypatch) -> None:
    ranked = [{"rank": 1, "alpha_name": "a2mom", "gates_passed": 9, "gates_total": 10,
               "recommendation": "MORE_RESEARCH", "failed_gates": ["deflated_sharpe"],
               "deflated_sharpe": {"deflated_probability": 0.941, "required_probability": 0.99722},
               "pilot": {"status": "PILOT_ELIGIBLE", "stage_eligible": "pilot",
                         "forward_holdout": "intelligence/agents/reports/x"}}]
    stops = {"a2mom": {"status": "WITHIN_LIMIT", "trailing_excess": -0.031, "stop_level": -0.125,
                       "sessions_observed": 40, "window_sessions": 252, "generated_at": "2026-10-05T20:45:00"}}
    dashboard = _dashboard(monkeypatch, width=260, ranked=ranked, relative_stops=stops)
    dashboard.view = 5
    screen = _screen(dashboard)
    assert "PILOT_ELIGIBLE (pilot)" in screen
    assert "WITHIN_LIMIT" in screen and "-3.1%" in screen and "-12.5%" in screen and "40/252" in screen


def test_relative_stops_follow_the_holdout_the_ranker_named(tmp_path, monkeypatch) -> None:
    import json

    from ops.monitoring import live_dashboard

    (tmp_path / "h").mkdir()
    (tmp_path / "h" / "relative_stop.json").write_text(json.dumps({"status": "BREACHED"}))
    monkeypatch.setattr(live_dashboard, "ROOT", tmp_path)
    ranked = [{"alpha_name": "a", "pilot": {"forward_holdout": "h"}}, {"alpha_name": "b", "pilot": {}}, "junk"]
    assert live_dashboard.relative_stops(ranked) == {"a": {"status": "BREACHED"}}
    assert live_dashboard.relative_stops(None) == {}


# ── MFT-163: desk-level readings ─────────────────────────────────────────────

def _ist(*args):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime(*args, tzinfo=ZoneInfo("Asia/Kolkata"))


def test_market_clock_follows_the_engines_cash_session() -> None:
    from ops.monitoring.desk_book import market_clock

    c = market_clock(_ist(2026, 9, 28, 9, 10), set())            # Monday pre-open match
    assert c["phase"] == "PRE-OPEN MATCH" and c["next_event"] == "open" and c["seconds_to_next"] == 300
    c = market_clock(_ist(2026, 9, 28, 15, 22), set())
    assert c["phase"] == "OPEN" and c["next_event"] == "square-off"
    c = market_clock(_ist(2026, 9, 26, 23, 0), set())             # Saturday
    assert c["phase"] == "CLOSED" and c["next_at"] == _ist(2026, 9, 28, 9, 15)
    c = market_clock(_ist(2026, 10, 1, 16, 5), {"2026-10-02"})    # Thursday after close; Friday a holiday
    assert c["phase"] == "CLOSED" and c["next_at"] == _ist(2026, 10, 5, 9, 15)


def test_token_expiry_reads_only_the_exp_and_its_status(tmp_path) -> None:
    import base64
    import json

    from ops.monitoring.desk_book import token_expiry
    from ops.monitoring.live_dashboard import LiveDashboard

    payload = base64.urlsafe_b64encode(json.dumps({"exp": 1790820000}).encode()).decode().rstrip("=")
    (tmp_path / ".env").write_text(f"OTHER=1\nexport UPSTOX_ACCESS_TOKEN='x.{payload}.sig'\n")
    assert token_expiry(tmp_path / ".env") == 1790820000
    assert token_expiry(tmp_path / "missing") is None
    now = _ist(2026, 10, 1, 10, 0)
    label, style = LiveDashboard.token_status(int(_ist(2026, 10, 1, 14, 0).timestamp()), now)
    assert "before the close" in label and "red" in style
    assert LiveDashboard.token_status(int(_ist(2026, 10, 2, 3, 30).timestamp()), now)[0].startswith("valid 17h 30m")
    assert LiveDashboard.token_status(int(_ist(2026, 10, 1, 9, 0).timestamp()), now)[0] == "EXPIRED"


def test_campaign_scoreboard_mirrors_the_validator(tmp_path) -> None:
    import json

    from ops.monitoring.desk_book import campaign_scoreboard

    clean = {"session_id": "s1", "duration_seconds": 22500, "crashed": False, "reconnect_test_passed": True,
             "token_valid_through_session": True, "risk_tests_passed": True, "pnl_reconciled": True,
             "kill_switch_us": 900, "messages": 1000, "feed_to_signal_us": 100_000, "broker_ack_samples": 3,
             "broker_ack_max_us": 80_000, "basket_replay": True, "basket_replay_clean": True}
    short = dict(clean, session_id="s2", duration_seconds=100, reconnect_test_passed=False)
    manifest = tmp_path / "m.jsonl"
    manifest.write_text(json.dumps(clean) + "\n" + json.dumps(short) + "\n{torn")
    board = campaign_scoreboard(manifest, broker_ack_limit_us=150_000)
    assert (board["recorded"], board["clean"]) == (2, 1)
    assert board["sessions"][1]["failed"] == ["full window", "reconnect drill"]
    unset = campaign_scoreboard(manifest, broker_ack_limit_us=0)  # MFT-140 limit unset: nothing passes
    assert unset["clean"] == 0 and "broker ack" in unset["sessions"][0]["failed"]
    instant = tmp_path / "instant.jsonl"  # even a 0 µs ack cannot pass an unset limit
    instant.write_text(json.dumps(dict(clean, broker_ack_max_us=0)) + "\n")
    assert campaign_scoreboard(instant, broker_ack_limit_us=0)["clean"] == 0
    assert campaign_scoreboard(tmp_path / "none.jsonl", 1)["recorded"] == 0


def test_rebalance_progress_classifies_every_leg() -> None:
    from ops.monitoring.desk_book import rebalance_progress

    basket = {"decision_date": "2026-09-30", "scope_keys": ["A", "B", "C", "D", "E"],
              "legs": [{"instrument_key": k, "target_inr": 10_000.0, "reference_close": px}
                       for k, px in (("A", 100), ("B", 100), ("C", 100), ("D", 20_000), ("E", 100), ("Z", 1))],
              "out_of_scope": [{"instrument_key": "Z"}]}
    positions = {"A": {"qty": 99, "mark_price": 101.0, "product": "DELIVERY"},
                 "OLD": {"qty": 5, "mark_price": 50.0, "product": "DELIVERY"}}
    rb = rebalance_progress(basket, positions, [{"symbol": "B"}], {"C": "MAX_ORDER_VALUE"})
    status = {r["key"]: r["status"] for r in rb["legs"]}
    assert status == {"A": "FILLED", "B": "WORKING", "C": "REJECTED MAX_ORDER_VALUE", "D": "UNAFFORDABLE", "E": "NOT STARTED"}
    assert rb["counts"] == {"FILLED": 1, "PARTIAL": 0, "WORKING": 1, "REJECTED": 1, "NOT STARTED": 1, "UNAFFORDABLE": 1}
    assert rb["target_inr"] == 50_000.0 and rb["held_inr"] == 9_999.0 and rb["exits_pending"] == ["OLD"]
    # 2026-09-28: RICOAUTO held 57 of a 345-share order cut by a restart and showed FILLED at 16% of target.
    # A leg short by mark drift (99 of 100 shares) stays FILLED; one share above a costly price's floor too.
    short = rebalance_progress({"scope_keys": ["R", "P"], "legs": [{"instrument_key": "R", "target_inr": 45_238.0},
                                                                  {"instrument_key": "P", "target_inr": 45_238.0}]},
                               {"R": {"qty": 57, "mark_price": 130.92}, "P": {"qty": 1, "mark_price": 30_525.0}}, [])
    assert {r["key"]: r["status"] for r in short["legs"]} == {"R": "PARTIAL", "P": "FILLED"}


def test_execution_quality_measures_slippage_against_the_decision_touch() -> None:
    from ops.monitoring.desk_book import concentration, execution_quality

    journal = [
        {"event": "submit", "client_order_id": 1, "side": "BUY", "price": 10_000},
        {"event": "fill", "client_order_id": 1, "fill_qty": 5, "fill_price": 10_010, "product": "DELIVERY", "side": "BUY"},
        {"event": "fill", "client_order_id": 1, "fill_qty": 5, "fill_price": 10_020, "product": "DELIVERY", "side": "BUY"},
        {"event": "submit", "client_order_id": 2, "side": "SELL", "price": 10_000},
        {"event": "fill", "client_order_id": 2, "fill_qty": 10, "fill_price": 9_990, "product": "DELIVERY", "side": "SELL"},
        {"event": "pnl_fee", "client_order_id": 1, "fee_paise": 2_000, "product": "DELIVERY"},
    ]
    q = execution_quality(journal, brokerage_rupees=20.0)
    assert q["orders"] == 2 and q["measured"] == 2
    assert abs(q["slippage_bps_worst"] - 15.0) < 1e-9          # bought 1.5 paise above a 100.00 ask
    assert abs(q["slippage_bps_wavg"] - (15.0 * 100_150 + 10.0 * 99_900) / 200_050) < 1e-9
    assert q["fees_inr"] == 20.0 and q["expected_fees_inr"] is not None
    assert execution_quality([], 20.0)["slippage_bps_wavg"] is None  # nothing measured is N/A, not 0

    c = concentration({"A": {"qty": 10, "mark_price": 300.0, "product": "DELIVERY"},
                       "B": {"qty": 10, "mark_price": 100.0, "product": "DELIVERY"},
                       "M": {"qty": 1, "mark_price": 9e9, "product": "INTRADAY"}}, 10_000.0)
    assert c["names"] == 2 and c["invested_inr"] == 4_000.0 and c["cash_inr"] == 6_000.0
    assert c["top"][0] == ("A", 0.75) and round(c["effective_names"], 2) == 1.6

    sectors = concentration({"A": {"qty": 10, "mark_price": 300.0, "product": "DELIVERY"},
                             "B": {"qty": 10, "mark_price": 100.0, "product": "DELIVERY"},
                             "C": {"qty": 10, "mark_price": 100.0, "product": "DELIVERY"}}, 5_000.0,
                            {"display_only": True, "point_in_time": False,
                             "sectors": {"A": "Financial Services", "B": "Financial Services"}})
    assert sectors["sector"] == [("Financial Services", 0.8)]
    assert sectors["sector_unmapped"] == 1 and sectors["sector_unmapped_weight"] == 0.2


def test_book_and_desk_views_render_and_alerts_can_be_acknowledged(tmp_path, monkeypatch) -> None:
    from ops.monitoring import live_dashboard

    desk = {"rebalance": {"decision_date": "2026-09-30", "counts": {"FILLED": 1, "NOT STARTED": 1},
                          "legs": [{"key": "NSE_EQ|INE1", "status": "FILLED", "target_inr": 1000.0, "qty": 9,
                                    "value_inr": 990.0, "pct_of_target": 99.0},
                                   {"key": "NSE_EQ|INE2", "status": "NOT STARTED", "target_inr": 1000.0, "qty": 0,
                                    "value_inr": None, "pct_of_target": None}],
                          "target_inr": 2000.0, "held_inr": 990.0, "exits_pending": [], "out_of_scope": 0},
            "execution_today": {"orders": 1, "notional_inr": 990.0, "slippage_bps_wavg": 3.2, "slippage_bps_worst": 3.2,
                                "fees_inr": 1.5, "fees_bps": 15.2, "expected_fees_inr": 1.5},
            "campaign": {"required": 5, "recorded": 1, "clean": 0, "broker_ack_limit_set": False, "path": "m.jsonl",
                         "sessions": [{"session_id": "s1", "clean": False, "failed": ["broker ack"]}]},
            "controls": [{"event": "api_kill_switch_triggered", "ts_wall_ns": 1, "source": "127.0.0.1", "reason": "drill"}],
            "acks": set()}
    alerts = [{"ts_ns": 1, "level": "WARN", "message": "feed stale"}]
    dashboard = _dashboard(monkeypatch, width=220, desk=desk, alerts=alerts)
    dashboard.view = 6
    screen = _screen(dashboard)
    assert "1 filled" in screen and "49.5%" in screen and "+3.2 bps" in screen and "INE2" in screen
    lines = screen.splitlines()
    assert next(i for i, x in enumerate(lines) if "NOT STARTED" in x) < next(i for i, x in enumerate(lines) if "INE1" in x)
    assert "Delivery names" in screen  # labels are not ellipsised
    assert "ALERTS 1 unacked" in screen and "MARKET" in screen and "CAMPAIGN 0/5 clean" in screen
    dashboard.view = 7
    screen = _screen(dashboard)
    assert "broker ack" in screen and "is unset (MFT-140)" in screen and "api_kill_switch_triggered" in screen
    assert "source=127.0.0.1 reason=drill" in screen and "NEW" in screen

    monkeypatch.setattr(live_dashboard, "ROOT", tmp_path)
    dashboard.handle_key("a")
    assert (tmp_path / "runtime/dashboard_alert_acks.json").exists()
    assert not dashboard.unacked_alerts() and "ALERTS none new" in _screen(dashboard)


def test_book_grid_keeps_short_values_when_a_long_one_overflows(monkeypatch) -> None:
    # 2026-09-28: in the ~78-column right pane a long "Top weights" line widened the no_wrap
    # value column past the pane; the crop removed "105", "103" and the cash figure.
    dashboard = _dashboard(monkeypatch)
    conc = {"names": 105, "unmarked": 0, "invested_inr": 4_509_561.0, "cash_inr": 490_439.0, "effective_names": 102.8,
            "top": [(f"NSE_EQ|NAME{i}", 0.0103) for i in range(5)]}
    console = Console(width=78, file=io.StringIO(), record=True)
    console.print(dashboard.render_concentration(conc))
    screen = console.export_text()
    assert "105" in screen and "103" in screen and "₹490,439" in screen


def test_trace_pings_do_not_push_events_out_of_the_log_view(tmp_path) -> None:
    # MFT-175, 2026-09-28: 165/165 rows were upstox_ws_ping TRACE; the reload and fills were gone.
    import json

    from ops.monitoring.live_dashboard import read_engine_logs

    rows = [{"event": "config_hot_reloaded", "level": "INFO", "ts_wall_ns": 1}]
    rows += [{"event": "upstox_ws_ping", "level": "TRACE", "ts_wall_ns": 2 + i} for i in range(500)]
    (tmp_path / "system.log").write_text("".join(json.dumps(r) + "\n" for r in rows))
    got = read_engine_logs(tmp_path)
    assert [r["event"] for r in got] == ["config_hot_reloaded"]
