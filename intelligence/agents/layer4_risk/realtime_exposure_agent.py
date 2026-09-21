from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.storage import SQLiteStore


class RealtimeExposureAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("realtime_exposure_agent", 30, market_hours_only=True)
        self.config = ConfigManager()
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        positions = await self.api.get_positions()
        cfg = self.config.read()
        gross = 0.0
        max_single = 0.0
        if isinstance(positions, dict):
            iterable = positions.get("positions", positions).items() if isinstance(positions.get("positions", positions), dict) else []
            for symbol, item in iterable:
                qty = float(item.get("qty", item.get("quantity", 0)) if isinstance(item, dict) else item)
                price = float(item.get("mark_price", item.get("price", 0)) if isinstance(item, dict) else 0)
                value = abs(qty * price)
                gross += value
                max_single = max(max_single, value)
        max_gross = float(cfg.get("max_gross_exposure", 0) or 0)
        concentration = max_single / gross if gross > 0 else 0.0
        if concentration > 0.20:
            await self.alert(f"Single instrument concentration {concentration:.1%}", "WARNING")
        if max_gross and gross > max_gross:
            await self.alert(f"Gross exposure breach {gross:.2f} > {max_gross:.2f}", "CRITICAL")
        greeks = {"net_delta": 0.0, "net_gamma": 0.0, "net_vega": 0.0, "net_theta": 0.0}
        self.store.insert_metric(self.name, "gross_exposure", gross, {"gross": gross, "concentration": concentration, "greeks": greeks})
        self.log("INFO", "realtime_exposure", gross_exposure=gross, concentration=concentration, **greeks)


if __name__ == "__main__":
    run_agent_cli(RealtimeExposureAgent())

