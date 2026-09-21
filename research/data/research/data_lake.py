from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")


def _date_key(ts: datetime | None = None) -> str:
    return (ts or datetime.now(IST)).strftime("%Y%m%d")


def _json_default(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


@dataclass(frozen=True)
class LakeWriteResult:
    dataset: str
    path: Path
    rows: int
    format: str
    ts_ns: int


class DataLakeWriter:
    """Small append-friendly data lake writer.

    The writer keeps raw data immutable under date partitions and records every
    write in a SQLite catalog plus a JSONL manifest. Parquet is used when
    pandas/pyarrow are installed; otherwise the caller still gets JSONL output.
    """

    def __init__(self, root: str | Path = "research/data/lake") -> None:
        self.root = Path(root)
        self.raw_root = self.root / "raw"
        self.normalized_root = self.root / "normalized"
        self.catalog_root = self.root / "catalog"
        self.catalog_db = self.catalog_root / "catalog.sqlite"
        for path in (self.raw_root, self.normalized_root, self.catalog_root):
            path.mkdir(parents=True, exist_ok=True)
        self._init_catalog()

    def _init_catalog(self) -> None:
        with sqlite3.connect(self.catalog_db) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS lake_writes (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  dataset TEXT NOT NULL,
                  path TEXT NOT NULL,
                  rows INTEGER NOT NULL,
                  format TEXT NOT NULL,
                  ts_ns INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS dataset_watermarks (
                  dataset TEXT PRIMARY KEY,
                  last_path TEXT NOT NULL,
                  last_rows INTEGER NOT NULL,
                  updated_ns INTEGER NOT NULL
                )
                """
            )

    def write_json(self, dataset: str, payload: Any, *, name: str = "snapshot") -> LakeWriteResult:
        ts_ns = time.time_ns()
        path = self.raw_root / dataset / f"date={_date_key()}" / f"{name}.json"
        path = self._unique_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, default=_json_default) + "\n", encoding="utf-8")
        tmp.replace(path)
        rows = len(payload) if isinstance(payload, list) else 1
        result = LakeWriteResult(dataset, path, rows, "json", ts_ns)
        self._record(result)
        return result

    def write_jsonl(
        self,
        dataset: str,
        records: Iterable[dict[str, Any]],
        *,
        name: str = "part",
        normalized: bool = False,
    ) -> LakeWriteResult:
        ts_ns = time.time_ns()
        base = self.normalized_root if normalized else self.raw_root
        path = base / dataset / f"date={_date_key()}" / f"{name}.jsonl"
        path = self._unique_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        rows = 0
        with tmp.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, separators=(",", ":"), default=_json_default) + "\n")
                rows += 1
        tmp.replace(path)
        result = LakeWriteResult(dataset, path, rows, "jsonl", ts_ns)
        self._record(result)
        return result

    def write_parquet_or_jsonl(
        self,
        dataset: str,
        records: list[dict[str, Any]],
        *,
        name: str = "part",
    ) -> LakeWriteResult:
        if not records:
            return self.write_jsonl(dataset, [], name=name, normalized=True)
        try:
            import pandas as pd

            path = self.normalized_root / dataset / f"date={_date_key()}" / f"{name}.parquet"
            path = self._unique_path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            frame = pd.DataFrame.from_records(records)
            frame.to_parquet(path, index=False)
            result = LakeWriteResult(dataset, path, len(records), "parquet", time.time_ns())
            self._record(result)
            return result
        except Exception:
            return self.write_jsonl(dataset, records, name=name, normalized=True)

    def _record(self, result: LakeWriteResult) -> None:
        manifest = self.catalog_root / "manifest.jsonl"
        entry = {
            "ts_ns": result.ts_ns,
            "dataset": result.dataset,
            "path": str(result.path),
            "rows": result.rows,
            "format": result.format,
        }
        with manifest.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
        with sqlite3.connect(self.catalog_db) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                "INSERT INTO lake_writes(dataset,path,rows,format,ts_ns) VALUES (?,?,?,?,?)",
                (result.dataset, str(result.path), result.rows, result.format, result.ts_ns),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO dataset_watermarks(dataset,last_path,last_rows,updated_ns)
                VALUES (?,?,?,?)
                """,
                (result.dataset, str(result.path), result.rows, result.ts_ns),
            )

    def _unique_path(self, path: Path) -> Path:
        if not path.exists():
            return path
        stamp = datetime.now(IST).strftime("%H%M%S")
        candidate = path.with_name(f"{path.stem}_{stamp}{path.suffix}")
        if not candidate.exists():
            return candidate
        return path.with_name(f"{path.stem}_{stamp}_{time.time_ns()}{path.suffix}")
