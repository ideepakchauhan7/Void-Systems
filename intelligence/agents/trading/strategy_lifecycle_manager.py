from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.config_manager import ConfigManager
from agents.shared.firm_management import api_snapshot, safe_float, today_ist, write_report
from agents.shared.utils import read_json


IST = ZoneInfo("Asia/Kolkata")


# Every entry is disabled: the C++ strategy library was emptied in the
# mid-frequency rebase and strategy_factory.h now returns a non-trading strategy
# for all names. These specs are retained as the regime/VIX policy template that
# mid-frequency strategies will be re-registered against; nothing here may be
# flipped back to enabled until a strategy of that name exists in the factory
# again AND has cleared the research gates in CLAUDE.md. Leaving any of these
# True would let this agent write an enabled:true into config.yaml describing a
# strategy the engine cannot construct, which then misreports as live on the
# dashboards and in the weekly board reports.
DEFAULT_REGISTRY: dict[str, dict[str, Any]] = {
    "market_making": {
        "enabled": False,
        "instruments": ["NIFTY", "BANKNIFTY"],
        "enabled_regimes": ["LOW_VOL", "RANGING"],
        "disabled_regimes": ["HIGH_VOL", "CIRCUIT"],
        "min_vix": 10,
        "max_vix": 22,
        "avoid_macro_windows": True,
        "auto_disable_on_loss_pct": 1.5,
    },
    "stat_arb": {"enabled": False, "enabled_regimes": ["RANGING", "MEAN_REVERTING"], "disabled_regimes": ["HIGH_VOL", "CIRCUIT"], "max_vix": 24},
    "cash_futures_arb": {"enabled": False, "enabled_regimes": ["LOW_VOL", "RANGING", "TRENDING"], "disabled_regimes": ["CIRCUIT"], "max_vix": 28},
    "momentum": {"enabled": False, "enabled_regimes": ["TRENDING"], "disabled_regimes": ["RANGING", "CIRCUIT"], "max_vix": 30},
    "options_theta": {"enabled": False, "enabled_regimes": ["LOW_VOL", "RANGING"], "disabled_regimes": ["HIGH_VOL", "CIRCUIT"], "max_vix": 20},
}


class StrategyLifecycleManager(AgentBase):
    def __init__(self) -> None:
        super().__init__("strategy_lifecycle_manager", 1800, market_hours_only=True)
        self.config_manager = ConfigManager()

    async def run_once(self) -> dict[str, Any]:
        cfg = self.config_manager.read()
        registry = self._registry(cfg)
        regime = read_json("void-systems/intelligence/agents/signals/market_regime.json", {})
        macro = read_json("void-systems/intelligence/agents/signals/macro_events.json", {})
        snapshot = await api_snapshot()
        vix = self._latest_vix()
        decisions = []
        for strategy, spec in registry.items():
            decision = self._decide_strategy(strategy, spec, regime, macro, snapshot, vix)
            decisions.append(decision)
            if decision["new_enabled"] != decision["current_enabled"] and os.getenv("AGENT_TEST_MODE") != "true":
                self.config_manager.write_strategy_params(strategy, {"enabled": bool(decision["new_enabled"]), "last_lifecycle_reason": decision["reason"]})
                try:
                    await self.api.reload_config()
                except Exception as exc:
                    self.log("ERROR", "config_reload_failed", strategy=strategy, error=str(exc))
                await self.alert(f"Strategy {strategy}: {decision['current_enabled']}->{decision['new_enabled']} Reason: {decision['reason']}", "INFO")

        payload = {
            "date": today_ist(),
            "updated_at": datetime.now(IST).isoformat(),
            "regime": regime.get("regime") or regime.get("market_regime") or "UNKNOWN",
            "vix": vix,
            "decisions": decisions,
            "advisory_only_in_test": os.getenv("AGENT_TEST_MODE") == "true",
        }
        path = write_report("void-systems/intelligence/agents/signals/strategy_lifecycle.json", payload)
        self.log("INFO", "strategy_lifecycle_written", path=str(path), changed=sum(1 for d in decisions if d["new_enabled"] != d["current_enabled"]))
        return payload

    def _registry(self, cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
        raw = cfg.get("strategy_registry") or cfg.get("strategies") or cfg.get("strategy_params") or {}
        registry = {k: dict(v) for k, v in DEFAULT_REGISTRY.items()}
        if isinstance(raw, dict):
            for name, spec in raw.items():
                if isinstance(spec, dict):
                    current = registry.setdefault(str(name), {})
                    current.update(spec)
        return registry

    def _decide_strategy(self, strategy: str, spec: dict[str, Any], regime: dict[str, Any], macro: dict[str, Any], snapshot: dict[str, Any], vix: float) -> dict[str, Any]:
        current = bool(spec.get("enabled", False))
        regime_name = str(regime.get("regime") or regime.get("market_regime") or "UNKNOWN").upper()
        enabled_regimes = {str(x).upper() for x in spec.get("enabled_regimes", [])}
        disabled_regimes = {str(x).upper() for x in spec.get("disabled_regimes", [])}
        reasons = []
        active = current
        if enabled_regimes and regime_name not in enabled_regimes:
            active = False
            reasons.append(f"regime {regime_name} not enabled")
        if disabled_regimes and regime_name in disabled_regimes:
            active = False
            reasons.append(f"regime {regime_name} disabled")
        min_vix = safe_float(spec.get("min_vix"), -1)
        max_vix = safe_float(spec.get("max_vix"), -1)
        if min_vix >= 0 and vix > 0 and vix < min_vix:
            active = False
            reasons.append(f"VIX {vix:.2f} below {min_vix:.2f}")
        if max_vix >= 0 and vix > 0 and vix > max_vix:
            active = False
            reasons.append(f"VIX {vix:.2f} above {max_vix:.2f}")
        if bool(spec.get("avoid_macro_windows")) and self._has_macro_window(macro):
            active = False
            reasons.append("macro window active")
        strategy_pnl = self._strategy_pnl(snapshot, strategy)
        capital = max(1.0, safe_float(snapshot.get("pnl", {}).get("capital") or snapshot.get("risk", {}).get("capital") or 1_000_000))
        loss_pct = abs(min(0.0, strategy_pnl)) / capital * 100.0
        disable_loss_pct = safe_float(spec.get("auto_disable_on_loss_pct"), -1)
        if disable_loss_pct >= 0 and loss_pct >= disable_loss_pct:
            active = False
            reasons.append(f"loss {loss_pct:.2f}% exceeds {disable_loss_pct:.2f}%")
        if active and not reasons:
            reasons.append("conditions satisfied")
        return {
            "strategy": strategy,
            "current_enabled": current,
            "new_enabled": bool(active),
            "reason": "; ".join(reasons),
            "regime": regime_name,
            "vix": vix,
            "strategy_pnl": strategy_pnl,
        }

    def _latest_vix(self) -> float:
        path = Path("void-systems/research/data/market_data/vix_history.csv")
        if not path.exists():
            return 0.0
        try:
            rows = list(csv.DictReader(path.open("r", encoding="utf-8")))
            if not rows:
                return 0.0
            return safe_float(rows[-1].get("vix_close") or rows[-1].get("vix"))
        except Exception:
            return 0.0

    def _has_macro_window(self, macro: dict[str, Any]) -> bool:
        events = macro.get("events", []) if isinstance(macro, dict) else []
        if not isinstance(events, list):
            return False
        now = datetime.now(IST)
        for event in events:
            if not isinstance(event, dict):
                continue
            raw = event.get("timestamp") or event.get("time") or event.get("datetime")
            try:
                ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=IST)
                if abs((ts.astimezone(IST) - now).total_seconds()) <= 1800:
                    return True
            except Exception:
                continue
        return False

    def _strategy_pnl(self, snapshot: dict[str, Any], strategy: str) -> float:
        pnl = snapshot.get("pnl", {})
        by_strategy = pnl.get("by_strategy") if isinstance(pnl, dict) else {}
        if isinstance(by_strategy, dict):
            value = by_strategy.get(strategy)
            if isinstance(value, dict):
                return safe_float(value.get("pnl") or value.get("daily_pnl"))
            return safe_float(value)
        return 0.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = StrategyLifecycleManager()
    result = asyncio.run(agent.run_once())
    print(json.dumps({"ok": True, "decisions": len(result["decisions"]), "path": "void-systems/intelligence/agents/signals/strategy_lifecycle.json"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
