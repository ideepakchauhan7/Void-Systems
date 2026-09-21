from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.config_manager import ConfigManager
from agents.shared.firm_management import api_snapshot, safe_float, today_ist, write_report
from agents.shared.utils import read_json


IST = ZoneInfo("Asia/Kolkata")


class IntradayMonitor(AgentBase):
    def __init__(self) -> None:
        super().__init__("intraday_monitor", 300, market_hours_only=True)
        self.config_manager = ConfigManager()

    async def run_once(self) -> dict[str, Any]:
        snapshot = await api_snapshot()
        cfg = self.config_manager.read()
        regime = read_json("void-systems/intelligence/agents/signals/market_regime.json", {})
        macro = read_json("void-systems/intelligence/agents/signals/macro_events.json", {})
        fill_quality = read_json("void-systems/intelligence/agents/reports/fill_quality.json", {})
        state = self._evaluate(snapshot, cfg, regime, macro, fill_quality)
        path = write_report("void-systems/intelligence/agents/signals/intraday_state.json", state)
        self.log("INFO", "intraday_state_written", path=str(path), action_count=len(state["actions"]))
        if state["alert_level"] in {"WARNING", "CRITICAL"} and os.getenv("AGENT_TEST_MODE") != "true":
            await self.alert(f"Intraday monitor {state['alert_level']}: " + "; ".join(state["actions"][:4]), state["alert_level"])
        return state

    def _evaluate(self, snapshot: dict[str, Any], cfg: dict[str, Any], regime: dict[str, Any], macro: dict[str, Any], fill_quality: dict[str, Any]) -> dict[str, Any]:
        pnl = snapshot.get("pnl", {})
        risk = snapshot.get("risk", {})
        positions = snapshot.get("positions", {}).get("positions", [])
        if not isinstance(positions, list):
            positions = []
        daily_pnl = safe_float(pnl.get("daily_pnl") or pnl.get("pnl") or pnl.get("realized_pnl"))
        dll = safe_float(cfg.get("max_daily_loss_limit") or os.getenv("MAX_DAILY_LOSS_LIMIT") or risk.get("daily_loss_limit") or 0)
        actions: list[str] = []
        recommendations: dict[str, Any] = {}
        alert_level = "INFO"

        if dll > 0 and daily_pnl < -0.5 * dll:
            actions.append("Daily PnL below 50% DLL: recommend reducing strategy size by 50%.")
            recommendations["size_multiplier"] = 0.5
            alert_level = "WARNING"

        regime_name = str(regime.get("regime") or regime.get("market_regime") or "").upper()
        previous_regime = str(read_json("void-systems/intelligence/agents/signals/intraday_state.json", {}).get("regime", "")).upper()
        if previous_regime and regime_name and regime_name != previous_regime:
            actions.append(f"Regime changed {previous_regime}->{regime_name}: refresh strategy activation map.")
            recommendations["refresh_strategies"] = True

        upcoming = self._macro_events_within_30m(macro)
        if upcoming:
            actions.append(f"Macro event window within 30 minutes: pause affected strategies advisory for {len(upcoming)} event(s).")
            recommendations["macro_pause_symbols"] = upcoming
            alert_level = "WARNING"

        expected_slippage = safe_float(fill_quality.get("expected_slippage_bps") or fill_quality.get("expected_bps") or 0)
        observed_slippage = safe_float(fill_quality.get("observed_slippage_bps") or fill_quality.get("slippage_bps") or 0)
        if expected_slippage > 0 and observed_slippage > 2 * expected_slippage:
            actions.append(f"Observed slippage {observed_slippage:.2f}bps exceeds 2x expected {expected_slippage:.2f}bps.")
            recommendations["slippage_size_multiplier"] = 0.75
            alert_level = "WARNING"

        position_limit = safe_float(risk.get("position_limit") or cfg.get("max_position_notional") or 0)
        if position_limit > 0:
            for row in positions:
                notional = abs(safe_float(row.get("notional") or row.get("value") or 0))
                if notional > 0.8 * position_limit:
                    actions.append(f"Position {row.get('symbol') or row.get('instrument_key')} above 80% of limit.")
                    alert_level = "WARNING"

        if not actions:
            actions.append("No intraday intervention recommended.")

        return {
            "date": today_ist(),
            "updated_at": datetime.now(IST).isoformat(),
            "pnl": daily_pnl,
            "dll": dll,
            "regime": regime_name or "UNKNOWN",
            "actions": actions,
            "recommendations": recommendations,
            "alert_level": alert_level,
            "source": self.name,
        }

    def _macro_events_within_30m(self, macro: dict[str, Any]) -> list[str]:
        events = macro.get("events", []) if isinstance(macro, dict) else []
        if not isinstance(events, list):
            return []
        now = datetime.now(IST)
        upcoming = []
        for event in events:
            if not isinstance(event, dict):
                continue
            raw = event.get("timestamp") or event.get("time") or event.get("datetime")
            if not raw:
                continue
            try:
                ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=IST)
                minutes = (ts.astimezone(IST) - now).total_seconds() / 60.0
                if 0 <= minutes <= 30:
                    upcoming.append(str(event.get("name") or event.get("event") or raw))
            except Exception:
                continue
        return upcoming


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = IntradayMonitor()
    result = asyncio.run(agent.run_once())
    print(json.dumps({"ok": True, "alert_level": result["alert_level"], "path": "void-systems/intelligence/agents/signals/intraday_state.json"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
