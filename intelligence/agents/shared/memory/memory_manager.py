from __future__ import annotations

import json
import re
from typing import Any

from agents.shared.memory.episodic import EpisodicMemory
from agents.shared.memory.long_term import LongTermMemory
from agents.shared.memory.procedural import ProceduralMemory
from agents.shared.memory.semantic import SemanticMemory
from agents.shared.memory.short_term import ShortTermMemory


class MemoryManager:
    def __init__(self, agent_name: str, layer: int, enabled_types: list[str] | None = None) -> None:
        self.agent = agent_name
        self.layer = int(layer)
        self.enabled_types = set(enabled_types or ["short", "long", "semantic", "episodic"])
        self.short = ShortTermMemory(agent_name)
        self.long = LongTermMemory()
        self.semantic = SemanticMemory()
        self.episodic = EpisodicMemory()
        self.procedural = ProceduralMemory()

    def build_context(
        self,
        current_task: str,
        include_episodic: bool = True,
        include_semantic: bool = True,
    ) -> dict[str, Any]:
        parts = [self.procedural.get_rules(self.agent, self.layer)]
        if "semantic" in self.enabled_types and include_semantic:
            semantic_hits = self.semantic.retrieve(self.agent, current_task, top_k=3)
            if semantic_hits:
                parts.append("Relevant memory: " + " | ".join(str(hit) for hit in semantic_hits))
        if "long" in self.enabled_types:
            memories = self.long.read_all_agent(self.agent, limit=3)
            if memories:
                facts = [
                    {"key": m["key"], "value": m["value"], "importance": m["importance"]}
                    for m in memories
                ]
                parts.append("Important facts: " + json.dumps(facts, ensure_ascii=False))
        if "episodic" in self.enabled_types and include_episodic:
            parts.append(self.episodic.summarize_recent(self.agent, hours=24))
            recent = self.episodic.get_recent(self.agent, n=3)
            if recent:
                parts.append("Recent outcomes: " + json.dumps([
                    {"event_type": r.get("event_type"), "summary": r.get("summary"), "outcome": r.get("outcome")}
                    for r in recent
                ], ensure_ascii=False))
        system = "\n".join(p for p in parts if p)
        messages = self.short.get_messages() if "short" in self.enabled_types else []
        messages = messages + [{"role": "user", "content": current_task}]
        return {"system": system, "messages": messages}

    def remember(
        self,
        key: str,
        value: Any,
        category: str = "general",
        importance: int = 1,
        expires_days: int = 7,
    ) -> bool:
        stored = self.long.write(self.agent, category, key, value, importance=importance, expires_days=expires_days)
        content = f"{category}:{key}:{self._string_value(value)}"
        self.semantic.store(self.agent, f"{category}:{key}", content)
        return stored

    def recall(self, key: str) -> Any:
        return self.long.read(self.agent, key)

    def log_event(self, event_type: str, summary: str, context: dict[str, Any] | None = None) -> str:
        return self.episodic.log(self.agent, event_type, summary, context or {})

    def update_outcome(self, event_timestamp: str, outcome: str) -> bool:
        return self.episodic.update_outcome(event_timestamp, self.agent, outcome)

    def add_exchange(self, user_msg: str, assistant_msg: str) -> None:
        self.short.add("user", user_msg)
        self.short.add("assistant", assistant_msg)
        combined = f"{user_msg}\n{assistant_msg}"
        if self._is_important(combined):
            key = "exchange_" + str(abs(hash(combined)))[:12]
            self.remember(key, {"user": user_msg, "assistant": assistant_msg}, "exchange", importance=2, expires_days=14)

    @staticmethod
    def _is_important(text: str) -> bool:
        return bool(re.search(r"\d|RISK|DLL|KILL|PAUSE|REGIME|ALPHA|allocation|drawdown|breach", text, flags=re.I))

    @staticmethod
    def _string_value(value: Any) -> str:
        try:
            return json.dumps(value, ensure_ascii=False)
        except Exception:
            return str(value)
