from __future__ import annotations

import sys
import time
import os
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.utils import read_json


class CapitalAllocationAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() calls self.config.write_strategy_params() then self.api.reload_config()

    def __init__(self) -> None:
        super().__init__("capital_allocation_agent", 24 * 60 * 60, market_hours_only=False)
        self.config = ConfigManager()

    async def run_once(self) -> None:
        regime = read_json("void-systems/intelligence/agents/signals/market_regime.json", {})
        perf = read_json("void-systems/intelligence/agents/reports/performance_attribution.json", {})
        capital = read_json("void-systems/intelligence/agents/signals/broker_margin.json", {}).get("available_margin", 0)
        recommendation = await self.ai_json(
            "Allocate capital across strategies with constraints: no strategy above 40 percent and minimum 5 percent.",
            data={"strategy_metrics": perf, "market_regime": regime, "capital": capital},
        )
        allocations = recommendation.get("allocations", recommendation if recommendation else {
            "market_making": 0.25,
            "arbitrage": 0.25,
            "momentum": 0.20,
            "stat_arb": 0.20,
            "options": 0.10,
        })
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.log("INFO", "capital_allocation_test_mode", allocations=allocations)
            return
        self.config.write_strategy_params("capital_allocation", {"allocations": allocations, "updated_ns": time.time_ns()})
        await self.api.reload_config()
        await self.alert(f"Morning capital allocation updated: {allocations}", "INFO")
        self.log("INFO", "capital_allocation", allocations=allocations)


if __name__ == "__main__":
    run_agent_cli(CapitalAllocationAgent())
