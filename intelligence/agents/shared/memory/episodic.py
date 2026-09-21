from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")
STORE_DIR = Path(__file__).resolve().parent / "store"
EVENT_LOG = STORE_DIR / "event_log.jsonl"
MAX_BYTES = 50 * 1024 * 1024


class EpisodicMemory:
    def __init__(self, path: str | Path = EVENT_LOG) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=True)

    @staticmethod
    def _now() -> str:
        return datetime.now(IST).isoformat()

    def log(
        self,
        agent: str,
        event_type: str,
        summary: str,
        context: dict[str, Any] | None = None,
        outcome: str = "PENDING",
    ) -> str:
        self._rotate_if_needed()
        timestamp = self._now()
        record = {
            "timestamp": timestamp,
            "agent": agent,
            "event_type": event_type,
            "summary": str(summary)[:1000],
            "context": self._safe_context(context or {}),
            "outcome": outcome,
            "outcome_updated_at": None,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n")
        return timestamp

    def update_outcome(self, timestamp: str, agent: str, outcome: str) -> bool:
        rows = self._read_all()
        changed = False
        for row in rows:
            if row.get("timestamp") == timestamp and row.get("agent") == agent:
                row["outcome"] = outcome
                row["outcome_updated_at"] = self._now()
                changed = True
                break
        if changed:
            self._write_all(rows)
        return changed

    def get_recent(self, agent: str, n: int = 10) -> list[dict[str, Any]]:
        rows = [row for row in self._read_all(reverse=True) if row.get("agent") == agent]
        return rows[: max(0, int(n))]

    def get_by_type(self, agent: str, event_type: str, n: int = 5) -> list[dict[str, Any]]:
        rows = [
            row for row in self._read_all(reverse=True)
            if row.get("agent") == agent and row.get("event_type") == event_type
        ]
        return rows[: max(0, int(n))]

    def get_similar_events(self, agent: str, summary_keywords: str, n: int = 3) -> list[dict[str, Any]]:
        query = self._keywords(summary_keywords)
        scored: list[tuple[int, dict[str, Any]]] = []
        for row in self._read_all(reverse=True):
            if row.get("agent") != agent:
                continue
            overlap = len(query & self._keywords(str(row.get("summary", ""))))
            if overlap:
                scored.append((overlap, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [row for _, row in scored[: max(0, int(n))]]

    def summarize_recent(self, agent: str, hours: int = 24) -> str:
        cutoff = datetime.now(IST) - timedelta(hours=max(1, int(hours)))
        rows = []
        for row in self._read_all(reverse=True):
            if row.get("agent") != agent:
                continue
            try:
                ts = datetime.fromisoformat(str(row.get("timestamp")))
            except Exception:
                continue
            if ts >= cutoff:
                rows.append(row)
        if not rows:
            return "Recent memory: no significant events."
        counts: dict[str, int] = {}
        outcomes: dict[str, int] = {}
        for row in rows:
            counts[str(row.get("event_type", "EVENT"))] = counts.get(str(row.get("event_type", "EVENT")), 0) + 1
            outcomes[str(row.get("outcome", "PENDING"))] = outcomes.get(str(row.get("outcome", "PENDING")), 0) + 1
        top = ", ".join(f"{k}:{v}" for k, v in sorted(counts.items())[:5])
        outcome_text = ", ".join(f"{k}:{v}" for k, v in sorted(outcomes.items())[:5])
        return f"Recent memory: {len(rows)} events in {hours}h ({top}); outcomes {outcome_text}."

    def _read_all(self, reverse: bool = False) -> list[dict[str, Any]]:
        try:
            lines = self.path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except FileNotFoundError:
            return []
        if reverse:
            lines = list(reversed(lines))
        rows = []
        for line in lines:
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    rows.append(obj)
            except Exception:
                continue
        return rows

    def _write_all(self, rows: list[dict[str, Any]]) -> None:
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n")
        tmp.replace(self.path)

    def _rotate_if_needed(self) -> None:
        if self.path.exists() and self.path.stat().st_size >= MAX_BYTES:
            rotated = self.path.with_name(f"event_log.{time.strftime('%Y%m%dT%H%M%S')}.jsonl")
            shutil.move(str(self.path), rotated)
            self.path.touch()

    @staticmethod
    def _safe_context(context: dict[str, Any]) -> dict[str, Any]:
        encoded = json.dumps(context, ensure_ascii=False)
        if len(encoded) <= 2000:
            return context
        return {"summary": encoded[:1000] + encoded[-500:], "truncated": True}

    @staticmethod
    def _keywords(text: str) -> set[str]:
        return {w.lower() for w in re.findall(r"[A-Za-z0-9_.|%-]+", text) if len(w) > 2}
