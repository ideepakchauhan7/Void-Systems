from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import read_json, write_json


# MFT-079: the fallback below used to default to ["market_making",
# "arbitrage"] -- i.e. whenever the LLM call failed or returned nothing
# usable, this agent asserted two non-existent strategies were "enabled"
# every 30 minutes. Neither exists in strategy_factory.h and never has,
# and an LLM asked to "recommend strategy enablement" has no way to know
# that. enabled_strategies below is now filtered through is_constructible()
# regardless of what the model (or this fallback) proposes, so it can never
# claim a strategy the engine cannot construct is enabled. The raw,
# unfiltered proposal is kept as requested_enabled_strategies for anyone
# who wants to see what was actually asked for.
CANDIDATE_STRATEGIES = (
    "market_making",
    "cash_futures_arb",
    "momentum",
    "stat_arb",
    "pairs",
    "basis_arb",
    "intraday_mr",
    "options_theta",
    "etf_arb",
)


class RegimeDetectionAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("regime_detection_agent", 30 * 60, market_hours_only=True)

    async def run_once(self) -> None:
        signals = read_json("void-systems/intelligence/agents/signals/signals.json", {}).get("signals", {})
        alt = read_json("void-systems/intelligence/agents/signals/alternative_data.json", {})
        avg_vol = self._avg([float(s.get("realized_volatility", 0) or 0) for s in signals.values()])
        avg_momo = self._avg([float(s.get("ema9", 0) or 0) - float(s.get("ema21", 0) or 0) for s in signals.values()])
        vix = float(alt.get("vix", 0) or 0)
        if vix > 25:
            regime = "HIGH_VOL"
        elif avg_momo > 0:
            regime = "TRENDING_BULL"
        elif avg_momo < 0:
            regime = "TRENDING_BEAR"
        else:
            regime = "MEAN_REVERTING"
        state = {"avg_vol": avg_vol, "avg_momentum": avg_momo, "vix": vix, "classified": regime}
        analysis = await self.ai_json("Classify current market regime and recommend strategy enablement.", data=state)
        requested_enabled = analysis.get("enabled_strategies", ["market_making", "arbitrage"])
        requested_enabled = requested_enabled if isinstance(requested_enabled, list) else []
        output = {
            "ts_ns": time.time_ns(),
            "regime": analysis.get("regime", regime),
            "confidence": analysis.get("confidence", 70),
            "requested_enabled_strategies": requested_enabled,
            "enabled_strategies": [s for s in requested_enabled if is_constructible(s)],
            "disabled_strategies": analysis.get("disabled_strategies", []),
            "strategy_constructible": {name: is_constructible(name) for name in CANDIDATE_STRATEGIES},
            "indicators": {"avg_volatility": avg_vol, "avg_momentum": avg_momo, "vix": vix},
        }
        previous = read_json("void-systems/intelligence/agents/signals/market_regime.json", {})
        write_json("void-systems/intelligence/agents/signals/market_regime.json", output)
        self.remember("last_regime_state", state, importance=3)
        if previous.get("regime") and previous.get("regime") != output["regime"]:
            await self.alert(f"Market regime changed {previous.get('regime')} -> {output['regime']}", "WARNING")
            self.log_event("REGIME_CHANGE", f"Regime: {output['regime']}", output)
        # MFT-107: this agent never writes config.yaml -- only
        # void-systems/intelligence/agents/signals/market_regime.json above -- so there is never a
        # config change here for the engine to reload. reload_config() used
        # to be called unconditionally on every scheduled run (every 30
        # minutes during market hours), hitting POST /internal/config/reload
        # for no reason. Removed entirely rather than gated behind a
        # just-wrote-config check, since that check would always be false
        # for this agent. See capital_allocation_agent.py for the pattern
        # this agent does NOT need: it calls reload_config() only after
        # self.config.write_strategy_params(...), a real config write.
        self.log("INFO", "regime_detection", regime=output["regime"], confidence=output["confidence"])

    @staticmethod
    def _avg(values: list[float]) -> float:
        return sum(values) / len(values) if values else 0.0


if __name__ == "__main__":
    run_agent_cli(RegimeDetectionAgent())
