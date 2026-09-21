from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from agents.shared.hermes.memory_ingestor import HermesMemoryIngestor
from agents.shared.hermes.review_report import HermesReviewReport
from agents.shared.hermes.skill_registry import HermesSkillRegistry
from agents.shared.memory.memory_manager import MemoryManager
from agents.shared.models.model_router import ModelRouter
from agents.shared.storage import SQLiteStore


class HermesEvolutionEngine:
    """Self-evolving orchestrator behavior backed by existing local models."""

    def __init__(
        self,
        router: ModelRouter | None = None,
        ingestor: HermesMemoryIngestor | None = None,
        registry: HermesSkillRegistry | None = None,
        store: SQLiteStore | None = None,
        memory: MemoryManager | None = None,
    ) -> None:
        self.router = router or ModelRouter()
        self.ingestor = ingestor or HermesMemoryIngestor()
        self.registry = registry or HermesSkillRegistry()
        self.store = store or SQLiteStore()
        self.memory = memory or MemoryManager("orchestrator", 10, ["short", "long", "semantic", "episodic"])

    async def run_cycle(
        self,
        cycle_type: str = "hourly",
        max_lines: int = 400,
        include_internal_snapshot: bool = True,
        propose_skill: bool = False,
    ) -> dict[str, Any]:
        collected = await self.ingestor.collect(
            max_lines=max_lines,
            include_internal_snapshot=include_internal_snapshot,
        )
        summary = await self._summarize(cycle_type, collected)
        skills: list[dict[str, Any]] = []
        if propose_skill or cycle_type in {"eod", "weekly", "weekly_skill_synthesis", "on_demand"}:
            proposal = await self._propose_skill(cycle_type, collected, summary)
            if proposal:
                skills.append(self.registry.propose(proposal))
        result = {
            "ts_ns": time.time_ns(),
            "cycle_type": cycle_type,
            "summary": summary,
            "source_counts": collected.get("source_counts", {}),
            "agent_counts": collected.get("agent_counts", {}),
            "skills": skills,
        }
        self.memory.remember("latest_hermes_summary", result, category="hermes", importance=5, expires_days=30)
        self.memory.log_event("HERMES_CYCLE", f"{cycle_type} learning cycle complete", result)
        self.store.set_json("hermes_latest_summary", result)
        return result

    def latest_summary(self) -> dict[str, Any]:
        stored = self.store.get_json("hermes_latest_summary", {})
        return stored if isinstance(stored, dict) else {}

    def memory_report(self) -> dict[str, Any]:
        stats = self.memory.long.get_stats("orchestrator")
        latest = self.latest_summary()
        remembered = self.memory.long.read_category("orchestrator", "hermes", limit=5)
        return {
            "stats": stats,
            "latest_cycle": latest.get("cycle_type"),
            "latest_summary": latest.get("summary", "")[:1500],
            "remembered": remembered,
        }

    def skills_summary(self) -> str:
        return self.registry.summary(limit=10)

    def generate_review_report(self) -> dict[str, Any]:
        return HermesReviewReport(store=self.store, registry=self.registry).generate(persist_review_memory=True)

    async def _summarize(self, cycle_type: str, collected: dict[str, Any]) -> str:
        prompt = (
            "You are the Hermes-style self-evolving orchestrator for VOID SYSTEMS. "
            "Use the existing model stack only. Summarize reusable lessons from all agent data. "
            "Do not recommend direct orders, kill-switch actions, or unreviewed config mutations. "
            "Return concise plain text with: key observations, reusable lessons, and next safe review actions.\n"
            f"Cycle: {cycle_type}\n"
            f"Data: {json.dumps(self._compact_collection(collected), ensure_ascii=False, default=str)}"
        )
        if os.getenv("AGENT_TEST_MODE") == "true":
            return self._fallback_summary(cycle_type, collected)
        result = await self.router.call("orchestrator", prompt)
        return result.strip() if result else self._fallback_summary(cycle_type, collected)

    async def _propose_skill(self, cycle_type: str, collected: dict[str, Any], summary: str) -> dict[str, Any]:
        prompt = (
            "Create one review-only reusable skill proposal from this VOID SYSTEMS evidence. "
            "Output JSON only with keys: title, category, source_agents, evidence_paths, "
            "problem_pattern, proposed_skill, safe_usage, test_plan, risk_level, confidence. "
            "The skill must never execute orders, mutate live trading, or auto-enable itself.\n"
            f"Cycle: {cycle_type}\nSummary: {summary[:4000]}\n"
            f"Evidence: {json.dumps(self._compact_collection(collected), ensure_ascii=False, default=str)}"
        )
        parsed: dict[str, Any] = {}
        if os.getenv("AGENT_TEST_MODE") != "true":
            raw = await self.router.call("orchestrator", prompt)
            parsed = self._parse_json_obj(raw)
        return parsed or self._fallback_skill(cycle_type, collected, summary)

    def _compact_collection(self, collected: dict[str, Any]) -> dict[str, Any]:
        return {
            "source_counts": collected.get("source_counts", {}),
            "agent_counts": self._top_dict(collected.get("agent_counts", {}), 20),
            "levels": collected.get("levels", {}),
            "recent_errors": collected.get("recent_errors", [])[-12:],
            "recent_events": collected.get("recent_events", [])[-20:],
            "reports": collected.get("reports", [])[:8],
            "proposals": collected.get("proposals", [])[:8],
            "internal_snapshot": collected.get("internal_snapshot", {}),
            "evidence_paths": collected.get("evidence_paths", [])[:20],
        }

    def _fallback_summary(self, cycle_type: str, collected: dict[str, Any]) -> str:
        counts = collected.get("source_counts", {})
        agents = self._top_dict(collected.get("agent_counts", {}), 8)
        errors = len(collected.get("recent_errors", []))
        return (
            f"Hermes {cycle_type} cycle reviewed {counts}. "
            f"Most active agents: {agents}. Recent notable error/risk events: {errors}. "
            "Reusable lesson: preserve deterministic void-systems/markets/risk/execution behavior, keep AI outputs review-only, "
            "and convert repeated operational fixes into tested playbook proposals."
        )

    def _fallback_skill(self, cycle_type: str, collected: dict[str, Any], summary: str) -> dict[str, Any]:
        agents = list(self._top_dict(collected.get("agent_counts", {}), 8).keys())
        date = time.strftime("%Y%m%d")
        return {
            "id": f"{date}-{cycle_type}-agent-review-playbook",
            "title": f"{cycle_type.title()} Agent Review Playbook",
            "category": "operations",
            "source_agents": agents,
            "evidence_paths": collected.get("evidence_paths", [])[:20],
            "problem_pattern": summary[:1200],
            "proposed_skill": (
                "When recurring agent warnings, blocked broker checks, latency spikes, or stale data events appear, "
                "collect the latest agent logs, internal read-only health snapshot, and session reports; summarize "
                "root cause candidates; then produce a review-only action list for paper-mode validation."
            ),
            "safe_usage": (
                "Use only for analysis and operator review. Do not place orders, trigger kill switch, pause/resume "
                "trading, reload config, or modify strategy/risk limits."
            ),
            "test_plan": (
                "Run unit tests for Hermes redaction/registry/engine, then run orchestrator --test. "
                "Verify generated files remain under void-systems/intelligence/agents/proposals/hermes_skills."
            ),
            "risk_level": "LOW",
            "confidence": 0.6,
        }

    @staticmethod
    def _parse_json_obj(text: str) -> dict[str, Any]:
        cleaned = (text or "").strip()
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
        try:
            obj = json.loads(cleaned)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if match:
            try:
                obj = json.loads(match.group(0))
                if isinstance(obj, dict):
                    return obj
            except Exception:
                return {}
        return {}

    @staticmethod
    def _top_dict(data: Any, limit: int) -> dict[str, Any]:
        if not isinstance(data, dict):
            return {}
        items = sorted(data.items(), key=lambda item: item[1], reverse=True)
        return {str(k): v for k, v in items[:limit]}
