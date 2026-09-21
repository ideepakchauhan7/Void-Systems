from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import read_json, write_json


# MFT-079: matches DEFAULT_REGISTRY's "stat_arb" entry (also disabled
# there). No pairs/stat-arb strategy exists in strategy_factory.h -- this
# agent's output describes a statistical property worth researching, not
# a strategy the engine can trade.
#
# MFT-108: run_once() used to read each pair as
# `pair.get("a") or pair.get("lhs")` / `pair.get("b") or pair.get("rhs")`,
# which never matched pairs_research_agent.py's actual row shape
# ({"pair": [a, b], ...}) -- so `a`/`b` were always None, every pair was
# silently skipped, and stat_arb_signals.json was always {"signals": []}
# in practice regardless of what pairs_research_agent found. Fixed below
# to read the real shape first, keeping the old key names as a fallback
# in case a future producer ever writes that shape instead.
STRATEGY_NAME = "stat_arb"


class StatisticalArbAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("statistical_arb_agent", 60, market_hours_only=True)

    async def run_once(self) -> None:
        pairs_payload = read_json("void-systems/research/data/analytics/cointegrated_pairs.json", {"pairs": []})
        if isinstance(pairs_payload, dict):
            pairs = pairs_payload.get("pairs", [])
        elif isinstance(pairs_payload, list):
            pairs = pairs_payload
        else:
            pairs = []
        prices = read_json("void-systems/intelligence/agents/signals/signals.json", {}).get("signals", {})
        out = []
        for pair in pairs:
            pair_ids = pair.get("pair")
            if isinstance(pair_ids, (list, tuple)) and len(pair_ids) == 2:
                a, b = pair_ids
            else:
                # Defensive fallback: no producer in this repo writes this
                # shape today (pairs_research_agent.py always writes
                # "pair": [a, b]), but a row missing "pair" entirely
                # should not crash the scan.
                a = pair.get("a") or pair.get("lhs")
                b = pair.get("b") or pair.get("rhs")
            if a not in prices or b not in prices:
                continue
            hedge = float(pair.get("hedge_ratio", pair.get("beta", 1.0)) or 1.0)
            mean = float(pair.get("spread_mean", pair.get("mean", 0.0)) or 0.0)
            std = max(1e-9, float(pair.get("spread_std", pair.get("stdev", 1.0)) or 1.0))
            spread = float(prices[a].get("price", 0)) - hedge * float(prices[b].get("price", 0))
            z = (spread - mean) / std
            action = "HOLD"
            if z < -2.0:
                action = "ENTER_LONG_SPREAD"
            elif z > 2.0:
                action = "ENTER_SHORT_SPREAD"
            elif abs(z) < 0.5:
                action = "EXIT"
            elif abs(z) > 3.5:
                action = "STOP"
                await self.alert(f"Stat arb regime break {a}/{b} z={z:.2f}", "CRITICAL")
            if action != "HOLD":
                out.append({"pair": [a, b], "z_score": z, "spread": spread, "action": action})
        write_json(
            "void-systems/intelligence/agents/signals/stat_arb_signals.json",
            {
                "ts_ns": time.time_ns(),
                "signals": out,
                "strategy": STRATEGY_NAME,
                "strategy_constructible": is_constructible(STRATEGY_NAME),
            },
        )
        self.log("INFO", "stat_arb_scan", signals=len(out), pairs=len(pairs))


if __name__ == "__main__":
    run_agent_cli(StatisticalArbAgent())
