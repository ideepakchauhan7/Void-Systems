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
from agents.shared.firm_management import load_recent_reports, read_json, safe_float, simple_sharpe, today_ist, write_report


class CapitalDecisionSupportAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("capital_decision_support_agent", 24 * 60 * 60, market_hours_only=False)

    async def run_once(self) -> dict[str, Any]:
        pnl = await self.api.get_pnl()
        risk = await self.api.get_risk_metrics()
        regime = read_json("void-systems/intelligence/agents/signals/market_regime.json", {})
        reports = load_recent_reports("void-systems/intelligence/agents/reports/daily_*.json", days=45)
        strategies: dict[str, list[float]] = {}
        for row in reports:
            data = row.get("data", {})
            strategy = str(data.get("strategy") or "firm")
            capital = max(1.0, safe_float(data.get("capital") or 1_000_000))
            strategies.setdefault(strategy, []).append(safe_float(data.get("net_pnl") or data.get("pnl")) / capital)
        total_capital = safe_float(risk.get("available_margin") or pnl.get("capital") or pnl.get("portfolio_value") or 0.0)
        if total_capital <= 0:
            total_capital = 1_000_000.0
        allocations = {}
        active = list(strategies) or ["market_making", "stat_arb", "momentum", "cash_futures_arb"]
        base_pct = max(5.0, min(40.0, 100.0 / max(1, len(active))))
        for strategy in active:
            sharpe = simple_sharpe(strategies.get(strategy, []))
            rec = base_pct
            reason = "baseline allocation"
            if sharpe > 1:
                rec = min(40.0, base_pct + 5.0)
                reason = "positive rolling sharpe"
            elif sharpe < 0:
                rec = max(5.0, base_pct - 10.0)
                reason = "weak rolling sharpe"
            allocations[strategy] = {"current_pct": base_pct, "recommended_pct": rec, "change_reason": reason}
        if str(regime.get("regime", "")).upper() in {"HIGH_VOL", "EVENT_DRIVEN"}:
            for row in allocations.values():
                row["recommended_pct"] = round(row["recommended_pct"] * 0.7, 2)
                row["change_reason"] += "; high-vol reduction"
        payload = {
            "date": today_ist(),
            "total_capital": total_capital,
            "recommended_allocation": allocations,
            "reserve_cash_pct": 30.0,
            "new_strategy_trial_budget": total_capital * 0.05,
            "confidence": "medium" if reports else "low",
            "requires_your_approval": True,
            "market_regime": regime,
        }
        model = await self.ai("Review this capital allocation advisory and improve only the reasons. Do not auto-apply.", payload)
        if model:
            payload["model_advisory"] = model[:2000]
        path = write_report("void-systems/intelligence/agents/governance/capital_advisory.json", payload)
        self.log("INFO", "capital_advisory_written", path=str(path))
        return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    result = asyncio.run(CapitalDecisionSupportAgent().run_once())
    print(json.dumps({"ok": True, "strategies": len(result["recommended_allocation"]), "path": "void-systems/intelligence/agents/governance/capital_advisory.json"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
