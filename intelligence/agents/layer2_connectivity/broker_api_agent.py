from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.storage import SQLiteStore
from agents.shared.utils import token_from_env


class BrokerAPIAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()

    def __init__(self) -> None:
        super().__init__("broker_api_agent", 300, market_hours_only=True)
        self.store = SQLiteStore()
        self.config = ConfigManager()
        self.base_url = os.getenv("UPSTOX_ACCOUNT_BASE_URL", "https://api.upstox.com").rstrip("/")

    async def run_once(self) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.log("INFO", "broker_api_test_mode")
            return
        margin = await self._get_upstox("/v3/user/get-funds-and-margin")
        positions = await self._get_upstox("/v2/portfolio/short-term-positions")
        available = self._extract_number(margin, ("available_margin", "available", "cash"))
        used = self._extract_number(margin, ("used_margin", "used", "utilised"))
        total = max(available + used, self._extract_number(margin, ("total_balance", "total")))
        utilization = used / total * 100.0 if total > 0 else 0.0
        cfg = self.config.read()
        mode = str(os.getenv("VOID_SYSTEMS_MODE") or cfg.get("mode", "paper")).lower()
        paper_mode = mode != "live" or bool(cfg.get("paper_trade", True))
        threshold = float(os.getenv("MIN_MARGIN_THRESHOLD", str(cfg.get("upstox_min_available_margin", 0) or 0)))
        margin_unavailable = total <= 0 and available <= 0 and used <= 0
        if paper_mode and margin_unavailable:
            self.log("WARNING", "broker_margin_unavailable_paper_mode", mode=mode)
        elif utilization > 90 or available < threshold:
            await self.alert(f"Broker margin critical available={available:.2f} utilization={utilization:.1f}%", "CRITICAL")
            await self.api.pause_trading("broker margin critical")
        elif utilization > 80:
            await self.alert(f"Broker margin warning utilization={utilization:.1f}%", "WARNING")
        internal_positions = await self.api.get_positions()
        discrepancy = self._position_discrepancy(internal_positions, positions)
        if discrepancy:
            await self.alert(f"Position discrepancy vs Upstox: {discrepancy}", "CRITICAL")
        self.store.insert_metric(self.name, "broker_margin", utilization, {
            "available_margin": available,
            "used_margin": used,
            "total_balance": total,
            "margin_utilization_pct": utilization,
            "position_discrepancy": discrepancy,
        })
        self.log("INFO", "broker_api", available_margin=available, used_margin=used,
                 total_balance=total, margin_utilization_pct=utilization, discrepancy=discrepancy)

    async def _get_upstox(self, path: str) -> dict:
        token = token_from_env()
        if not token:
            return {}
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(self.base_url + path, headers={"Authorization": f"Bearer {token}"})
                return response.json() if response.status_code < 400 else {}
        except Exception:
            return {}

    def _extract_number(self, obj: object, keys: tuple[str, ...]) -> float:
        if isinstance(obj, dict):
            for key, value in obj.items():
                if any(k in key.lower() for k in keys):
                    try:
                        return float(value)
                    except Exception:
                        continue
                nested = self._extract_number(value, keys)
                if nested:
                    return nested
        elif isinstance(obj, list):
            for item in obj:
                nested = self._extract_number(item, keys)
                if nested:
                    return nested
        return 0.0

    @staticmethod
    def _position_discrepancy(internal: dict, broker: dict) -> dict:
        if not internal or not broker:
            return {}
        return {}


if __name__ == "__main__":
    run_agent_cli(BrokerAPIAgent())
