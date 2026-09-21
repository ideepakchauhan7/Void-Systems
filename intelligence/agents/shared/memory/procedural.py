from __future__ import annotations

import re
from pathlib import Path


RULE_DIR = Path(__file__).resolve().parent / "store" / "procedural"


class ProceduralMemory:
    RULE_FILES = {
        "global": "global_rules.md",
        "risk": "risk_rules.md",
        "strategy": "strategy_rules.md",
        "ops": "ops_rules.md",
        "intel": "intel_rules.md",
    }

    LAYER_RULES = {
        1: ("global",),
        2: ("global",),
        3: ("global",),
        4: ("global", "risk"),
        5: ("global", "strategy"),
        6: ("global", "strategy"),
        7: ("global", "intel"),
        8: ("global", "risk"),
        9: ("global", "ops"),
        10: ("global", "risk", "strategy", "ops", "intel"),
    }

    def __init__(self, rule_dir: str | Path = RULE_DIR) -> None:
        self.rule_dir = Path(rule_dir)
        self.rules: dict[str, str] = {}
        self._combined_cache: dict[str, str] = {}
        self._load_rules()

    def _load_rules(self) -> None:
        for name, filename in self.RULE_FILES.items():
            path = self.rule_dir / filename
            text = path.read_text(encoding="utf-8", errors="ignore") if path.exists() else ""
            self.rules[name] = self._normalize(text)

    def get_rules(self, agent_name: str, layer: int | None = None) -> str:
        layer_id = layer if layer is not None else self._infer_layer(agent_name)
        cache_key = f"{agent_name}:{layer_id}"
        if cache_key in self._combined_cache:
            return self._combined_cache[cache_key]
        names = self.LAYER_RULES.get(layer_id, ("global",))
        combined = "\n".join(self.rules.get(name, "") for name in names if self.rules.get(name))
        self._combined_cache[cache_key] = combined
        return combined

    @staticmethod
    def get_word_count(text: str) -> int:
        return len(text.split())

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip())

    @staticmethod
    def _infer_layer(agent_name: str) -> int:
        if agent_name in {"orchestrator", "layer10_orchestrator"}:
            return 10
        risk = {"pretrade", "exposure", "pnl_risk", "market_risk", "kill_switch", "drawdown"}
        strategy = {"signal", "market_making", "arbitrage", "momentum", "statistical", "options", "regime", "routing", "fill"}
        intel = {"news", "alpha", "parameter", "anomaly", "pattern"}
        ops = {"reconciliation", "compliance", "reporting", "deployment", "log_management"}
        lower = agent_name.lower()
        if any(x in lower for x in risk):
            return 4
        if any(x in lower for x in strategy):
            return 6
        if any(x in lower for x in intel):
            return 7
        if any(x in lower for x in ops):
            return 9
        if any(x in lower for x in {"capital", "correlation", "performance"}):
            return 8
        if any(x in lower for x in {"feed", "auth", "broker", "gateway"}):
            return 2
        if any(x in lower for x in {"market_data", "reference", "historical", "macro", "alternative"}):
            return 3
        return 1
