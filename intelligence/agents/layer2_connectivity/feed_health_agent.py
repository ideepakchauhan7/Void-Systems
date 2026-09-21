from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore


class FeedHealthAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()

    def __init__(self) -> None:
        super().__init__("feed_health_agent", 5, market_hours_only=True)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        health = await self.api.get_health()
        now = time.time()
        last_tick = float(health.get("last_tick_timestamp", health.get("last_tick_ts", now)) or now)
        if last_tick > 10_000_000_000:
            last_tick /= 1_000_000_000.0
        staleness = max(0.0, now - last_tick)
        tick_count = float(health.get("tick_count_per_minute", health.get("ticks_per_minute", 0)) or 0)
        stale_runs = int(self.store.get_json("feed_stale_runs", 0))
        status = "OK"
        if staleness > 15:
            status = "CRITICAL"
            stale_runs += 1
            await self.alert(f"Market data feed stale {staleness:.1f}s", "CRITICAL")
            await self.api.pause_trading("market data feed stale")
        elif staleness > 5:
            status = "WARNING"
            stale_runs += 1
            await self.alert(f"Market data feed delayed {staleness:.1f}s", "WARNING")
        else:
            stale_runs = 0
        # MFT-074: expected_minimum_tick_count was a fictitious literal in
        # TradingSystem::render_health_json(). Only check if an explicit threshold
        # is provided in health or configured via environment; otherwise rely on
        # timestamp staleness.
        expected_min_ticks = health.get("expected_minimum_tick_count", os.getenv("EXPECTED_MINIMUM_TICK_COUNT"))
        if expected_min_ticks is not None and tick_count < float(expected_min_ticks) and self.is_market_hours():
            status = "WARNING" if status == "OK" else status
        if stale_runs >= 3:
            await self.alert("Three consecutive stale feed readings; reconnect decision required", "CRITICAL")
        self.store.set_json("feed_stale_runs", stale_runs)
        self.log("INFO", "feed_health", staleness_s=staleness, tick_count_per_minute=tick_count,
                 consecutive_stale=stale_runs, status=status)


if __name__ == "__main__":
    run_agent_cli(FeedHealthAgent())

