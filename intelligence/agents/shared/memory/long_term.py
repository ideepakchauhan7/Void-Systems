from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")
STORE_DIR = Path(__file__).resolve().parent / "store"
DEFAULT_DB = STORE_DIR / "agent_memory.sqlite"


class LongTermMemory:
    def __init__(self, db_path: str | Path = DEFAULT_DB, max_rows: int = 1000) -> None:
        self.db_path = Path(db_path)
        self.max_rows = max(100, int(max_rows))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  agent TEXT NOT NULL,
                  category TEXT NOT NULL,
                  key TEXT NOT NULL,
                  value TEXT NOT NULL,
                  importance INTEGER DEFAULT 1,
                  access_count INTEGER DEFAULT 0,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  expires_at TEXT,
                  UNIQUE(agent, category, key)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memory_stats (
                  agent TEXT PRIMARY KEY,
                  total_reads INTEGER DEFAULT 0,
                  total_writes INTEGER DEFAULT 0,
                  last_cleanup TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_agent_key ON memories(agent, key)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_agent_category ON memories(agent, category)")

    @staticmethod
    def _now() -> str:
        return datetime.now(IST).isoformat()

    @staticmethod
    def _encode(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _decode(value: str) -> Any:
        try:
            return json.loads(value)
        except Exception:
            return value

    def _ensure_stats(self, conn: sqlite3.Connection, agent: str) -> None:
        conn.execute("INSERT OR IGNORE INTO memory_stats(agent) VALUES (?)", (agent,))

    def _bump_stat(self, conn: sqlite3.Connection, agent: str, column: str, amount: int = 1) -> None:
        self._ensure_stats(conn, agent)
        conn.execute(f"UPDATE memory_stats SET {column}={column}+? WHERE agent=?", (amount, agent))

    def write(
        self,
        agent: str,
        category: str,
        key: str,
        value: Any,
        importance: int = 1,
        expires_days: int | None = None,
    ) -> bool:
        now = self._now()
        expires_at = (datetime.now(IST) + timedelta(days=expires_days)).isoformat() if expires_days else None
        with self._conn() as conn:
            self._ensure_stats(conn, agent)
            existing = conn.execute(
                "SELECT created_at FROM memories WHERE agent=? AND category=? AND key=?",
                (agent, category, key),
            ).fetchone()
            created_at = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT OR REPLACE INTO memories
                (agent, category, key, value, importance, access_count, created_at, updated_at, expires_at)
                VALUES (?, ?, ?, ?, ?, COALESCE((SELECT access_count FROM memories WHERE agent=? AND category=? AND key=?), 0), ?, ?, ?)
                """,
                (
                    agent,
                    category,
                    key,
                    self._encode(value),
                    int(importance),
                    agent,
                    category,
                    key,
                    created_at,
                    now,
                    expires_at,
                ),
            )
            self._bump_stat(conn, agent, "total_writes")
            self._enforce_limit(conn, agent)
        return True

    def read(self, agent: str, key: str) -> Any:
        now = self._now()
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT id, value, expires_at FROM memories
                WHERE agent=? AND key=? AND (expires_at IS NULL OR expires_at > ?)
                ORDER BY importance DESC, access_count DESC, updated_at DESC LIMIT 1
                """,
                (agent, key, now),
            ).fetchone()
            self._bump_stat(conn, agent, "total_reads")
            if not row:
                return None
            conn.execute("UPDATE memories SET access_count=access_count+1 WHERE id=?", (row["id"],))
            return self._decode(row["value"])

    def read_category(self, agent: str, category: str, limit: int = 5) -> list[Any]:
        rows = self._read_rows(agent, "category", category, limit)
        return [self._decode(row["value"]) for row in rows]

    def read_all_agent(self, agent: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._read_rows(agent, None, None, limit)
        return [
            {
                "category": row["category"],
                "key": row["key"],
                "value": self._decode(row["value"]),
                "importance": row["importance"],
                "access_count": row["access_count"],
            }
            for row in rows
        ]

    def _read_rows(self, agent: str, field: str | None, value: str | None, limit: int) -> list[sqlite3.Row]:
        now = self._now()
        clause = "agent=? AND (expires_at IS NULL OR expires_at > ?)"
        params: list[Any] = [agent, now]
        if field == "category":
            clause += " AND category=?"
            params.append(value)
        with self._conn() as conn:
            self._bump_stat(conn, agent, "total_reads")
            rows = conn.execute(
                f"""
                SELECT * FROM memories WHERE {clause}
                ORDER BY importance DESC, access_count DESC, updated_at DESC LIMIT ?
                """,
                (*params, int(limit)),
            ).fetchall()
            if rows:
                conn.executemany("UPDATE memories SET access_count=access_count+1 WHERE id=?", [(r["id"],) for r in rows])
            return rows

    def delete_expired(self) -> int:
        now = self._now()
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM memories WHERE expires_at IS NOT NULL AND expires_at <= ?", (now,))
            conn.execute("UPDATE memory_stats SET last_cleanup=?", (now,))
            return int(cur.rowcount or 0)

    def get_stats(self, agent: str) -> dict[str, Any]:
        with self._conn() as conn:
            self._ensure_stats(conn, agent)
            stats = conn.execute("SELECT * FROM memory_stats WHERE agent=?", (agent,)).fetchone()
            count = conn.execute(
                "SELECT COUNT(*) AS n FROM memories WHERE agent=? AND (expires_at IS NULL OR expires_at > ?)",
                (agent, self._now()),
            ).fetchone()["n"]
            data = dict(stats) if stats else {}
            data["active_memories"] = count
            return data

    def _enforce_limit(self, conn: sqlite3.Connection, agent: str) -> None:
        count = conn.execute("SELECT COUNT(*) AS n FROM memories WHERE agent=?", (agent,)).fetchone()["n"]
        if count <= self.max_rows:
            return
        overflow = count - self.max_rows
        conn.execute(
            """
            DELETE FROM memories WHERE id IN (
              SELECT id FROM memories WHERE agent=?
              ORDER BY importance ASC, access_count ASC, updated_at ASC LIMIT ?
            )
            """,
            (agent, overflow),
        )
