#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, safe_float  # noqa: E402
from ops.monitoring.live_dashboard import Live, LiveDashboard  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
AGENT = "session_replay"


def _json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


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
    ns = safe_float(row.get("ts_ns"))
    if ns > 1e15:
        return ns / 1e9
    for key in ("ts_ist", "timestamp", "created_at"):
        if row.get(key):
            try:
                return datetime.fromisoformat(str(row[key]).replace("Z", "+00:00")).timestamp()
            except Exception:
                pass
    return float(idx)


class SessionReplay:
    def __init__(self, date: str, speed: float = 10.0) -> None:
        self.date = date.replace("-", "")
        self.speed = max(0.1, speed)
        self.dashboard = LiveDashboard(mode="replay")

    def load_events(self) -> list[dict[str, Any]]:
        date = self.date
        events: list[dict[str, Any]] = []
        for row in _jsonl(ROOT / "logs/latency.log"):
            events.append({"kind": "latency", "payload": row})
        for row in _jsonl(ROOT / "logs/trades.log"):
            events.append({"kind": "trade", "payload": row})
        for row in _jsonl(ROOT / "logs/alerts.log"):
            events.append({"kind": "alert", "payload": row})
        positions = _json(ROOT / f"void-systems/research/data/eod/positions_{date}.json", {})
        pnl = _json(ROOT / f"void-systems/research/data/eod/pnl_{date}.json", {})
        events.append({"kind": "positions", "payload": positions, "ts_ns": 0})
        events.append({"kind": "pnl", "payload": pnl, "ts_ns": 0})
        events.sort(key=lambda e: _event_ts(e.get("payload", e), 0))
        return events

    async def run(self, once: bool = False) -> None:
        events = self.load_events()
        if once:
            print(json.dumps({"ok": True, "events": len(events), "date": self.date}, separators=(",", ":")))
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
                    pnl = self.dashboard.fetcher.data.setdefault("pnl", {})
                    pnl["trade_count_today"] = int(pnl.get("trade_count_today", 0)) + 1
                    pnl["pnl_today_net_inr"] = safe_float(pnl.get("pnl_today_net_inr")) + safe_float(payload.get("pnl_paise")) / 100.0
                elif kind == "alert":
                    alerts = self.dashboard.fetcher.data.setdefault("alerts", [])
                    alerts.insert(0, payload)
                    del alerts[8:]
                elif kind == "positions":
                    self.dashboard.fetcher.data["positions"] = payload
                elif kind == "pnl":
                    self.dashboard.fetcher.data["pnl"] = payload
                self.dashboard.update_layout()
                live.update(self.dashboard.layout)
        log_agent(AGENT, "INFO", "session_replay_complete", date=self.date, events=len(events))


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay a past VOID SYSTEMS session in the terminal dashboard.")
    parser.add_argument("--date", required=True)
    parser.add_argument("--speed", default="10x")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    speed = safe_float(str(args.speed).lower().rstrip("x"), 10.0)
    replay = SessionReplay(args.date, speed)
    asyncio.run(replay.run(once=args.test))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
