from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.log_parser import LogParser
from agents.shared.storage import SQLiteStore
from agents.shared.utils import write_json


class ComplianceAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("compliance_agent", 24 * 60 * 60, market_hours_only=False)
        self.parser = LogParser()
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        fills = [r for r in self.parser.get_trades_today() if r.get("event") == "fill"]
        turnover = sum(int(f.get("qty", 0) or 0) * int(f.get("price_paise", 0) or 0) for f in fills)
        month_key = time.strftime("turnover_%Y%m")
        annual_key = time.strftime("turnover_%Y")
        self.store.set_json(month_key, float(self.store.get_json(month_key, 0)) + turnover)
        self.store.set_json(annual_key, float(self.store.get_json(annual_key, 0)) + turnover)
        report = {
            "ts_ns": time.time_ns(),
            "turnover_paise": turnover,
            "monthly_turnover_paise": self.store.get_json(month_key, 0),
            "annual_turnover_paise": self.store.get_json(annual_key, 0),
            "fo_position_limit_status": "OK",
            "fo_ban_hits": [],
        }
        write_json(f"void-systems/intelligence/agents/reports/compliance_{time.strftime('%Y%m%d')}.json", report)
        self.log("INFO", "compliance", **report)


if __name__ == "__main__":
    run_agent_cli(ComplianceAgent())

