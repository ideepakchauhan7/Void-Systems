from __future__ import annotations

import math
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import write_json


class MarketDataAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("market_data_agent", 60, market_hours_only=True)

    async def run_once(self) -> None:
        health = await self.api.get_health()
        instruments = health.get("instruments", health.get("books", {}))
        bad_ticks = crossed_books = 0
        illiquid: list[str] = []
        if isinstance(instruments, dict):
            items = instruments.items()
        elif isinstance(instruments, list):
            items = [(str(item.get("symbol", item.get("instrument_key", ""))), item) for item in instruments if isinstance(item, dict)]
        else:
            items = []
        for symbol, stats in items:
            if not isinstance(stats, dict):
                continue
            bid = float(stats.get("bid", stats.get("best_bid", 0)) or 0)
            ask = float(stats.get("ask", stats.get("best_ask", 0)) or 0)
            price = float(stats.get("ltp", stats.get("mid", 0)) or 0)
            ticks = float(stats.get("tick_count_per_minute", stats.get("ticks_per_minute", 0)) or 0)
            if price <= 0 or not math.isfinite(price):
                bad_ticks += 1
            if bid > 0 and ask > 0 and bid >= ask:
                crossed_books += 1
            if ticks < 1:
                illiquid.append(symbol)
        output = {
            "ts_ns": time.time_ns(),
            "illiquid_instruments": illiquid,
            "bad_ticks": bad_ticks,
            "crossed_books": crossed_books,
            "source": "internal_health",
        }
        write_json("void-systems/intelligence/agents/signals/liquidity.json", output)
        if bad_ticks or crossed_books:
            await self.alert(f"Market data quality issue bad_ticks={bad_ticks} crossed_books={crossed_books}", "WARNING")
        self.log("INFO", "market_data_quality", bad_ticks=bad_ticks, crossed_books=crossed_books, illiquid_count=len(illiquid))


if __name__ == "__main__":
    run_agent_cli(MarketDataAgent())

