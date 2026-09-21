from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import current_ist_hhmm, read_json, write_json


class SmartOrderRoutingAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("smart_order_routing_agent", 10, market_hours_only=True)

    async def run_once(self) -> None:
        hints = read_json("void-systems/intelligence/agents/signals/routing_hints.json", {"orders": []})
        decisions = []
        hhmm = current_ist_hhmm()
        for hint in hints.get("orders", []):
            adv = float(hint.get("adv", 0) or 0)
            qty = float(hint.get("qty", 0) or 0)
            spread_bps = float(hint.get("spread_bps", 0) or 0)
            order_type = "LIMIT"
            timeout_s = 30
            child_orders = 1
            if 915 <= hhmm < 930:
                order_type = "LIMIT"
            elif spread_bps < 2 and qty <= 0.01 * adv:
                order_type = "MARKET"
            if adv and qty > 0.01 * adv:
                child_orders = max(2, min(20, int(qty / max(1, adv * 0.005))))
            if hhmm >= 1500:
                timeout_s = 10
            decisions.append({**hint, "order_type": order_type, "timeout_s": timeout_s, "child_orders": child_orders})
        write_json("void-systems/intelligence/agents/signals/order_routing.json", {"ts_ns": time.time_ns(), "decisions": decisions})
        self.log("INFO", "smart_order_routing", decisions=len(decisions))


if __name__ == "__main__":
    run_agent_cli(SmartOrderRoutingAgent())

