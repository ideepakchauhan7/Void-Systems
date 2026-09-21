from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import read_json, write_json


class PatternRecognitionAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("pattern_recognition_agent", 24 * 60 * 60, market_hours_only=False)

    async def run_once(self) -> None:
        stats = read_json("void-systems/research/data/market_data/stats.json", {}).get("stats", {})
        patterns = []
        for symbol, s in stats.items():
            high = float(s.get("high_52w", 0) or 0)
            low = float(s.get("low_52w", 0) or 0)
            vol = float(s.get("rolling_20d_vol", 0) or 0)
            if high and low and (high - low) / max(low, 1) > 0.2:
                patterns.append({"symbol": symbol, "name": "wide_range", "confidence": 60, "vol": vol})
        interpretation = await self.ai_json("Which detected patterns are statistically significant and active?", data={"patterns": patterns})
        write_json("void-systems/intelligence/agents/signals/patterns.json", {"ts_ns": time.time_ns(), "patterns": patterns, "interpretation": interpretation})
        self.log("INFO", "pattern_recognition", pattern_count=len(patterns))


if __name__ == "__main__":
    run_agent_cli(PatternRecognitionAgent())
