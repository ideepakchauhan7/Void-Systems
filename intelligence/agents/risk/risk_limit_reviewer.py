from __future__ import annotations

import argparse
import asyncio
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
from agents.shared.firm_management import load_recent_reports, read_jsonl, safe_float, today_ist, write_report
from agents.shared.utils import read_json


IST = ZoneInfo("Asia/Kolkata")


class RiskLimitReviewer(AgentBase):
    def __init__(self) -> None:
        super().__init__("risk_limit_reviewer", 30 * 24 * 60 * 60, market_hours_only=False)
        self.config_manager = ConfigManager()

    async def run_once(self) -> dict[str, Any]:
        data = self._collect()
        recommendation = await self._recommend(data)
        payload = {
            "date": today_ist(),
            "generated_at": datetime.now(IST).isoformat(),
            "current_limits": data["current_limits"],
            "observations": data["observations"],
            "recommended_limits": recommendation.get("recommended_limits", {}),
            "rationale": recommendation.get("rationale", "Review generated from recent risk and performance evidence."),
            "risk_posture": recommendation.get("risk_posture", "CONSERVATIVE"),
            "requires_your_approval": True,
            "auto_applied": False,
        }
        path = write_report(f"void-systems/intelligence/agents/proposals/risk_limits_{today_ist(compact=True)}.json", payload)
        self.log("INFO", "risk_limit_review_written", path=str(path))
        if os.getenv("AGENT_TEST_MODE") != "true":
            await self.alert("Risk limit review ready for approval", "INFO")
        return payload

    def _collect(self) -> dict[str, Any]:
        cfg = self.config_manager.read()
        daily_reports = load_recent_reports("void-systems/intelligence/agents/reports/daily_*.json", days=35)
        var_reports = load_recent_reports("void-systems/intelligence/agents/reports/var_*.json", days=35)
        risk_events = read_jsonl("logs/risk.log", limit=2000) + read_jsonl("void-systems/intelligence/agents/logs/pnl_risk_agent.jsonl", limit=1000)
        dll = safe_float(cfg.get("max_daily_loss_limit") or cfg.get("daily_loss_limit") or os.getenv("MAX_DAILY_LOSS_LIMIT") or 0)
        current_limits = {
            "daily_loss_limit": dll,
            "max_order_size": cfg.get("max_order_size"),
            "max_position_notional": cfg.get("max_position_notional"),
            "min_margin_threshold": cfg.get("upstox_min_available_margin") or os.getenv("MIN_MARGIN_THRESHOLD"),
        }
        losses = [safe_float(r.get("data", {}).get("net_pnl") or r.get("data", {}).get("pnl") or r.get("data", {}).get("daily_pnl")) for r in daily_reports]
        hit_count = len([x for x in losses if dll > 0 and x < -0.8 * dll])
        var99 = max([safe_float(r.get("data", {}).get("var_99_pct")) for r in var_reports] or [0.0])
        near_misses = len([r for r in risk_events if "near" in str(r).lower() or "breach" in str(r).lower()])
        return {
            "current_limits": current_limits,
            "observations": {
                "reports_analyzed": len(daily_reports),
                "dll_near_hits_30d": hit_count,
                "max_var_99_pct_30d": var99,
                "risk_near_misses": near_misses,
                "recent_risk_event_count": len(risk_events),
            },
            "latest_compliance": read_json(f"void-systems/intelligence/agents/reports/compliance_{today_ist(compact=True)}.json", {}),
        }

    async def _recommend(self, data: dict[str, Any]) -> dict[str, Any]:
        raw = await self.ai_json(
            "Given 30-day risk metrics and current limits, recommend conservative limit adjustments. Output JSON with recommended_limits, rationale, risk_posture.",
            data,
        )
        if raw:
            return raw
        current = dict(data["current_limits"])
        observations = data["observations"]
        recommended = dict(current)
        dll = safe_float(current.get("daily_loss_limit"))
        if dll > 0 and safe_float(observations.get("dll_near_hits_30d")) >= 2:
            recommended["daily_loss_limit"] = round(dll * 0.85, 2)
        if safe_float(observations.get("max_var_99_pct_30d")) > 3.0:
            recommended["position_limit_bias"] = "reduce gross exposure until VaR normalizes"
        return {
            "recommended_limits": recommended,
            "rationale": "Conservative fallback review. Reduce risk where DLL near-hits or VaR pressure appeared.",
            "risk_posture": "CONSERVATIVE",
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = RiskLimitReviewer()
    result = asyncio.run(agent.run_once())
    print(json.dumps({"ok": True, "path": f"void-systems/intelligence/agents/proposals/risk_limits_{today_ist(compact=True)}.json", "auto_applied": result["auto_applied"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
