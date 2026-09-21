from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import read_json, write_json


# MFT-079: this agent's recommended_action reads like a live cash-futures
# arbitrage strategy, but strategy_factory.h has never had one -- it was
# part of the HFT-era library removed in the mid-frequency rebase. Named
# "cash_futures_arb" to match void-systems/intelligence/agents/trading/strategy_lifecycle_manager.py's
# DEFAULT_REGISTRY entry for the same (also-disabled) strategy.
STRATEGY_NAME = "cash_futures_arb"


class ArbitrageAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("arbitrage_agent", 30, market_hours_only=True)
        self.config = ConfigManager()

    async def run_once(self) -> None:
        cfg = self.config.read()
        signals = read_json("void-systems/intelligence/agents/signals/signals.json", {}).get("signals", {})
        cash = cfg.get("cash_fut_cash_symbol")
        fut = cfg.get("cash_fut_future_symbol")
        output = []
        if cash in signals and fut in signals:
            cash_price = float(signals[cash].get("price", 0))
            fut_price = float(signals[fut].get("price", 0))
            carry_bps = float(cfg.get("cash_fut_carry_bps", 0) or 0)
            fair_basis = cash_price * carry_bps / 10000.0
            basis = fut_price - cash_price
            cost = float(cfg.get("cash_fut_cost_bps", 4) or 4)
            opportunity_bps = (basis - fair_basis) / cash_price * 10000.0 - cost if cash_price > 0 else 0.0
            if abs(opportunity_bps) > float(cfg.get("cash_fut_entry_buffer_bps", 8) or 8):
                output.append({
                    "instrument": cash,
                    "future": fut,
                    "cash_price": cash_price,
                    "futures_price": fut_price,
                    "basis": basis,
                    "fair_basis": fair_basis,
                    "opportunity_bps": opportunity_bps,
                    "recommended_action": "SELL_FUT_BUY_CASH" if opportunity_bps > 0 else "BUY_FUT_SELL_CASH",
                })
        write_json(
            "void-systems/intelligence/agents/signals/arb_signals.json",
            {
                "ts_ns": time.time_ns(),
                "signals": output,
                "strategy": STRATEGY_NAME,
                "strategy_constructible": is_constructible(STRATEGY_NAME),
            },
        )
        self.log("INFO", "arbitrage_scan", opportunities=len(output))


if __name__ == "__main__":
    run_agent_cli(ArbitrageAgent())

