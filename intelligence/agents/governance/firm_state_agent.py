from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.firm_management import latest_file, load_recent_reports, read_json, safe_float, summarize_fills, load_internal_fills, today_ist, write_report


class FirmStateAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("firm_state_agent", 24 * 60 * 60, market_hours_only=False)

    async def run_once(self) -> dict[str, Any]:
        snapshot = await self._collect()
        summary = await self._summary(snapshot)
        payload = {
            "date": today_ist(),
            "capital_deployed": snapshot["capital_deployed"],
            "available_margin": snapshot["available_margin"],
            "overnight_pnl": snapshot["overnight_pnl"],
            "open_positions": snapshot["open_positions"],
            "risk_level": snapshot["risk_level"],
            "active_strategies": snapshot["active_strategies"],
            "disabled_strategies": snapshot["disabled_strategies"],
            "pending_proposals": snapshot["pending_proposals"],
            "system_health": snapshot["system_health"],
            "top_concern": snapshot["top_concern"],
            "action_required": snapshot["action_required"],
            "action_description": snapshot["action_description"],
            "hermes_summary": summary,
        }
        path = write_report("void-systems/intelligence/agents/governance/morning_briefing.json", payload)
        self.log("INFO", "firm_briefing_written", path=str(path), risk_level=payload["risk_level"])
        if os.getenv("AGENT_TEST_MODE") != "true":
            await self.alert(
                f"FIRM BRIEFING - {payload['date']}\nCapital: Rs {payload['capital_deployed']:.2f} | Margin: Rs {payload['available_margin']:.2f}\nRisk: {payload['risk_level']} | Health: {payload['system_health']}\nStrategies: {len(payload['active_strategies'])}/{len(payload['active_strategies']) + len(payload['disabled_strategies'])} active\nPending proposals: {payload['pending_proposals']}\n{summary[:900]}",
                "INFO",
            )
        return payload

    async def _collect(self) -> dict[str, Any]:
        positions, pnl, risk, health = await asyncio.gather(
            self.api.get_positions(),
            self.api.get_pnl(),
            self.api.get_risk_metrics(),
            self.api.get_health(),
        )
        pos_rows = positions.get("positions", []) if isinstance(positions, dict) else (positions if isinstance(positions, list) else [])
        if not isinstance(pos_rows, list):
            pos_rows = []
        cfg = self.router.config
        reports = load_recent_reports("void-systems/intelligence/agents/reports/*.json", days=2)
        proposals = len(list(Path("void-systems/intelligence/agents/proposals").glob("*")))
        active = read_json("void-systems/intelligence/agents/signals/market_regime.json", {}).get("enabled_strategies", [])
        disabled = read_json("void-systems/intelligence/agents/signals/market_regime.json", {}).get("disabled_strategies", [])
        open_positions = len([p for p in pos_rows if safe_float(p.get("qty") or p.get("quantity")) != 0])
        margin = safe_float(risk.get("available_margin") or risk.get("margin_available") or pnl.get("available_margin"))
        capital = safe_float(risk.get("gross_exposure") or pnl.get("capital") or pnl.get("portfolio_value"))
        overnight = safe_float(pnl.get("overnight_pnl") or pnl.get("daily_pnl") or pnl.get("pnl"))
        risk_level = str(risk.get("risk_level") or ("CRITICAL" if health.get("risk_locked") else "LOW")).upper()
        system_health = "GREEN" if health.get("ok", not health) and not health.get("paused") else "YELLOW"
        top_concern = "No live health endpoint available" if not health else ("Risk locked" if health.get("risk_locked") else "None")
        return {
            "capital_deployed": capital,
            "available_margin": margin,
            "overnight_pnl": overnight,
            "open_positions": open_positions,
            "risk_level": risk_level if risk_level in {"LOW", "MEDIUM", "HIGH", "CRITICAL"} else "LOW",
            "active_strategies": active if isinstance(active, list) else [],
            "disabled_strategies": disabled if isinstance(disabled, list) else [],
            "pending_proposals": proposals,
            "system_health": system_health,
            "top_concern": top_concern,
            "action_required": bool(health.get("risk_locked") or risk_level == "CRITICAL"),
            "action_description": top_concern,
            "recent_report_count": len(reports),
            "fill_summary": summarize_fills(load_internal_fills()),
            "model_config_count": len(cfg),
        }

    async def _summary(self, snapshot: dict[str, Any]) -> str:
        prompt = "Create a concise founder morning briefing. Advisory only, no orders, no config mutations."
        result = await self.ai(prompt, snapshot)
        return result.strip()[:1200] if result else f"System health {snapshot['system_health']}; risk {snapshot['risk_level']}; concern: {snapshot['top_concern']}."


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = FirmStateAgent()
    result = asyncio.run(agent.run_once())
    print(json.dumps({"ok": True, "risk_level": result["risk_level"], "path": "void-systems/intelligence/agents/governance/morning_briefing.json"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
