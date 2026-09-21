from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import current_ist_hhmm, read_json, write_json


# MFT-079: no "momentum" strategy exists in strategy_factory.h -- the BUY/SELL
# signals below are research output, not something the engine can act on.
STRATEGY_NAME = "momentum"


class MomentumAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("momentum_agent", 60, market_hours_only=True)

    async def run_once(self) -> None:
        hhmm = current_ist_hhmm()
        active_window = 930 <= hhmm <= 1100 or 1400 <= hhmm <= 1500
        signals = []
        for symbol, sig in read_json("void-systems/intelligence/agents/signals/signals.json", {}).get("signals", {}).items():
            price = float(sig.get("price", 0) or 0)
            vwap = float(sig.get("vwap", 0) or 0)
            rsi = float(sig.get("rsi14", 50) or 50)
            if not active_window or price <= 0 or vwap <= 0:
                continue
            deviation = (price - vwap) / vwap * 100.0
            if deviation > 0.1 and rsi < 70:
                signals.append({"symbol": symbol, "side": "BUY", "deviation_pct": deviation, "rsi": rsi})
            elif deviation < -0.1 and rsi > 30:
                signals.append({"symbol": symbol, "side": "SELL", "deviation_pct": deviation, "rsi": rsi})
        write_json(
            "void-systems/intelligence/agents/signals/momentum_signals.json",
            {
                "ts_ns": time.time_ns(),
                "signals": signals,
                "strategy": STRATEGY_NAME,
                "strategy_constructible": is_constructible(STRATEGY_NAME),
            },
        )
        self.log("INFO", "momentum_scan", signals=len(signals), active_window=active_window)


if __name__ == "__main__":
    run_agent_cli(MomentumAgent())

