from __future__ import annotations

import itertools
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import append_jsonl, read_json


class CorrelationManagementAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("correlation_management_agent", 30 * 60, market_hours_only=True)

    async def run_once(self) -> None:
        positions = await self.api.get_positions()
        stats = read_json("void-systems/research/data/market_data/stats.json", {}).get("stats", {})
        symbols = list((positions.get("positions", positions) if isinstance(positions, dict) else {}).keys())
        high_corr = []
        for a, b in itertools.combinations(symbols, 2):
            corr = self._proxy_corr(stats.get(a, {}), stats.get(b, {}))
            if corr > 0.8:
                high_corr.append({"a": a, "b": b, "correlation": corr})
        effective_n = len(symbols)
        if high_corr:
            await self.alert(f"High correlation detected: {high_corr[:3]}", "WARNING")
        if effective_n and effective_n < 3:
            await self.alert("Portfolio too concentrated effective_n < 3", "WARNING")
        record = {"ts_ns": time.time_ns(), "positions": symbols, "high_correlation": high_corr, "effective_n": effective_n}
        append_jsonl("void-systems/intelligence/agents/logs/correlation.jsonl", record)
        self.log("INFO", "correlation_management", high_corr=len(high_corr), effective_n=effective_n)

    @staticmethod
    def _proxy_corr(a: dict, b: dict) -> float:
        if not a or not b:
            return 0.0
        va = float(a.get("rolling_20d_vol", 0) or 0)
        vb = float(b.get("rolling_20d_vol", 0) or 0)
        return 1.0 - min(1.0, abs(va - vb) / max(va, vb, 1e-9))


if __name__ == "__main__":
    run_agent_cli(CorrelationManagementAgent())

