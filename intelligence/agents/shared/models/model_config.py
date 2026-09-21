from __future__ import annotations

import os
from copy import deepcopy
from typing import Any


RULE_BASED = {
    "network_monitor_agent",
    "clock_sync_agent",
    "log_management_agent",
    "dead_mans_switch_agent",
    "feed_health_agent",
    "auth_token_agent",
    "broker_api_agent",
    "market_data_agent",
    "reference_data_agent",
    "historical_data_agent",
    "pretrade_risk_agent",
    "pnl_risk_agent",
    "kill_switch_agent",
    "order_management_agent",
    "position_reconciliation_agent",
    "signal_generation_agent",
    "drawdown_control_agent",
    "data_pipeline",
    "statistical_engine",
    "backtest_runner",
    "session_manager",
    "intraday_monitor",
    "var_calculator",
    "full_reconcile",
    "tax_tracker",
    "sebi_monitor",
    "upstox_health",
    "prometheus_metrics",
}

SMOLLM2 = {"system_health_agent", "order_gateway_monitor_agent"}
PHI35 = {"momentum_agent", "anomaly_detection_agent", "reconciliation_agent"}
QWEN7 = {
    "macro_data_agent",
    "market_risk_agent",
    "fill_analysis_agent",
    "regime_detection_agent",
    "pattern_recognition_agent",
    "compliance_agent",
    "reporting_agent",
    "deployment_agent",
    "strategy_lifecycle_manager",
    "alternative_data_agent",
    "news_sentiment_agent",
}
QWEN_MATH7 = {
    "realtime_exposure_agent",
    "market_making_agent",
    "arbitrage_agent",
    "statistical_arb_agent",
    "correlation_management_agent",
    "capital_allocation_agent",
}
QWEN14 = {
    "options_strategy_agent",
    "performance_attribution_agent",
    "firm_state_agent",
    "alpha_candidate_ranker",
    "incident_postmortem",
    "instrument_universe_agent",
}
DEEPSEEK14 = {
    "parameter_optimization_agent",
    "smart_order_routing_agent",
    "weekly_board_agent",
    "capital_decision_support_agent",
    "risk_limit_reviewer",
}
DEEPSEEK32 = {"alpha_research_agent", "orchestrator"}


def _entry(
    model: str | None,
    provider: str,
    use_memory: bool,
    memory_types: list[str],
    max_output_tokens: int,
    thinking: bool = False,
) -> dict[str, Any]:
    return {
        "model": model,
        "provider": provider,
        "use_memory": use_memory,
        "memory_types": memory_types,
        "max_output_tokens": max_output_tokens,
        "thinking": thinking,
    }


RULE_ENTRY = _entry(None, "none", False, [], 0)
SMOLLM2_ENTRY = _entry("smollm2:135m", "ollama", False, [], 128)
PHI35_ENTRY = _entry("phi3.5", "ollama", False, [], 192)
QWEN7_ENTRY = _entry("qwen2.5:7b", "ollama", True, ["short", "long"], 512)
QWEN_MATH7_ENTRY = _entry("mightykatun/qwen2.5-math:7b", "ollama", True, ["short", "long"], 512)
QWEN14_ENTRY = _entry("qwen2.5:14b", "ollama", True, ["short", "long", "episodic"], 768, thinking=False)
DEEPSEEK14_ENTRY = _entry("deepseek-r1:14b", "ollama", True, ["short", "long", "semantic", "episodic"], 1024, thinking=True)
DEEPSEEK_RESEARCH_MODEL = "deepseek-r1:32b" if os.getenv("VOID_SYSTEMS_USE_DEEPSEEK_32B", "").lower() == "true" else "deepseek-r1:14b"
DEEPSEEK32_ENTRY = _entry(DEEPSEEK_RESEARCH_MODEL, "ollama", True, ["short", "long", "semantic", "episodic"], 1600, thinking=True)


AGENT_MODEL_CONFIG: dict[str, dict[str, Any]] = {}
for name in RULE_BASED:
    AGENT_MODEL_CONFIG[name] = deepcopy(RULE_ENTRY)
for name in SMOLLM2:
    AGENT_MODEL_CONFIG[name] = deepcopy(SMOLLM2_ENTRY)
for name in PHI35:
    AGENT_MODEL_CONFIG[name] = deepcopy(PHI35_ENTRY)
for name in QWEN7:
    AGENT_MODEL_CONFIG[name] = deepcopy(QWEN7_ENTRY)
for name in QWEN_MATH7:
    AGENT_MODEL_CONFIG[name] = deepcopy(QWEN_MATH7_ENTRY)
for name in QWEN14:
    AGENT_MODEL_CONFIG[name] = deepcopy(QWEN14_ENTRY)
for name in DEEPSEEK14:
    AGENT_MODEL_CONFIG[name] = deepcopy(DEEPSEEK14_ENTRY)
for name in DEEPSEEK32:
    AGENT_MODEL_CONFIG[name] = deepcopy(DEEPSEEK32_ENTRY)
    AGENT_MODEL_CONFIG[name]["fallback_model"] = "deepseek-r1:14b"
    AGENT_MODEL_CONFIG[name]["fallback_provider"] = "ollama"
