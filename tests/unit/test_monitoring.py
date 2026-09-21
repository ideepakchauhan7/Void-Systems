from __future__ import annotations

import asyncio
import os


def test_dashboard_renders_without_data() -> None:
    os.environ["AGENT_TEST_MODE"] = "true"
    from ops.monitoring.live_dashboard import LiveDashboard, layout_child_names

    dashboard = LiveDashboard(mode="paper")
    dashboard.update_layout()
    assert set(layout_child_names(dashboard.layout)) >= {"header", "top_row", "positions", "mid_row", "agents", "alerts", "footer"}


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


def test_kill_switch_requires_double_confirm() -> None:
    from ops.monitoring.live_dashboard import LiveDashboard

    dashboard = LiveDashboard(mode="paper")
    assert not dashboard.confirm_kill_switch("Y")
    assert not dashboard.kill_switch_confirmed
    assert dashboard.confirm_kill_switch("KILL")
    assert dashboard.kill_switch_confirmed


def test_dashboard_hft_latency_tracker() -> None:
    from ops.monitoring.live_dashboard import LiveDashboard

    dashboard = LiveDashboard(mode="paper")
    data = {
        "latency": {"feed_to_signal_p50_us": 8, "feed_to_signal_p95_us": 12},
        "health": {
            "ok": True,
            "tick_count_per_minute": 1000,
            "latency": {
                "signal": {"p50_us": 1, "p95_us": 2, "p99_us": 3},
                "risk": {"p50_us": 1, "p95_us": 2, "p99_us": 4},
                "gateway": {"p50_us": 5, "p95_us": 8, "p99_us": 10},
                "fill": {"p50_us": 6, "p95_us": 9, "p99_us": 11},
                "end_to_end": {"p50_us": 20, "p95_us": 30, "p99_us": 40},
            },
        },
        "risk": {"orders": 7, "fills": 5, "cancels": 1, "rejects": 1, "book_gaps": 2, "stale_feed_events": 3},
    }
    merged = dashboard.dashboard_latency(data)
    assert merged["risk_p99_us"] == 4
    assert merged["fill_p99_us"] == 11
    assert merged["hft_orders"] == 7
    compact = str(dashboard.render_latency(merged))
    assert "Risk check" in compact
    assert "ORD/FILL/REJ" in compact
    dashboard.show_latency_detail = True
    detail = str(dashboard.render_latency(merged))
    assert "p50" in detail
    assert "End-to-end" in detail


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
