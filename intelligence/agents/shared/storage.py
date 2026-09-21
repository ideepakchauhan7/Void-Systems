from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any


class SQLiteStore:
    def __init__(self, path: str | Path = "void-systems/intelligence/agents/agents.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self) -> None:
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS metrics "
                "(agent TEXT NOT NULL, metric TEXT NOT NULL, ts_ns INTEGER NOT NULL, value REAL, data TEXT)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS kv "
                "(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_ns INTEGER NOT NULL)"
            )

    def insert_metric(self, agent: str, metric: str, value: float | None = None, data: dict[str, Any] | None = None) -> None:
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "INSERT INTO metrics(agent, metric, ts_ns, value, data) VALUES (?, ?, ?, ?, ?)",
                (agent, metric, time.time_ns(), value, json.dumps(data or {}, separators=(",", ":"))),
            )

    def set_json(self, key: str, value: Any) -> None:
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO kv(key, value, updated_ns) VALUES (?, ?, ?)",
                (key, json.dumps(value), time.time_ns()),
            )

    def get_json(self, key: str, default: Any = None) -> Any:
        with sqlite3.connect(self.path) as conn:
            row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row[0])
        except Exception:
            return default

