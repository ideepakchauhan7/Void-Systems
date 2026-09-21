from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import read_json, write_json


# MFT-079: market making was part of the HFT-era strategy library removed
# in the mid-frequency rebase (CLAUDE.md, strategy_factory.h's own header
# comment). This agent's per-symbol "active" field describes a quoting
# strategy that cannot be constructed, regardless of what it computes.
STRATEGY_NAME = "market_making"


class MarketMakingAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("market_making_agent", 60, market_hours_only=True)
        self.config = ConfigManager()

    async def run_once(self) -> None:
        positions = await self.api.get_positions()
        signals = read_json("void-systems/intelligence/agents/signals/signals.json", {}).get("signals", {})
        news = read_json("void-systems/intelligence/agents/signals/news_events.json", {}).get("events", [])
        cfg = self.config.read()
        base = float(cfg.get("mm_base_spread_bps", cfg.get("quote_spread_ticks", 2) * 5) or 10)
        high_impact = any(e.get("impact") == "HIGH" for e in news if isinstance(e, dict))
        params = {}
        for symbol, sig in signals.items():
            vol = float(sig.get("realized_volatility", 0) or 0)
            inventory = self._position_qty(positions, symbol)
            spread = base * max(1.0, vol / 0.002 if vol else 1.0)
            if high_impact:
                spread *= 3.0
            skew = max(-5.0, min(5.0, inventory / max(1.0, float(cfg.get("order_qty", 1)))))
            params[symbol] = {
                "optimal_spread_bps": spread,
                "bid_skew": -skew,
                "ask_skew": -skew,
                "quote_size": cfg.get("order_qty", 1),
                "active": not high_impact,
            }
        write_json(
            "void-systems/intelligence/agents/signals/mm_params.json",
            {
                "ts_ns": time.time_ns(),
                "params": params,
                "strategy": STRATEGY_NAME,
                # Per-symbol "active" above means "not suppressed by
                # high-impact news" -- it says nothing about whether this
                # strategy can trade at all. It cannot: see below.
                "strategy_constructible": is_constructible(STRATEGY_NAME),
            },
        )
        self.log("INFO", "market_making_params", symbols=len(params), high_impact_news=high_impact)

    @staticmethod
    def _position_qty(positions: dict, symbol: str) -> float:
        data = positions.get("positions", positions) if isinstance(positions, dict) else {}
        item = data.get(symbol, {}) if isinstance(data, dict) else {}
        return float(item.get("qty", item.get("quantity", 0)) if isinstance(item, dict) else item or 0)


if __name__ == "__main__":
    run_agent_cli(MarketMakingAgent())

