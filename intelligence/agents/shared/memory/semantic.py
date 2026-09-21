from __future__ import annotations

import json
import math
import os
import sqlite3
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import numpy as np


STORE_DIR = Path(__file__).resolve().parent / "store"
DEFAULT_DB = STORE_DIR / "embeddings.db"


class SemanticMemory:
    def __init__(self, db_path: str | Path = DEFAULT_DB, ollama_url: str = "http://localhost:11434") -> None:
        self.db_path = Path(db_path)
        self.ollama_url = ollama_url.rstrip("/")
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
                CREATE TABLE IF NOT EXISTS embeddings (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  agent TEXT NOT NULL,
                  key TEXT NOT NULL,
                  content TEXT NOT NULL,
                  embedding BLOB NOT NULL,
                  dimension INTEGER NOT NULL,
                  updated_at INTEGER NOT NULL,
                  UNIQUE(agent, key)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_agent ON embeddings(agent)")

    def store(self, agent: str, key: str, content: str) -> bool:
        embedding = self._embed_sync(content)
        if not embedding:
            return False
        vector = np.asarray(embedding, dtype=np.float32)
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO embeddings(agent, key, content, embedding, dimension, updated_at)
                VALUES (?, ?, ?, ?, ?, strftime('%s','now'))
                """,
                (agent, key, content, vector.tobytes(), int(vector.size)),
            )
        return True

    def retrieve(self, agent: str, query: str, top_k: int = 3) -> list[str]:
        query_embedding = self._embed_sync(query)
        if not query_embedding:
            return self.fallback_keyword_retrieve(agent, query, top_k)
        query_vec = np.asarray(query_embedding, dtype=np.float32)
        scored: list[tuple[float, str]] = []
        with self._conn() as conn:
            rows = conn.execute("SELECT content, embedding, dimension FROM embeddings WHERE agent=?", (agent,)).fetchall()
        for row in rows:
            vec = np.frombuffer(row["embedding"], dtype=np.float32, count=int(row["dimension"]))
            if vec.size != query_vec.size:
                continue
            scored.append((self.cosine_similarity(query_vec, vec), row["content"]))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            return self.fallback_keyword_retrieve(agent, query, top_k)
        return [content for _, content in scored[: max(0, int(top_k))]]

    @staticmethod
    def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        denom = float(np.linalg.norm(a) * np.linalg.norm(b))
        if denom <= 0:
            return 0.0
        return float(np.dot(a, b) / denom)

    def fallback_keyword_retrieve(self, agent: str, query: str, top_k: int = 3) -> list[str]:
        query_terms = self._terms(query)
        if not query_terms:
            return []
        scored: list[tuple[float, str]] = []
        with self._conn() as conn:
            rows = conn.execute("SELECT content FROM embeddings WHERE agent=?", (agent,)).fetchall()
        for row in rows:
            terms = self._terms(row["content"])
            if not terms:
                continue
            overlap = len(query_terms & terms)
            score = overlap / math.sqrt(len(terms))
            if score > 0:
                scored.append((score, row["content"]))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [content for _, content in scored[: max(0, int(top_k))]]

    def _embed_sync(self, text: str) -> list[float]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return []
        payload = json.dumps({"model": "nomic-embed-text", "prompt": text[:8000]}).encode("utf-8")
        request = urllib.request.Request(
            self.ollama_url + "/api/embeddings",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5.0) as response:
                data = json.loads(response.read().decode("utf-8", errors="replace"))
                embedding = data.get("embedding", [])
                return [float(x) for x in embedding] if isinstance(embedding, list) else []
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            return []

    @staticmethod
    def _terms(text: str) -> set[str]:
        import re

        return {w.lower() for w in re.findall(r"[A-Za-z0-9_.|%-]+", text) if len(w) > 2}
