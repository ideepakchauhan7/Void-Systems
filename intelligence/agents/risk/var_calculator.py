from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.firm_management import api_snapshot, pctile, rolling_returns_from_daily_reports, safe_float, simple_sharpe, today_ist, write_report


IST = ZoneInfo("Asia/Kolkata")


class VaRCalculator(AgentBase):
    def __init__(self) -> None:
        super().__init__("var_calculator", 12 * 60 * 60, market_hours_only=False)

    async def run_once(self) -> dict[str, Any]:
        snapshot = await api_snapshot()
        returns = rolling_returns_from_daily_reports(252)
        if os.getenv("AGENT_TEST_MODE") == "true" and len(returns) < 20:
            returns = self._synthetic_returns()
        capital = self._capital(snapshot)
        hist = self._historical_var(returns, capital)
        param = self._parametric_var(returns, capital)
        positions = self._positions(snapshot)
        component = self._component_var(positions, hist["var_99_inr"])
        stress = self._stress_scenarios(positions, capital)
        payload = {
            "date": today_ist(),
            "generated_at": datetime.now(IST).isoformat(),
            "capital": capital,
            "sample_days": len(returns),
            "portfolio_sharpe": simple_sharpe(returns),
            **hist,
            **param,
            "component_var_pct": component,
            "stress_scenarios": stress,
            "alert_level": self._alert_level(hist["var_99_pct"]),
        }
        report_path = write_report(f"void-systems/intelligence/agents/reports/var_{today_ist(compact=True)}.json", payload)
        self._append_history(payload)
        self.log("INFO", "var_report_written", path=str(report_path), var_99_pct=payload["var_99_pct"], alert_level=payload["alert_level"])
        if payload["alert_level"] != "INFO" and os.getenv("AGENT_TEST_MODE") != "true":
            await self.alert(f"VaR 99% {payload['var_99_pct']:.2f}% of capital", payload["alert_level"])
        return payload

    def _synthetic_returns(self) -> list[float]:
        return [math.sin(i / 7.0) * 0.002 + (i % 5 - 2) * 0.0004 for i in range(252)]

    def _capital(self, snapshot: dict[str, Any]) -> float:
        pnl = snapshot.get("pnl", {})
        risk = snapshot.get("risk", {})
        return max(1.0, safe_float(pnl.get("capital") or pnl.get("portfolio_value") or risk.get("capital") or risk.get("gross_exposure") or 1_000_000.0))

    def _positions(self, snapshot: dict[str, Any]) -> list[dict[str, Any]]:
        data = snapshot.get("positions", {})
        rows = data.get("positions", data if isinstance(data, list) else [])
        return rows if isinstance(rows, list) else []

    def _historical_var(self, returns: list[float], capital: float) -> dict[str, float]:
        clean = sorted(r for r in returns if math.isfinite(r))
        if not clean:
            return {"var_95_pct": 0.0, "var_99_pct": 0.0, "var_95_inr": 0.0, "var_99_inr": 0.0}
        r5 = pctile(clean, 0.05)
        r1 = pctile(clean, 0.01)
        var95 = max(0.0, -r5)
        var99 = max(0.0, -r1)
        return {"var_95_pct": var95 * 100.0, "var_99_pct": var99 * 100.0, "var_95_inr": var95 * capital, "var_99_inr": var99 * capital}

    def _parametric_var(self, returns: list[float], capital: float) -> dict[str, float]:
        if len(returns) < 2:
            return {"var_parametric_95_pct": 0.0, "var_parametric_99_pct": 0.0, "var_parametric_95_inr": 0.0, "var_parametric_99_inr": 0.0}
        mu = statistics.mean(returns)
        sigma = statistics.pstdev(returns)
        var95 = max(0.0, -(mu - 1.645 * sigma))
        var99 = max(0.0, -(mu - 2.326 * sigma))
        return {
            "var_parametric_95_pct": var95 * 100.0,
            "var_parametric_99_pct": var99 * 100.0,
            "var_parametric_95_inr": var95 * capital,
            "var_parametric_99_inr": var99 * capital,
        }

    def _component_var(self, positions: list[dict[str, Any]], total_var: float) -> dict[str, float]:
        notionals: dict[str, float] = {}
        total_notional = 0.0
        for row in positions:
            strategy = str(row.get("strategy") or row.get("strategy_name") or "unattributed")
            value = abs(safe_float(row.get("notional") or row.get("value") or safe_float(row.get("qty") or row.get("quantity")) * safe_float(row.get("ltp") or row.get("price"))))
            notionals[strategy] = notionals.get(strategy, 0.0) + value
            total_notional += value
        if total_notional <= 0:
            return {}
        return {strategy: round(value / total_notional * 100.0, 3) for strategy, value in sorted(notionals.items())}

    def _stress_scenarios(self, positions: list[dict[str, Any]], capital: float) -> dict[str, dict[str, float]]:
        notional = sum(abs(safe_float(row.get("notional") or row.get("value") or 0)) for row in positions)
        if notional <= 0:
            notional = capital
        scenarios = {
            "nifty_flash_crash_minus_5pct": -0.05 * notional,
            "vix_spike_15_to_35": -0.018 * notional,
            "rbi_surprise_hike_50bps": -0.012 * notional,
            "fii_selloff_5000cr": -0.02 * notional,
            "options_iv_doubles": -0.015 * notional,
        }
        return {name: {"estimated_pnl_impact_inr": value, "impact_pct_capital": value / capital * 100.0} for name, value in scenarios.items()}

    def _alert_level(self, var_99_pct: float) -> str:
        if var_99_pct > 5.0:
            return "CRITICAL"
        if var_99_pct > 3.0:
            return "WARNING"
        return "INFO"

    def _append_history(self, payload: dict[str, Any]) -> None:
        path = Path("void-systems/research/data/analytics/var_history.csv")
        path.parent.mkdir(parents=True, exist_ok=True)
        exists = path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["date", "capital", "var_95_pct", "var_99_pct", "var_95_inr", "var_99_inr", "alert_level"])
            if not exists:
                writer.writeheader()
            writer.writerow({key: payload.get(key) for key in writer.fieldnames})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = VaRCalculator()
    result = asyncio.run(agent.run_once())
    print(json.dumps({"ok": True, "var_99_pct": result["var_99_pct"], "path": f"void-systems/intelligence/agents/reports/var_{today_ist(compact=True)}.json"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
