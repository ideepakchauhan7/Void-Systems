from __future__ import annotations

import sys
import os
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.utils import read_json, write_json


class MarketRiskAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()/reload_config()

    def __init__(self) -> None:
        super().__init__("market_risk_agent", 120, market_hours_only=True)
        self.config = ConfigManager()

    async def run_once(self) -> None:
        alt = read_json("void-systems/intelligence/agents/signals/alternative_data.json", {})
        vix = float(alt.get("vix", 0) or 0)
        cfg = self.config.read()
        action = "none"
        test_mode = os.getenv("AGENT_TEST_MODE") == "true"
        if vix > 30:
            write_json("void-systems/intelligence/agents/signals/strategy_pauses.json", {"market_making": True, "reason": "extreme_vix", "vix": vix})
            if not test_mode:
                await self.api.pause_trading("extreme volatility regime")
            action = "pause_market_making"
        elif vix > 20:
            current = int(cfg.get("max_position_qty", 1) or 1)
            reduced = max(1, int(current * 0.70))
            if not test_mode:
                self.config.write_param(".", "max_position_qty", reduced)
                await self.api.reload_config()
            action = "reduced_position_limits"
        if self.is_pre_open():
            write_json("void-systems/intelligence/agents/signals/preopen_policy.json", {"block_non_ioc": True})
        self.log("INFO", "market_risk", vix=vix, action=action)


if __name__ == "__main__":
    run_agent_cli(MarketRiskAgent())
