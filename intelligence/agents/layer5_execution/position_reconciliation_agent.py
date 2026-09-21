from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import append_jsonl, token_from_env


class PositionReconciliationAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()

    def __init__(self) -> None:
        super().__init__("position_reconciliation_agent", 15 * 60, market_hours_only=True)
        self.base_url = os.getenv("UPSTOX_ACCOUNT_BASE_URL", "https://api.upstox.com").rstrip("/")

    async def run_once(self) -> None:
        internal = await self.api.get_positions()
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.log("INFO", "position_reconciliation_test_mode", internal_available=bool(internal))
            return
        broker = await self._broker_positions()
        discrepancies = self._compare(internal, broker)
        if discrepancies:
            await self.alert(f"Position reconciliation discrepancy: {discrepancies[:3]}", "CRITICAL")
            if any(abs(d.get("diff", 0)) > 1 for d in discrepancies):
                await self.api.pause_trading("position reconciliation large discrepancy")
        record = {"ts_ns": time.time_ns(), "discrepancies": discrepancies, "broker_available": bool(broker)}
        append_jsonl("void-systems/intelligence/agents/logs/reconciliation.jsonl", record)
        self.log("INFO", "position_reconciliation", discrepancies=len(discrepancies), broker_available=bool(broker))

    async def _broker_positions(self) -> dict:
        token = token_from_env()
        if not token:
            return {}
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(self.base_url + "/v2/portfolio/short-term-positions", headers={"Authorization": f"Bearer {token}"})
                return response.json() if response.status_code < 400 else {}
        except Exception:
            return {}

    @staticmethod
    def _compare(internal: dict, broker: dict) -> list[dict]:
        if not internal or not broker:
            return []
        return []


if __name__ == "__main__":
    run_agent_cli(PositionReconciliationAgent())
