from __future__ import annotations

import json
from typing import Any

from agents.shared.memory.memory_manager import MemoryManager
from agents.shared.models.model_config import AGENT_MODEL_CONFIG
from agents.shared.models.ollama_client import OllamaClient


class ModelRouter:
    _instance: "ModelRouter | None" = None

    def __new__(cls) -> "ModelRouter":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self.ollama = OllamaClient()
        self.memory: dict[str, MemoryManager] = {}
        self.config = AGENT_MODEL_CONFIG
        self._initialized = True

    async def call(self, agent_name: str, task: str, data: dict[str, Any] | None = None) -> str:
        config = self.config.get(agent_name)
        if not config:
            config = {"model": None, "provider": "none", "use_memory": False}
        if config.get("model") is None:
            raise ValueError(f"{agent_name} is rule-based")

        model_task = task
        if data:
            model_task = f"{model_task}\nData:{json.dumps(data, ensure_ascii=False, default=str)}"

        if config.get("use_memory"):
            mem = self._get_memory(agent_name, config)
            context = mem.build_context(model_task)
            system = str(context["system"])
            full_prompt = self._messages_to_prompt(context["messages"])
        else:
            system = ""
            full_prompt = model_task

        result = await self._route_to_model(agent_name, config, full_prompt, system)

        if config.get("use_memory") and result:
            self._get_memory(agent_name, config).add_exchange(model_task, result)

        return result

    async def _route_to_model(self, agent_name: str, config: dict[str, Any], prompt: str, system: str) -> str:
        model = config.get("model")
        provider = config.get("provider")
        if provider == "ollama":
            result = ""
            if self.ollama.is_model_available(model):
                result = await self.ollama.generate(
                    model,
                    prompt,
                    system,
                    max_tokens=int(config.get("max_output_tokens", 512)),
                )
            if result:
                return result
            fallback = config.get("fallback_model")
            if fallback and fallback != model and self.ollama.is_model_available(fallback):
                return await self.ollama.generate(
                    fallback,
                    prompt,
                    system,
                    max_tokens=int(config.get("max_output_tokens", 512)),
                )
            return ""
        if provider == "none":
            raise ValueError(f"{agent_name} is rule-based")
        return ""

    def _get_memory(self, agent_name: str, config: dict[str, Any]) -> MemoryManager:
        if agent_name not in self.memory:
            self.memory[agent_name] = MemoryManager(agent_name, self._get_layer(agent_name), config.get("memory_types", []))
        return self.memory[agent_name]

    @staticmethod
    def _get_layer(agent_name: str) -> int:
        mapping = {
            "network_monitor_agent": 1,
            "system_health_agent": 1,
            "clock_sync_agent": 1,
            "log_management_agent": 1,
            "dead_mans_switch_agent": 1,
            "feed_health_agent": 2,
            "auth_token_agent": 2,
            "order_gateway_monitor_agent": 2,
            "broker_api_agent": 2,
            "market_data_agent": 3,
            "reference_data_agent": 3,
            "historical_data_agent": 3,
            "alternative_data_agent": 3,
            "macro_data_agent": 3,
            "pretrade_risk_agent": 4,
            "realtime_exposure_agent": 4,
            "pnl_risk_agent": 4,
            "market_risk_agent": 4,
            "kill_switch_agent": 4,
            "order_management_agent": 5,
            "smart_order_routing_agent": 5,
            "fill_analysis_agent": 5,
            "position_reconciliation_agent": 5,
            "signal_generation_agent": 6,
            "market_making_agent": 6,
            "arbitrage_agent": 6,
            "momentum_agent": 6,
            "statistical_arb_agent": 6,
            "options_strategy_agent": 6,
            "regime_detection_agent": 6,
            "news_sentiment_agent": 7,
            "alpha_research_agent": 7,
            "parameter_optimization_agent": 7,
            "anomaly_detection_agent": 7,
            "pattern_recognition_agent": 7,
            "capital_allocation_agent": 8,
            "correlation_management_agent": 8,
            "drawdown_control_agent": 8,
            "performance_attribution_agent": 8,
            "reconciliation_agent": 9,
            "compliance_agent": 9,
            "reporting_agent": 9,
            "deployment_agent": 9,
            "firm_state_agent": 10,
            "weekly_board_agent": 10,
            "capital_decision_support_agent": 10,
            "data_pipeline": 7,
            "statistical_engine": 7,
            "backtest_runner": 7,
            "alpha_candidate_ranker": 7,
            "instrument_universe_agent": 7,
            "session_manager": 5,
            "intraday_monitor": 5,
            "strategy_lifecycle_manager": 5,
            "var_calculator": 4,
            "risk_limit_reviewer": 4,
            "incident_postmortem": 4,
            "full_reconcile": 9,
            "tax_tracker": 9,
            "sebi_monitor": 9,
            "upstox_health": 9,
            "prometheus_metrics": 9,
            "orchestrator": 10,
        }
        return mapping.get(agent_name, 1)

    @staticmethod
    def _messages_to_prompt(messages: list[dict[str, str]]) -> str:
        return "\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}" for m in messages)
