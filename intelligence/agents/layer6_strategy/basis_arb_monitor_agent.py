from __future__ import annotations

import json
import math
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.firm_management import safe_float, write_report
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import read_json


IST = ZoneInfo("Asia/Kolkata")

# MFT-079: matches DEFAULT_REGISTRY's disabled "basis_arb" and the
# dashboard's stat_arb_paper_session "basis_arb" coverage key. No basis-arb
# strategy exists in strategy_factory.h. AGENTS.md already documents this
# agent as advisory-only; "advisory_only" below predates that document and
# is kept, "strategy_constructible" is this task's own DoD field.
STRATEGY_NAME = "basis_arb"


class BasisArbMonitorAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("basis_arb_monitor_agent", 900, market_hours_only=True)
        self.db_path = Path("void-systems/research/data/analytics/basis_arb_history.sqlite")

    async def run_once(self) -> dict:
        health = await self.api.get_health()
        positions = await self.api.get_positions()
        risk = await self.api.get_risk_metrics()
        latency = read_json("void-systems/intelligence/agents/signals/broker_health.json", {})
        dividends = read_json("void-systems/research/data/reference_data/dividends.json", {"events": []})
        cfg = read_json("config.yaml", {})
        stat_cfg = cfg.get("stat_arb", {}).get("basis_arb", {}) if isinstance(cfg, dict) else {}
        rate = safe_float(stat_cfg.get("risk_free_rate"), 0.068)
        basis_rows = self._basis_rows(health, rate)
        self._persist(basis_rows)
        opportunities = sum(1 for row in basis_rows if row["signal_active"])
        numeric_rows = [row for row in basis_rows if isinstance(row.get("net_edge_available"), (int, float))]
        avg_edge = sum(row["net_edge_available"] for row in numeric_rows) / max(1, len(numeric_rows))
        large_divs = self._large_dividend_alerts(dividends)
        state = {
            "generated_at": datetime.now(IST).isoformat(),
            "status": "OK",
            "current_basis": basis_rows,
            "opportunities_today": opportunities,
            "avg_edge_captured": avg_edge,
            "basis_capture_vs_expected_pct": self._capture_ratio(),
            "order_ack_latency_ms": (
                latency.get("avg_api_response_ms")
                or (
                    float(((health.get("latency") or {}).get("gateway") or {}).get("avg_us", 0)) / 1000.0
                    if ((health.get("latency") or {}).get("gateway") or {}).get("avg_us") is not None
                    else (health.get("order_ack_delay_ms") or 0.0)
                )
            ),
            "large_dividend_alerts": large_divs,
            "positions_seen": len(positions) if isinstance(positions, list) else len(positions or {}),
            "risk_snapshot": risk if isinstance(risk, dict) else {},
            "advisory_only": True,
            "strategy": STRATEGY_NAME,
            "strategy_constructible": is_constructible(STRATEGY_NAME),
        }
        path = write_report("void-systems/intelligence/agents/signals/basis_arb_state.json", state)
        if large_divs:
            await self.alert(f"Basis arb dividend calendar: {len(large_divs)} large ex-dividend events within 2 days", "WARNING")
        if state["basis_capture_vs_expected_pct"] and state["basis_capture_vs_expected_pct"] < 80:
            await self.alert("Basis capture below 80 percent of expected; review slippage and fill quality", "WARNING")
        self.log("INFO", "basis_arb_state_written", path=str(path), opportunities=opportunities, avg_edge=avg_edge)
        return state

    def _basis_rows(self, health: dict, risk_free_rate: float) -> list[dict]:
        instruments = health.get("instruments", {}) if isinstance(health, dict) else {}
        rows = []
        now = datetime.now(IST)
        for underlying in ("NIFTY", "BANKNIFTY"):
            spot = self._find_price(instruments, underlying)
            fut = self._find_price(instruments, f"{underlying} FUT")
            if spot <= 0 or fut <= 0:
                rows.append({"underlying": underlying, "status": "WAITING_FOR_FEED", "signal_active": False})
                continue
            expiry = now + timedelta(days=7)
            days = max(0.0, (expiry - now).total_seconds() / 86400.0)
            fair_basis = spot * risk_free_rate * days / 365.0
            fair = spot + fair_basis
            deviation = fut - fair
            min_edge = max(0.5, fut * 0.00015)
            rows.append({
                "underlying": underlying,
                "spot": spot,
                "future": fut,
                "fair_basis": fair_basis,
                "fair_futures": fair,
                "basis_deviation": deviation,
                "signal_strength": abs(deviation) / min_edge if min_edge else 0.0,
                "net_edge_available": abs(deviation) - min_edge,
                "signal_active": abs(deviation) > min_edge,
                "direction": "BUY_FUTURES" if deviation < 0 else "SELL_FUTURES",
            })
        return rows

    def _find_price(self, instruments: object, token: str) -> float:
        if isinstance(instruments, dict):
            for key, row in instruments.items():
                if token in str(key).upper() or token in str(row).upper():
                    if isinstance(row, dict):
                        return safe_float(row.get("ltp") or row.get("last_price") or row.get("mid"))
        return 0.0

    def _persist(self, rows: list[dict]) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS basis_history(ts_ns INTEGER, underlying TEXT, fair REAL, future REAL, deviation REAL, active INTEGER)"
            )
            for row in rows:
                if row.get("status") == "WAITING_FOR_FEED":
                    continue
                conn.execute(
                    "INSERT INTO basis_history VALUES(?,?,?,?,?,?)",
                    (time.time_ns(), row["underlying"], row["fair_futures"], row["future"], row["basis_deviation"], int(row["signal_active"])),
                )

    def _capture_ratio(self) -> float:
        fills = Path("logs/trades.log")
        if not fills.exists():
            return 0.0
        expected = []
        captured = []
        for line in fills.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]:
            try:
                row = json.loads(line)
            except Exception:
                continue
            if "basis" not in str(row).lower():
                continue
            expected.append(abs(safe_float(row.get("expected_edge"))))
            captured.append(abs(safe_float(row.get("captured_edge") or row.get("pnl"))))
        return 100.0 * sum(captured) / sum(expected) if sum(expected) else 0.0

    def _large_dividend_alerts(self, payload: dict) -> list[dict]:
        out = []
        now = datetime.now(IST)
        for event in payload.get("events", []) if isinstance(payload, dict) else []:
            try:
                ex_date = datetime.fromisoformat(str(event.get("ex_date"))).replace(tzinfo=IST)
            except Exception:
                continue
            amount = safe_float(event.get("amount"))
            weight = safe_float(event.get("index_weight"))
            if 0 <= (ex_date - now).total_seconds() <= 2 * 86400 and amount * weight > 0.5:
                out.append(event)
        return out


if __name__ == "__main__":
    run_agent_cli(BasisArbMonitorAgent())
