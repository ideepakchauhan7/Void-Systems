from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.log_parser import LogParser


class PerformanceAttributionAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("performance_attribution_agent", 24 * 60 * 60, market_hours_only=False)
        self.parser = LogParser()

    async def run_once(self) -> None:
        fills = [r for r in self.parser.get_trades_today() if r.get("event") == "fill"]
        by_strategy = defaultdict(lambda: {"trade_count": 0, "gross_notional_paise": 0})
        for fill in fills:
            strategy = fill.get("strategy", fill.get("tag", "unknown"))
            by_strategy[strategy]["trade_count"] += 1
            by_strategy[strategy]["gross_notional_paise"] += int(fill.get("qty", 0) or 0) * int(fill.get("price_paise", 0) or 0)
        narrative = await self.ai("Write a concise 3 paragraph trading day review.", data={"strategy_attribution": dict(by_strategy)})
        report = {"ts_ns": time.time_ns(), "strategy_attribution": dict(by_strategy), "narrative": narrative}
        path = Path(f"void-systems/research/data/analytics/daily_{time.strftime('%Y%m%d')}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        Path("void-systems/intelligence/agents/reports/performance_attribution.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        self.log("INFO", "performance_attribution", strategies=len(by_strategy), report=str(path))


if __name__ == "__main__":
    run_agent_cli(PerformanceAttributionAgent())
