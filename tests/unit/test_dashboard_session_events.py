"""Offline regression for MFT-175: the session's engine events remain visible."""
import io
import json
import time

from rich.console import Console


def test_session_events_survive_info_flood_and_fit_the_status_panel(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_TEST_MODE", "true")
    monkeypatch.setenv("INTERNAL_API_URL", "http://127.0.0.1:9")
    from ops.monitoring.live_dashboard import LiveDashboard, engine_config

    run_dir = tmp_path / "basket_replay"
    logs = run_dir / "logs"
    logs.mkdir(parents=True)
    cfg = run_dir / "config.json"
    cfg.write_text('{"log_dir":"logs"}')
    now = time.time_ns()
    rows = [
        {"ts_wall_ns": now - 2_000_000_000, "ts_ns": 123, "level": "WARN", "event": "trading_paused",
         "reason": "max fills per minute", "fills_last_minute": 121},
        {"ts_wall_ns": now - 1_000_000_000, "ts_ns": 124, "level": "ERROR", "event": "feed_failure",
         "access_token": "test-secret"},
    ]
    rows += [{"ts_wall_ns": now + i, "level": "INFO", "event": "routine"} for i in range(200)]
    (logs / "system.log").write_text("\n".join(json.dumps(r) for r in rows))
    dashboard = LiveDashboard()
    dashboard.console = Console(width=150, height=45, file=io.StringIO())
    dashboard.fetcher.data = {
        "engine_config": engine_config({"cwd": str(run_dir), "config": str(cfg)}),
        "health": {"mode": "paper", "paused": True},
        "alerts": [{"ts_ns": now - 90 * 3600 * 10**9, "level": "INFO", "message": "old agent reconciliation"}],
    }
    monkeypatch.setattr(dashboard.fetcher, "_every", lambda key, seconds: key == "logs")
    dashboard.fetcher.refresh_sync()
    assert dashboard.fetcher.data["log_dir"] == str(logs)
    dashboard.update_layout()
    dashboard.console.print(dashboard.layout)
    screen = dashboard.console.file.getvalue()
    assert "engine WARN/ERROR 1/1" in screen
    assert "trading_paused reason=max fills per minute fills_last_minute=121" in screen
    assert "feed_failure access_token=<redacted>" in screen
    assert "test-secret" not in screen
    assert "90.0h ago" in screen and "engine/system" in screen
    # The engine's ts_ns is monotonic, so only ts_wall_ns can give the correct age.
    assert "2s ago WARN" in screen and "1s ago ERROR" in screen
    assert screen.index("trading_paused") < screen.index("feed_failure") < screen.index("old agent")
    assert "? help" in screen.splitlines()[-1]
    assert len(screen.splitlines()) == 45
    assert all(len(line) <= 150 for line in screen.splitlines())

    # A new active session must not inherit warnings or pause reasons from the old one.
    other_logs = tmp_path / "new_session" / "logs"
    other_logs.mkdir(parents=True)
    dashboard.fetcher.data["engine_config"] = {"log_dir": str(other_logs)}
    dashboard.fetcher.refresh_sync()
    console = Console(width=150, file=io.StringIO())
    console.print(dashboard.render_status())
    clean = console.file.getvalue()
    assert "engine WARN/ERROR 0/0" in clean
    assert "PAUSED: reason unavailable in session log tail" in clean
    assert "max fills" not in clean and "feed_failure" not in clean


def test_footer_is_one_line_at_supported_widths():
    from ops.monitoring.live_dashboard import LiveDashboard

    for width in (100, 150, 220):
        console = Console(width=width, file=io.StringIO())
        console.print(LiveDashboard.render_footer())
        lines = console.file.getvalue().splitlines()
        assert len(lines) == 1 and len(lines[0]) <= width
        assert "READ-ONLY" in lines[0] and "disabled" in lines[0]
        if width >= 150:
            assert "? help" in lines[0]
