from __future__ import annotations

import asyncio
import json
import os
import statistics
from pathlib import Path
from typing import Any, Awaitable, Callable


class LogParser:
    def __init__(self, log_dir: str | Path = "logs") -> None:
        self.log_dir = Path(log_dir)

    def tail(self, filepath: str | Path, n_lines: int = 100) -> list[dict[str, Any]]:
        path = Path(filepath)
        if not path.is_absolute():
            path = self.log_dir / path if not str(path).startswith("logs/") else path
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[-n_lines:]
        out: list[dict[str, Any]] = []
        for line in lines:
            try:
                value = json.loads(line)
                if isinstance(value, dict):
                    out.append(value)
            except Exception:
                continue
        return out

    def get_trades_today(self) -> list[dict[str, Any]]:
        return [row for row in self.tail("trades.log", 5000) if row.get("event") in {"fill", "order_accepted"}]

    def get_errors_today(self) -> list[dict[str, Any]]:
        rows = self.tail("errors.log", 5000) + self.tail("agents.jsonl", 5000)
        return [row for row in rows if str(row.get("level", "")).upper() in {"ERROR", "CRITICAL"}]

    def get_risk_events_today(self) -> list[dict[str, Any]]:
        rows = self.tail("risk.log", 5000) + self.tail("agents.jsonl", 5000)
        return [row for row in rows if "risk" in str(row.get("message", "")).lower()]

    def get_latency_stats(self) -> dict[str, float]:
        rows = self.tail("latency.log", 10000)
        values: list[float] = []
        for row in rows:
            for key in ("latency_ms", "latency_us", "order_round_trip_ms", "gateway_us"):
                if key in row:
                    try:
                        value = float(row[key])
                        if key.endswith("_us"):
                            value /= 1000.0
                        values.append(value)
                    except Exception:
                        continue
        if not values:
            return {"p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0}
        values.sort()
        def pct(p: float) -> float:
            idx = min(len(values) - 1, max(0, int((len(values) - 1) * p)))
            return values[idx]
        return {"p50_ms": pct(0.50), "p95_ms": pct(0.95), "p99_ms": pct(0.99), "mean_ms": statistics.fmean(values)}

    async def watch(self, filepath: str | Path, callback: Callable[[dict[str, Any]], Awaitable[None] | None]) -> None:
        path = Path(filepath)
        if not path.is_absolute():
            path = self.log_dir / path
        offset = path.stat().st_size if path.exists() else 0
        while True:
            if path.exists():
                with path.open("r", encoding="utf-8", errors="ignore") as f:
                    f.seek(offset)
                    for line in f:
                        offset = f.tell()
                        try:
                            row = json.loads(line)
                        except Exception:
                            continue
                        result = callback(row)
                        if asyncio.iscoroutine(result):
                            await result
            await asyncio.sleep(1)
