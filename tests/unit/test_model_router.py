from __future__ import annotations

import asyncio
import os
import unittest

os.environ["AGENT_TEST_MODE"] = "true"

from agents.shared.models.model_config import (
    AGENT_MODEL_CONFIG,
    DEEPSEEK14,
    DEEPSEEK32,
    PHI35,
    QWEN7,
    QWEN14,
    QWEN_MATH7,
    RULE_BASED,
    SMOLLM2,
)
from agents.shared.models.model_router import ModelRouter


class ModelRouterTests(unittest.TestCase):
    def test_all_44_agents_are_mapped(self) -> None:
        expected_agents = set().union(
            RULE_BASED,
            SMOLLM2,
            PHI35,
            QWEN7,
            QWEN_MATH7,
            QWEN14,
            DEEPSEEK14,
            DEEPSEEK32,
        )
        self.assertEqual(set(AGENT_MODEL_CONFIG), expected_agents)
        self.assertGreaterEqual(len(AGENT_MODEL_CONFIG), 44)
        self.assertIn("orchestrator", AGENT_MODEL_CONFIG)
        self.assertIsNone(AGENT_MODEL_CONFIG["network_monitor_agent"]["model"])
        self.assertEqual(AGENT_MODEL_CONFIG["alpha_research_agent"]["model"], "deepseek-r1:14b")
        self.assertEqual(AGENT_MODEL_CONFIG["alpha_research_agent"]["fallback_model"], "deepseek-r1:14b")
        # alternative_data_agent/news_sentiment_agent previously used FinBERT
        # via the (now removed) transformers provider; both route through
        # Ollama like every other agent now.
        self.assertEqual(AGENT_MODEL_CONFIG["alternative_data_agent"]["provider"], "ollama")
        self.assertEqual(AGENT_MODEL_CONFIG["alternative_data_agent"]["model"], "qwen2.5:7b")
        self.assertEqual(AGENT_MODEL_CONFIG["news_sentiment_agent"]["provider"], "ollama")
        self.assertEqual(AGENT_MODEL_CONFIG["news_sentiment_agent"]["model"], "qwen2.5:7b")

    def test_memory_assignment_rules(self) -> None:
        no_memory_models = {"smollm2:135m", "phi3.5", None}
        for name, cfg in AGENT_MODEL_CONFIG.items():
            if cfg["model"] in no_memory_models:
                self.assertFalse(cfg["use_memory"], name)
            if cfg["model"] == "qwen2.5:7b":
                self.assertEqual(cfg["memory_types"], ["short", "long"], name)
            if cfg["model"] == "qwen2.5:14b":
                self.assertEqual(cfg["memory_types"], ["short", "long", "episodic"], name)
            if str(cfg["model"]).startswith("deepseek-r1"):
                self.assertEqual(cfg["memory_types"], ["short", "long", "semantic", "episodic"], name)

    def test_rule_based_agents_raise(self) -> None:
        async def run() -> None:
            router = ModelRouter()
            with self.assertRaises(ValueError):
                await router.call("network_monitor_agent", "test")

        asyncio.run(run())

    def test_model_agent_falls_back_empty_when_ollama_unavailable(self) -> None:
        async def run() -> str:
            router = ModelRouter()
            return await router.call("regime_detection_agent", "classify regime", {"vix": 10})

        self.assertEqual(asyncio.run(run()), "")


if __name__ == "__main__":
    unittest.main()
