#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "intelligence"))

from agents.shared.firm_management import log_agent, safe_float  # noqa: E402
from infrastructure.ops.reconciliation.monitoring.live_dashboard import Live, LiveDashboard  # noqa: E402


ROOT = Path(__file__).resolve().parents[3]
AGENT = "session_replay"
IST = ZoneInfo("Asia/Kolkata")


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
        except Exception:
            continue
    return out


def _event_ts(row: dict[str, Any], idx: int) -> float:
    # Engine logs carry ts_ns on the MONOTONIC clock (~1e12); only ts_wall_ns is a date.
    for key in ("ts_wall_ns", "ts_ns"):
        ns = safe_float(row.get(key))
        if ns > 1e15:
            return ns / 1e9
    for key in ("ts_ist", "timestamp", "created_at"):
        if row.get(key):
            try:
                return datetime.fromisoformat(str(row[key]).replace("Z", "+00:00")).timestamp()
            except Exception:
                pass
    return float(idx)


def apply_trade(pnl: dict[str, Any], row: dict[str, Any]) -> None:
    """Engine trades.log: count fills; pnl_update carries the cumulative figure."""
    event = row.get("event")
    if event == "fill":
        pnl["trade_count_today"] = int(pnl.get("trade_count_today", 0)) + 1
    elif event == "pnl_update":
        paise = safe_float(row.get("realized_paise")) + safe_float(row.get("unrealized_paise"))
        pnl["pnl_today_net_inr"] = paise / 100.0


class SessionReplay:
    def __init__(self, date: str, speed: float = 10.0, run_dir: Path | None = None) -> None:
        self.date = date.replace("-", "")
        self.speed = max(0.1, speed)
        self.log_dir = self._resolve_log_dir(run_dir)
        self.dashboard = LiveDashboard(mode="replay")

    def _resolve_log_dir(self, run_dir: Path | None) -> Path:
        """An isolated session writes to its own run dir, not the shared logs/."""
        if run_dir is not None:
            return Path(run_dir) / "logs"
        runs = sorted((ROOT / "runtime/paper_smoke_session").glob(f"{self.date}_*/logs"))
        return runs[-1] if runs else ROOT / "logs"

    def _on_date(self, row: dict[str, Any]) -> bool:
        ts = _event_ts(row, 0)
        return ts > 1e6 and datetime.fromtimestamp(ts, IST).strftime("%Y%m%d") == self.date

    def load_events(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for kind, name in (("latency", "latency.log"), ("trade", "trades.log"), ("alert", "alerts.log")):
            for row in _jsonl(self.log_dir / name):
                if self._on_date(row):
                    events.append({"kind": kind, "payload": row})
        events.sort(key=lambda e: _event_ts(e["payload"], 0))
        return events

    async def run(self, once: bool = False) -> None:
        events = self.load_events()
        if once:
            print(json.dumps({"ok": True, "events": len(events), "date": self.date, "log_dir": str(self.log_dir)}, separators=(",", ":")))
            return
        last_ts: float | None = None
        with Live(self.dashboard.layout, refresh_per_second=1, screen=True) as live:
            for event in events:
                payload = event["payload"]
                ts = _event_ts(payload, 0)
                if last_ts is not None and ts > last_ts:
                    await asyncio.sleep(min(2.0, (ts - last_ts) / self.speed))
                last_ts = ts
                kind = event["kind"]
                if kind == "latency":
                    self.dashboard.fetcher.data["latency"] = payload
                elif kind == "trade":
                    apply_trade(self.dashboard.fetcher.data.setdefault("pnl", {}), payload)
                elif kind == "alert":
                    alerts = self.dashboard.fetcher.data.setdefault("alerts", [])
                    alerts.insert(0, payload)
                    del alerts[8:]
                self.dashboard.update_layout()
                live.update(self.dashboard.layout)
        log_agent(AGENT, "INFO", "session_replay_complete", date=self.date, events=len(events))


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay a past VOID SYSTEMS session in the terminal dashboard.")
    parser.add_argument("--date", required=True)
    parser.add_argument("--speed", default="10x")
    parser.add_argument("--run-dir", type=Path, help="session run dir (default: latest runtime/paper_smoke_session/<date>_*)")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    speed = safe_float(str(args.speed).lower().rstrip("x"), 10.0)
    replay = SessionReplay(args.date, speed, args.run_dir)
    asyncio.run(replay.run(once=args.test))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
