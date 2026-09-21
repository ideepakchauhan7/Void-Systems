from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.log_parser import LogParser
from agents.shared.storage import SQLiteStore
from agents.shared.utils import read_json


class PretradeRiskAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("pretrade_risk_agent", 5, market_hours_only=True)
        self.parser = LogParser()
        self.config = ConfigManager()
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        cfg = self.config.read()
        max_qty = int(cfg.get("max_single_order_qty", cfg.get("max_order_qty", 0)) or 0)
        max_pos = int(cfg.get("max_position_qty", 0) or 0)
        approved = set(cfg.get("instrument_keys", []) or [cfg.get("symbol", "")])
        illiquid = set(read_json("void-systems/intelligence/agents/signals/liquidity.json", {}).get("illiquid_instruments", []))
        open_orders = await self.api.get_orders()
        violations = []
        for row in open_orders:
            qty = int(row.get("qty", 0) or 0)
            symbol = str(row.get("symbol", row.get("instrument_key", "")) or "")
            if max_qty and qty > max_qty:
                violations.append({"symbol": symbol, "reason": "max_order_size", "qty": qty})
            if approved and symbol not in approved:
                violations.append({"symbol": symbol, "reason": "not_approved"})
            if symbol in illiquid:
                violations.append({"symbol": symbol, "reason": "illiquid"})
        if violations:
            await self.alert(f"Pretrade risk violations detected: {violations[:3]}", "WARNING")
        risk = await self.api.get_risk_metrics()
        hour_rejections = int(risk.get("rejects", risk.get("rejections", 0)) or 0)
        if hour_rejections > 10:
            await self.alert(f"High rejection count in recent risk log: {hour_rejections}", "WARNING")
        self.store.insert_metric(
            self.name,
            "pretrade_violations",
            len(violations),
            {"violations": violations[:50], "max_position_qty": max_pos, "open_orders_checked": len(open_orders)},
        )
        self.log(
            "INFO",
            "pretrade_risk",
            violations=len(violations),
            rejection_count=hour_rejections,
            open_orders_checked=len(open_orders),
        )


if __name__ == "__main__":
    run_agent_cli(PretradeRiskAgent())
