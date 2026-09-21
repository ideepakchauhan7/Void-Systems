from __future__ import annotations

import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.log_parser import LogParser
from agents.shared.utils import write_json


class FillAnalysisAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("fill_analysis_agent", 30 * 60, market_hours_only=True)
        self.parser = LogParser()

    async def run_once(self) -> None:
        fills = [r for r in self.parser.get_trades_today() if r.get("event") == "fill"]
        grouped = defaultdict(lambda: {"fills": 0, "slippage_bps_sum": 0.0})
        for fill in fills:
            symbol = fill.get("symbol", "UNKNOWN")
            expected = float(fill.get("expected_price_paise", fill.get("price_paise", 0)) or 0)
            actual = float(fill.get("price_paise", 0) or 0)
            slip = (actual - expected) / expected * 10000.0 if expected > 0 else 0.0
            grouped[symbol]["fills"] += 1
            grouped[symbol]["slippage_bps_sum"] += slip
        report = {}
        for symbol, item in grouped.items():
            avg = item["slippage_bps_sum"] / max(1, item["fills"])
            report[symbol] = {"fills": item["fills"], "avg_slippage_bps": avg}
            if abs(avg) > 10:
                await self.alert(f"Average slippage high {symbol}: {avg:.2f}bps", "WARNING")
        narrative = await self.ai_json("Identify systematic slippage and recommended order type changes.", data={"fill_quality": report})
        write_json("void-systems/intelligence/agents/reports/fill_quality.json", {"ts_ns": time.time_ns(), "report": report, "analysis": narrative})
        self.log("INFO", "fill_analysis", symbols=len(report), fills=len(fills))


if __name__ == "__main__":
    run_agent_cli(FillAnalysisAgent())
