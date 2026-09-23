from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from agents.shared.hermes.memory_ingestor import HermesMemoryIngestor
from agents.shared.hermes.skill_registry import HermesSkillRegistry
from agents.shared.memory.long_term import LongTermMemory
from agents.shared.storage import SQLiteStore


class HermesReviewReport:
    """Builds a safe Hermes/OpenClaw review dashboard as Markdown + JSON."""

    def __init__(
        self,
        repo_root: str | Path = ".",
        store: SQLiteStore | None = None,
        memory: LongTermMemory | None = None,
        registry: HermesSkillRegistry | None = None,
    ) -> None:
        self.repo_root = Path(repo_root)
        self.store = store or SQLiteStore(self.repo_root / "intelligence" / "agents" / "agents.db")
        self.memory = memory or LongTermMemory()
        self.registry = registry or HermesSkillRegistry(self.repo_root / "intelligence" / "agents" / "proposals" / "hermes_skills")

    def generate(self, persist_review_memory: bool = True) -> dict[str, Any]:
        latest = self._latest_hermes_summary()
        skills = self.registry.list_skills(limit=50)
        reviews = self._read_openclaw_reviews(limit=50)
        patterns = self._recurring_patterns()
        memory_stats = self.memory.get_stats("orchestrator")
        remembered_reviews = []
        if persist_review_memory:
            remembered_reviews = self._remember_review_outcomes(reviews)
        report = {
            "ts_ns": time.time_ns(),
            "latest_hermes_summary": latest,
            "memory_stats": memory_stats,
            "proposed_skills": skills,
            "openclaw_reviews": reviews,
            "review_decisions": dict(Counter(str(row.get("decision", "UNKNOWN")) for row in reviews)),
            "recurring_patterns": patterns,
            "remembered_reviews": remembered_reviews,
            "safety": {
                "review_only": True,
                "trading_mutation": False,
                "config_mutation": False,
                "kill_switch_access": False,
            },
        }
        paths = self._write_report(report)
        report["paths"] = paths
        self.store.set_json("hermes_latest_review_report", {
            "ts_ns": report["ts_ns"],
            "markdown_path": paths["markdown_path"],
            "json_path": paths["json_path"],
            "skill_count": len(skills),
            "review_count": len(reviews),
            "top_agents": patterns.get("top_agents", {}),
        })
        return report

    def latest_report(self) -> dict[str, Any]:
        latest = self.store.get_json("hermes_latest_review_report", {})
        if isinstance(latest, dict) and latest:
            return latest
        path = self._latest_file(self.repo_root / "intelligence" / "agents" / "reports" / "hermes", "hermes_review_*.json")
        if path:
            return self._read_json(path, {})
        return {}

    def _latest_hermes_summary(self) -> dict[str, Any]:
        latest = self.store.get_json("hermes_latest_summary", {})
        return latest if isinstance(latest, dict) else {}

    def _read_openclaw_reviews(self, limit: int) -> list[dict[str, Any]]:
        root = self.repo_root / "intelligence" / "openclaw" / "reviews"
        if not root.exists():
            return []
        rows: list[dict[str, Any]] = []
        files = sorted(root.rglob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in files[:limit]:
            doc = self._read_json(path, {})
            metadata = doc.get("metadata", {}) if isinstance(doc, dict) else {}
            if not isinstance(metadata, dict):
                continue
            rows.append({
                "id": metadata.get("id"),
                "title": metadata.get("title"),
                "source": metadata.get("source"),
                "decision": metadata.get("decision", "OBSERVATION"),
                "tags": metadata.get("tags", []),
                "created_ns": metadata.get("created_ns"),
                "path": str(path),
                "markdown_path": metadata.get("markdown_path"),
                "body_preview": HermesMemoryIngestor.redact_text(str(doc.get("body", "")))[:800],
            })
        return rows

    def _recurring_patterns(self) -> dict[str, Any]:
        rows = self._read_recent_agent_logs(max_files=40, lines_per_file=25)
        top_agents = Counter(str(row.get("agent", row.get("component", "unknown"))) for row in rows)
        levels = Counter(str(row.get("level", "INFO")) for row in rows)
        notable = [
            row for row in rows
            if re.search(r"error|warning|critical|fail|breach|stale|latency|blocked", json.dumps(row), re.I)
        ][-30:]
        themes = Counter()
        for row in notable:
            text = json.dumps(row, ensure_ascii=False).lower()
            for theme in ("latency", "stale_feed", "risk", "broker", "clock", "memory", "model", "report", "reconciliation"):
                needle = theme.replace("_", " ")
                if theme in text or needle in text:
                    themes[theme] += 1
        return {
            "log_rows": len(rows),
            "top_agents": dict(top_agents.most_common(12)),
            "levels": dict(levels.most_common()),
            "themes": dict(themes.most_common(10)),
            "notable_events": notable,
        }

    def _read_recent_agent_logs(self, max_files: int, lines_per_file: int) -> list[dict[str, Any]]:
        log_dir = self.repo_root / "intelligence" / "agents" / "logs"
        if not log_dir.exists():
            return []
        files = sorted(log_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        rows: list[dict[str, Any]] = []
        for path in files[:max_files]:
            try:
                lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[-lines_per_file:]
            except Exception:
                continue
            for line in lines:
                try:
                    row = json.loads(HermesMemoryIngestor.redact_text(line))
                    if isinstance(row, dict):
                        row["_source"] = str(path)
                        rows.append(row)
                except Exception:
                    continue
        return rows

    def _remember_review_outcomes(self, reviews: list[dict[str, Any]]) -> list[str]:
        remembered = []
        for review in reviews[:50]:
            review_id = str(review.get("id") or "")
            if not review_id:
                continue
            value = {
                "title": review.get("title"),
                "decision": review.get("decision"),
                "tags": review.get("tags", []),
                "path": review.get("path"),
                "body_preview": review.get("body_preview", ""),
            }
            importance = 4 if review.get("decision") in {"ACCEPTED", "REJECTED"} else 2
            self.memory.write("orchestrator", "openclaw_review", review_id, value, importance=importance, expires_days=180)
            remembered.append(review_id)
        return remembered

    def _write_report(self, report: dict[str, Any]) -> dict[str, str]:
        out_dir = self.repo_root / "intelligence" / "agents" / "reports" / "hermes"
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = f"hermes_review_{time.strftime('%Y%m%d_%H%M%S')}"
        json_path = out_dir / f"{stem}.json"
        md_path = out_dir / f"{stem}.md"
        json_path.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        md_path.write_text(self._render_markdown(report), encoding="utf-8")
        return {"json_path": str(json_path), "markdown_path": str(md_path)}

    def _render_markdown(self, report: dict[str, Any]) -> str:
        latest = report.get("latest_hermes_summary", {})
        patterns = report.get("recurring_patterns", {})
        skills = report.get("proposed_skills", [])
        reviews = report.get("openclaw_reviews", [])
        top_agents = ", ".join(f"{k}:{v}" for k, v in patterns.get("top_agents", {}).items()) or "none"
        themes = ", ".join(f"{k}:{v}" for k, v in patterns.get("themes", {}).items()) or "none"
        skill_lines = "\n".join(
            f"- `{row.get('status')}` `{row.get('id')}`: {row.get('title')} ({row.get('risk_level')})"
            for row in skills[:20]
        ) or "- No Hermes skills proposed."
        review_lines = "\n".join(
            f"- `{row.get('decision')}` {row.get('title')} - `{row.get('path')}`"
            for row in reviews[:20]
        ) or "- No OpenClaw review notes."
        notable_lines = "\n".join(
            f"- `{row.get('agent', row.get('component', 'unknown'))}` {row.get('level', '')}: {row.get('message', row.get('summary', 'event'))}"
            for row in patterns.get("notable_events", [])[-12:]
        ) or "- No notable recurring events."
        return (
            f"# Hermes Review Dashboard {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            "## Latest Learning Summary\n\n"
            f"{latest.get('summary', 'No Hermes summary available.')}\n\n"
            "## Memory\n\n"
            f"- Active memories: `{report.get('memory_stats', {}).get('active_memories', 0)}`\n"
            f"- Total reads: `{report.get('memory_stats', {}).get('total_reads', 0)}`\n"
            f"- Total writes: `{report.get('memory_stats', {}).get('total_writes', 0)}`\n"
            f"- OpenClaw reviews remembered: `{len(report.get('remembered_reviews', []))}`\n\n"
            "## Proposed Hermes Skills\n\n"
            f"{skill_lines}\n\n"
            "## OpenClaw Review Outcomes\n\n"
            f"{review_lines}\n\n"
            "## Recurring Patterns\n\n"
            f"- Top agents: {top_agents}\n"
            f"- Themes: {themes}\n\n"
            "## Notable Events\n\n"
            f"{notable_lines}\n\n"
            "## Safety\n\n"
            "- Report-only artifact.\n"
            "- No trading mutation.\n"
            "- No config mutation.\n"
            "- No kill-switch access.\n"
        )

    @staticmethod
    def _read_json(path: Path, default: Any) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            return default

    @staticmethod
    def _latest_file(root: Path, pattern: str) -> Path | None:
        if not root.exists():
            return None
        files = [path for path in root.glob(pattern) if path.is_file()]
        if not files:
            return None
        return max(files, key=lambda p: p.stat().st_mtime)
