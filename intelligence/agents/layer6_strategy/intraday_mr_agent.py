from __future__ import annotations

import json
import math
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.firm_management import safe_float, write_report
from agents.shared.strategy_capability import is_constructible


IST = ZoneInfo("Asia/Kolkata")

# MFT-079: matches DEFAULT_REGISTRY's disabled "intraday_mr" and the
# dashboard's stat_arb_paper_session "intraday_mr" coverage key. No
# intraday mean-reversion strategy exists in strategy_factory.h.
# "advisory_only" below predates AGENTS.md's own documentation of this
# agent as advisory; "strategy_constructible" is this task's DoD field.
STRATEGY_NAME = "intraday_mr"


class IntradayMRAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("intraday_mr_agent", 1800, market_hours_only=True)

    async def run_once(self) -> dict:
        trades = self._load_strategy_trades()
        metrics = self._metrics(trades)
        profile_status = self._volume_profile_status()
        ofi_accuracy = self._ofi_accuracy(trades)
        degradation = metrics["trade_count"] >= 20 and metrics["win_rate"] < 0.52
        state = {
            "generated_at": datetime.now(IST).isoformat(),
            "strategy": "intraday_mr",
            "trade_count": metrics["trade_count"],
            "win_rate": metrics["win_rate"],
            "avg_reversion_time_seconds": metrics["avg_reversion_time_seconds"],
            "avg_slippage": metrics["avg_slippage"],
            "intraday_sharpe": metrics["intraday_sharpe"],
            "volume_profile_status": profile_status,
            "ofi_accuracy": ofi_accuracy,
            "ofi_filter_enabled": ofi_accuracy >= 0.54 or metrics["trade_count"] < 20,
            "entry_threshold_multiplier": 1.2 if profile_status == "NEWS_DAY_PROFILE" else 1.0,
            "degradation_detected": degradation,
            "advisory_only": True,
            "strategy": STRATEGY_NAME,
            "strategy_constructible": is_constructible(STRATEGY_NAME),
        }
        path = write_report("void-systems/intelligence/agents/signals/intraday_mr_state.json", state)
        if degradation:
            await self.alert("Intraday MR degradation: win rate below 52 percent over 20 trades", "WARNING")
        self.log("INFO", "intraday_mr_state_written", path=str(path), trade_count=metrics["trade_count"], win_rate=metrics["win_rate"])
        return state

    def _load_strategy_trades(self) -> list[dict]:
        path = Path("logs/trades.log")
        if not path.exists():
            return []
        rows = []
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()[-2000:]:
            try:
                row = json.loads(line)
            except Exception:
                continue
            if "intraday_mr" in json.dumps(row).lower():
                rows.append(row)
        return rows

    def _metrics(self, trades: list[dict]) -> dict:
        pnls = [safe_float(row.get("pnl") or row.get("pnl_inr") or row.get("realized_pnl")) for row in trades]
        wins = [p for p in pnls if p > 0]
        reversion_times = [safe_float(row.get("time_to_target_seconds")) for row in trades if row.get("time_to_target_seconds") is not None]
        slippages = [safe_float(row.get("slippage_vs_expected")) for row in trades if row.get("slippage_vs_expected") is not None]
        mean = sum(pnls) / len(pnls) if pnls else 0.0
        var = sum((p - mean) ** 2 for p in pnls) / max(1, len(pnls) - 1)
        sharpe = mean / math.sqrt(var) * math.sqrt(252) if var > 0 else 0.0
        return {
            "trade_count": len(trades),
            "win_rate": len(wins) / len(pnls) if pnls else 0.0,
            "avg_reversion_time_seconds": sum(reversion_times) / len(reversion_times) if reversion_times else 0.0,
            "avg_slippage": sum(slippages) / len(slippages) if slippages else 0.0,
            "intraday_sharpe": sharpe,
        }

    def _volume_profile_status(self) -> str:
        path = Path("void-systems/research/data/analytics/intraday_volume_profile.json")
        if not path.exists():
            return "MISSING_PROFILE"
        try:
            data = json.loads(path.read_text())
            today = safe_float(data.get("today_profile_deviation_pct"))
            return "NEWS_DAY_PROFILE" if today > 30 else "NORMAL"
        except Exception:
            return "MALFORMED_PROFILE"

    def _ofi_accuracy(self, trades: list[dict]) -> float:
        rows = [row for row in trades if row.get("ofi_correct") is not None]
        if not rows:
            return 0.0
        return sum(1 for row in rows if bool(row.get("ofi_correct"))) / len(rows)


if __name__ == "__main__":
    run_agent_cli(IntradayMRAgent())
