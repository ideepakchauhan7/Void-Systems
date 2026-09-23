from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from agents.shared.hermes.memory_ingestor import HermesMemoryIngestor


IST = ZoneInfo("Asia/Kolkata")
STATUSES = {"PROPOSED", "REVIEWED", "REJECTED", "ARCHIVED"}
# intelligence/agents/proposals/hermes_skills, anchored to this file for the same
# reason as storage.DEFAULT_DB_PATH: a cwd-relative default wrote proposals into
# a shadow void-systems/ tree that no reviewer ever looked at.
DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "proposals" / "hermes_skills"


class HermesSkillRegistry:
    """Stores review-only Hermes skill proposals as inert artifacts."""

    def __init__(self, root: str | Path = DEFAULT_ROOT) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def propose(self, skill: dict[str, Any]) -> dict[str, Any]:
        metadata = self._normalize(skill)
        base = self.root / metadata["id"]
        base.mkdir(parents=True, exist_ok=True)
        (base / "skill.json").write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (base / "SKILL_PROPOSAL.md").write_text(self._render_markdown(metadata), encoding="utf-8")
        return metadata

    def list_skills(self, limit: int = 20, status: str | None = None) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in sorted(self.root.glob("*/skill.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if status and row.get("status") != status:
                continue
            rows.append(row)
            if len(rows) >= limit:
                break
        return rows

    def update_status(self, skill_id: str, status: str) -> bool:
        status = status.upper()
        if status not in STATUSES:
            raise ValueError(f"invalid Hermes skill status: {status}")
        path = self.root / self._safe_id(skill_id) / "skill.json"
        if not path.exists():
            return False
        raw = json.loads(path.read_text(encoding="utf-8"))
        data = self._normalize({**raw, "id": skill_id, "status": status, "updated_at": self._now()})
        if raw.get("created_at"):
            data["created_at"] = self._redact(str(raw["created_at"]))
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (path.parent / "SKILL_PROPOSAL.md").write_text(self._render_markdown(data), encoding="utf-8")
        return True

    def summary(self, limit: int = 10) -> str:
        skills = self.list_skills(limit=limit)
        if not skills:
            return "No Hermes skills proposed yet."
        return "\n".join(
            f"{row.get('status', 'PROPOSED')} {row.get('id')}: {row.get('title')}"
            for row in skills
        )

    def _normalize(self, skill: dict[str, Any]) -> dict[str, Any]:
        now = self._now()
        title = self._redact(str(skill.get("title") or "Hermes Learned Operations Skill").strip())[:120]
        skill_id = self._safe_id(str(skill.get("id") or f"{time.strftime('%Y%m%d')}-{title}"))
        status = str(skill.get("status") or "PROPOSED").upper()
        if status not in STATUSES:
            status = "PROPOSED"
        return {
            "id": skill_id,
            "title": title,
            "category": self._redact(str(skill.get("category") or "operations"))[:80],
            "created_at": self._redact(str(skill.get("created_at") or now)),
            "updated_at": self._redact(str(skill.get("updated_at") or now)),
            "source_agents": self._string_list(skill.get("source_agents"), 20),
            "evidence_paths": self._string_list(skill.get("evidence_paths"), 40),
            "problem_pattern": self._redact(str(skill.get("problem_pattern") or "Recurring operational pattern detected."))[:4000],
            "proposed_skill": self._redact(str(skill.get("proposed_skill") or "Review recent evidence and apply the documented response pattern."))[:8000],
            "safe_usage": self._redact(str(skill.get("safe_usage") or "Review-only. Do not execute automatically. Do not place orders or mutate trading configuration."))[:3000],
            "test_plan": self._redact(str(skill.get("test_plan") or "Validate with unit tests and a paper-mode dry run before considering manual adoption."))[:3000],
            "risk_level": self._redact(str(skill.get("risk_level") or "LOW")).upper()[:20],
            "confidence": float(skill.get("confidence") or 0.5),
            "status": status,
        }

    def _render_markdown(self, skill: dict[str, Any]) -> str:
        evidence = "\n".join(f"- `{path}`" for path in skill.get("evidence_paths", [])[:20]) or "- No evidence paths recorded."
        agents = ", ".join(skill.get("source_agents", [])[:20]) or "unknown"
        return (
            f"# {skill['title']}\n\n"
            f"- Status: `{skill['status']}`\n"
            f"- Category: `{skill['category']}`\n"
            f"- Risk: `{skill['risk_level']}`\n"
            f"- Confidence: `{skill['confidence']:.2f}`\n"
            f"- Source agents: {agents}\n\n"
            "## Problem Pattern\n\n"
            f"{skill['problem_pattern']}\n\n"
            "## Proposed Skill\n\n"
            f"{skill['proposed_skill']}\n\n"
            "## Safe Usage\n\n"
            f"{skill['safe_usage']}\n\n"
            "## Test Plan\n\n"
            f"{skill['test_plan']}\n\n"
            "## Evidence\n\n"
            f"{evidence}\n"
        )

    @staticmethod
    def _safe_id(value: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value.strip().lower()).strip("-")
        return clean[:100] or f"hermes-skill-{time.strftime('%Y%m%d%H%M%S')}"

    @staticmethod
    def _string_list(value: Any, limit: int) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            items = [value]
        elif isinstance(value, list):
            items = value
        else:
            items = [str(value)]
        return [HermesSkillRegistry._redact(str(item))[:500] for item in items[:limit]]

    @staticmethod
    def _redact(text: str) -> str:
        return HermesMemoryIngestor.redact_text(text)

    @staticmethod
    def _now() -> str:
        import datetime

        return datetime.datetime.now(IST).isoformat()
