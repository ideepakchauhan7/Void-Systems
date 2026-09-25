from __future__ import annotations

import json
from pathlib import Path

from ops.monitoring.session_replay import SessionReplay, apply_trade

# 2026-09-25 10:00 IST and 2026-09-24 10:00 IST, as wall-clock ns.
DAY = 1790310600_000_000_000
PREV_DAY = DAY - 86_400_000_000_000


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_replay_reads_the_run_dir_filters_by_date_and_orders_by_wall_clock(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    # ts_ns is the engine's monotonic clock and must not decide order or date.
    _write(logs / "trades.log", [
        {"ts_ns": 1, "ts_wall_ns": DAY + 2_000_000_000, "event": "fill"},
        {"ts_ns": 2, "ts_wall_ns": PREV_DAY, "event": "fill"},
    ])
    _write(logs / "latency.log", [{"ts_ns": 9, "ts_wall_ns": DAY + 1_000_000_000, "event": "latency_snapshot"}])

    events = SessionReplay("2026-09-25", run_dir=tmp_path).load_events()

    assert [e["kind"] for e in events] == ["latency", "trade"]


def test_apply_trade_counts_fills_and_takes_the_engines_cumulative_pnl() -> None:
    pnl: dict = {}
    for row in (
        {"event": "order_accepted"},
        {"event": "fill"},
        {"event": "pnl_update", "realized_paise": -2513, "unrealized_paise": 0},
        {"event": "fill"},
        {"event": "pnl_update", "realized_paise": -3120, "unrealized_paise": 100},
    ):
        apply_trade(pnl, row)
    assert pnl == {"trade_count_today": 2, "pnl_today_net_inr": -30.20}
