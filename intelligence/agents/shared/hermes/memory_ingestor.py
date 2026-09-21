from __future__ import annotations

import asyncio
import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from agents.shared.internal_api_client import InternalAPIClient


SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"(?i)(access[_-]?token[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(refresh[_-]?token[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(api[_-]?key[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(api[_-]?secret[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(secret[_-]?key[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(password[\"'\s:=]+)[^\s,\"']{6,}"),
    re.compile(r"(?i)(telegram[_-]?bot[_-]?token[\"'\s:=]+)[A-Za-z0-9:_-]{8,}"),
    re.compile(r"(?i)(smtp[_-]?password[\"'\s:=]+)[^\s,\"']{6,}"),
]

SENSITIVE_KEYS = {
    "authorization",
    "access_token",
    "refresh_token",
    "token",
    "api_key",
    "api_secret",
    "secret",
    "secret_key",
    "password",
    "smtp_password",
    "telegram_bot_token",
    "bot_token",
}


class HermesMemoryIngestor:
    """Collects redacted operational context for orchestrator-level learning."""

    def __init__(self, repo_root: str | Path = ".", api: InternalAPIClient | None = None) -> None:
        self.repo_root = Path(repo_root)
        self.api = api or InternalAPIClient()

    async def collect(
        self,
        max_lines: int = 400,
        include_internal_snapshot: bool = True,
    ) -> dict[str, Any]:
        max_lines = max(20, int(max_lines))
        log_entries = self._collect_jsonl_dir(self.repo_root / "agents" / "logs", max_lines=max_lines)
        episodic_entries = self._collect_jsonl_file(
            self.repo_root / "agents" / "shared" / "memory" / "store" / "event_log.jsonl",
            max_lines=max_lines // 2,
        )
        reports = self._collect_text_dir(self.repo_root / "agents" / "reports", max_files=20)
        proposals = self._collect_text_dir(self.repo_root / "agents" / "proposals", max_files=20)
        snapshot = await self._collect_internal_snapshot() if include_internal_snapshot else {}
        entries = log_entries + episodic_entries
        return {
            "ts_ns": time.time_ns(),
            "source_counts": {
                "log_entries": len(log_entries),
                "episodic_entries": len(episodic_entries),
                "reports": len(reports),
                "proposals": len(proposals),
            },
            "agent_counts": dict(Counter(str(row.get("agent", "unknown")) for row in entries)),
            "levels": dict(Counter(str(row.get("level", row.get("event_type", "INFO"))) for row in entries)),
            "recent_errors": self._recent_errors(entries, limit=20),
            "recent_events": entries[-80:],
            "reports": reports,
            "proposals": proposals,
            "internal_snapshot": snapshot,
            "evidence_paths": self._evidence_paths(log_entries, episodic_entries, reports, proposals),
        }

    def _collect_jsonl_dir(self, path: Path, max_lines: int) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        files = sorted(path.glob("*.jsonl"), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
        rows: list[dict[str, Any]] = []
        per_file = max(5, max_lines // max(1, min(len(files), 20)))
        for file_path in files[:40]:
            rows.extend(self._collect_jsonl_file(file_path, per_file))
            if len(rows) >= max_lines:
                break
        return rows[-max_lines:]

    def _collect_jsonl_file(self, path: Path, max_lines: int) -> list[dict[str, Any]]:
        if not path.exists() or not path.is_file():
            return []
        rows: list[dict[str, Any]] = []
        for line in self._tail_lines(path, max_lines):
            cleaned = self.redact_text(line)
            try:
                obj = json.loads(cleaned)
                if isinstance(obj, dict):
                    obj["_source"] = str(path)
                    rows.append(self._redact_obj(obj))
            except Exception:
                rows.append({"_source": str(path), "malformed": True, "line": cleaned[:500]})
        return rows

    def _collect_text_dir(self, path: Path, max_files: int) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        allowed = {".json", ".md", ".txt", ".csv"}
        files = [
            p for p in path.rglob("*")
            if p.is_file() and p.suffix.lower() in allowed and "hermes_skills" not in p.parts
        ]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        docs: list[dict[str, Any]] = []
        for file_path in files[:max_files]:
            try:
                text = file_path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            docs.append({
                "path": str(file_path),
                "size": file_path.stat().st_size,
                "preview": self.redact_text(text[:2500]),
            })
        return docs

    async def _collect_internal_snapshot(self) -> dict[str, Any]:
        async def safe_call(name: str, coro: Any) -> tuple[str, Any]:
            try:
                return name, await asyncio.wait_for(coro, timeout=2.5)
            except Exception as exc:
                return name, {"error": str(exc)[:160]}

        results = await asyncio.gather(
            safe_call("health", self.api.get_health()),
            safe_call("positions", self.api.get_positions()),
            safe_call("pnl", self.api.get_pnl()),
            safe_call("risk", self.api.get_risk_metrics()),
            return_exceptions=False,
        )
        return self._redact_obj({name: value for name, value in results})

    def _recent_errors(self, rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        out = []
        for row in reversed(rows):
            text = json.dumps(row, ensure_ascii=False)
            if re.search(r"error|fail|critical|breach|blocked", text, re.I):
                out.append(row)
            if len(out) >= limit:
                break
        return list(reversed(out))

    def _evidence_paths(
        self,
        log_entries: list[dict[str, Any]],
        episodic_entries: list[dict[str, Any]],
        reports: list[dict[str, Any]],
        proposals: list[dict[str, Any]],
    ) -> list[str]:
        paths = {
            str(row.get("_source"))
            for row in log_entries + episodic_entries
            if row.get("_source")
        }
        paths.update(str(row["path"]) for row in reports[:5] + proposals[:5] if row.get("path"))
        return sorted(paths)[:40]

    @staticmethod
    def _tail_lines(path: Path, n: int) -> list[str]:
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            return []
        return lines[-max(1, int(n)):]

    @classmethod
    def redact_text(cls, text: str) -> str:
        redacted = str(text)
        for pattern in SECRET_PATTERNS:
            redacted = pattern.sub(lambda m: m.group(1) + "[REDACTED]", redacted)
        return redacted

    @classmethod
    def _redact_obj(cls, value: Any) -> Any:
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for key, item in value.items():
                if str(key).lower() in SENSITIVE_KEYS:
                    out[key] = "[REDACTED]"
                else:
                    out[key] = cls._redact_obj(item)
            return out
        if isinstance(value, list):
            return [cls._redact_obj(item) for item in value[:200]]
        if isinstance(value, str):
            return cls.redact_text(value)
        return value
