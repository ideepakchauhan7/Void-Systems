from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.config_manager import ConfigManager
from agents.shared.firm_management import api_snapshot, latest_file, read_jsonl, safe_float, today_ist, write_report
from agents.shared.utils import read_json, write_json


IST = ZoneInfo("Asia/Kolkata")


class SessionManager(AgentBase):
    def __init__(self) -> None:
        super().__init__("session_manager", 60, market_hours_only=False)
        self.config_manager = ConfigManager()
        self.state_path = Path("void-systems/intelligence/agents/signals/session_state.json")
        self.holiday_calendar_path = Path("void-systems/research/data/universe/nse_holidays.json")

    def _load_holidays(self) -> set[str]:
        if not self.holiday_calendar_path.exists():
            return set()
        try:
            data = read_json(self.holiday_calendar_path, {})
            holidays = data.get("holidays", [])
            if isinstance(holidays, list):
                return set(str(h) for h in holidays)
        except Exception:
            pass
        return set()

    async def run_once(self) -> dict[str, Any]:
        now = datetime.now(IST)
        phase = self._phase(now)
        state = read_json(self.state_path, {})
        completed = set(state.get("completed_actions", [])) if isinstance(state, dict) else set()
        checks = await self._build_checks(phase)
        actions: list[str] = []

        if phase == "PRE_MARKET":
            actions.extend(await self._pre_market_actions(now, checks, completed))
        elif phase == "PRE_CLOSE":
            actions.extend(await self._pre_close_actions(now, checks, completed))
        elif phase == "POST_MARKET":
            actions.extend(await self._post_market_actions(now, checks, completed))
        elif phase == "CLOSED":
            actions.extend(await self._closed_actions(now, completed))

        completed.update(actions)
        payload = {
            "date": today_ist(),
            "updated_at": now.isoformat(),
            "phase": phase,
            "checks": checks,
            "completed_actions": sorted(completed),
            "go_for_open": checks.get("go_for_open", False),
            "action_required": not checks.get("go_for_open", False) and phase == "PRE_MARKET",
        }
        write_report(self.state_path, payload)
        self.log("INFO", "session_state_updated", phase=phase, go_for_open=payload["go_for_open"], actions=actions)
        return payload

    def _phase(self, now: datetime) -> str:
        if now.weekday() >= 5:
            return "WEEKEND"
        date_str = now.strftime("%Y-%m-%d")
        if date_str in self._load_holidays():
            return "CLOSED"
        current = now.time()
        if dtime(9, 0) <= current < dtime(9, 15):
            return "PRE_MARKET"
        if dtime(9, 15) <= current < dtime(15, 15):
            return "MARKET"
        if dtime(15, 15) <= current < dtime(15, 30):
            return "PRE_CLOSE"
        if dtime(15, 30) <= current < dtime(16, 30):
            return "POST_MARKET"
        return "CLOSED"

    async def _build_checks(self, phase: str) -> dict[str, Any]:
        snapshot = await api_snapshot()
        cfg = self.config_manager.read()
        risk = snapshot.get("risk", {})
        health = snapshot.get("health", {})
        pnl = snapshot.get("pnl", {})
        min_margin = safe_float(cfg.get("upstox_min_available_margin") or os.getenv("MIN_MARGIN_THRESHOLD") or 0)
        available_margin = safe_float(risk.get("available_margin") or risk.get("margin_available") or pnl.get("available_margin"))
        heartbeat = self._heartbeat_age()
        macro_events = read_json("void-systems/intelligence/agents/signals/macro_events.json", {})
        regime = read_json("void-systems/intelligence/agents/signals/market_regime.json", {})
        agent_rows = read_jsonl("void-systems/intelligence/agents/logs/agents.jsonl", limit=500)
        recent_errors = len([r for r in agent_rows if str(r.get("level", "")).upper() in {"ERROR", "CRITICAL"}])
        market_data_age = self._latest_tick_age()
        open_orders = len(snapshot.get("orders", []))
        go = (
            bool(health.get("ok", True))
            and available_margin >= min_margin
            and heartbeat < 60
            and recent_errors < 25
            and (phase != "PRE_MARKET" or market_data_age < 600)
        )
        return {
            "phase": phase,
            "health_ok": bool(health.get("ok", True)),
            "available_margin": available_margin,
            "min_required_margin": min_margin,
            "heartbeat_age_s": heartbeat,
            "market_data_age_s": market_data_age,
            "recent_agent_errors": recent_errors,
            "open_orders": open_orders,
            "regime": regime.get("regime") or regime.get("market_regime") or "UNKNOWN",
            "macro_events_loaded": bool(macro_events),
            "go_for_open": go,
        }

    def _heartbeat_age(self) -> float:
        heartbeat = Path("/tmp/trading_heartbeat")
        if not heartbeat.exists():
            return 999999.0
        try:
            text = heartbeat.read_text(encoding="utf-8", errors="ignore").strip()
            ts = safe_float(text)
            if ts > 1_000_000_000:
                return max(0.0, time.time() - ts)
        except Exception:
            pass
        try:
            return max(0.0, time.time() - heartbeat.stat().st_mtime)
        except Exception:
            return 999999.0

    def _latest_tick_age(self) -> float:
        latest = latest_file("void-systems/research/data/market_data/full_universe_live_ticks/**/ticks.jsonl")
        if latest is None:
            latest = latest_file("logs/market_data*.log")
        if latest is None:
            return 999999.0 if os.getenv("AGENT_TEST_MODE") != "true" else 0.0
        try:
            return max(0.0, time.time() - latest.stat().st_mtime)
        except Exception:
            return 999999.0

    async def _pre_market_actions(self, now: datetime, checks: dict[str, Any], completed: set[str]) -> list[str]:
        actions: list[str] = []
        minute_key = now.strftime("%Y%m%d")
        if now.time() >= dtime(9, 6) and f"{minute_key}:hermes_smoke" not in completed:
            # MFT-116: SessionManager's production entry is always the
            # orchestrator's own daemon loop (this class is only imported
            # and driven from void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py),
            # which start_agent_orchestrator.sh launches under
            # .venv/bin/python (MFT-112) -- sys.executable is therefore
            # the interpreter already running this code.
            ok = await self._run_script([sys.executable, "void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py", "--test"], timeout=60)
            actions.append(f"{minute_key}:hermes_smoke")
            checks["hermes_smoke_ok"] = ok
        if now.time() >= dtime(9, 10) and f"{minute_key}:go_no_go" not in completed:
            self.config_manager.write_param("session", "go_for_open", bool(checks.get("go_for_open")))
            self.config_manager.write_param("session", "go_no_go_reason", self._go_no_go_reason(checks))
            actions.append(f"{minute_key}:go_no_go")
        if now.time() >= dtime(9, 14) and f"{minute_key}:pre_market_alert" not in completed:
            level = "INFO" if checks.get("go_for_open") else "WARNING"
            await self.alert(f"Pre-market complete. {'GO' if checks.get('go_for_open') else 'NO-GO'}: {self._go_no_go_reason(checks)}", level)
            actions.append(f"{minute_key}:pre_market_alert")
        return actions

    async def _pre_close_actions(self, now: datetime, checks: dict[str, Any], completed: set[str]) -> list[str]:
        actions: list[str] = []
        day = now.strftime("%Y%m%d")
        if now.time() >= dtime(15, 15) and f"{day}:pre_close_alert_1515" not in completed:
            await self.alert("15 minutes to close. Monitoring square-off readiness.", "INFO")
            actions.append(f"{day}:pre_close_alert_1515")
        if now.time() >= dtime(15, 20) and f"{day}:flatten_signal" not in completed:
            write_json("void-systems/intelligence/agents/signals/eod_flatten_advisory.json", {"date": today_ist(), "created_at": now.isoformat(), "flatten_if_configured": True, "source": self.name})
            actions.append(f"{day}:flatten_signal")
        if now.time() >= dtime(15, 25) and f"{day}:squareoff_check" not in completed:
            level = "INFO" if checks.get("open_orders", 0) == 0 else "WARNING"
            await self.alert(f"Square-off check: open_orders={checks.get('open_orders', 0)} heartbeat_age_s={checks.get('heartbeat_age_s'):.1f}", level)
            actions.append(f"{day}:squareoff_check")
        return actions

    async def _post_market_actions(self, now: datetime, checks: dict[str, Any], completed: set[str]) -> list[str]:
        actions: list[str] = []
        day = now.strftime("%Y%m%d")
        if f"{day}:block_new_orders" not in completed:
            self.config_manager.write_param("session", "new_orders_allowed", False)
            actions.append(f"{day}:block_new_orders")
        # MFT-116: same reasoning as the hermes_smoke launch above -- this
        # method only runs as part of the orchestrator's own daemon loop,
        # always under .venv/bin/python, so sys.executable is what must
        # launch every one of these EOD-sequence subprocesses too.
        schedule = [
            (dtime(15, 35), "positions_snapshot", [sys.executable, "void-systems/intelligence/agents/trading/session_manager.py", "--snapshot-eod"]),
            (dtime(15, 40), "reconciliation", [sys.executable, "void-systems/infrastructure/ops/reconciliation/full_reconcile.py", "--run-once"]),
            (dtime(15, 45), "reporting", [sys.executable, "void-systems/intelligence/agents/layer9_operations/reporting_agent.py", "--test"]),
            (dtime(16, 0), "performance_attribution", [sys.executable, "void-systems/intelligence/agents/layer8_portfolio/performance_attribution_agent.py", "--test"]),
            (dtime(16, 15), "compliance", [sys.executable, "void-systems/infrastructure/ops/compliance/sebi_monitor.py", "--run-once"]),
        ]
        for threshold, name, cmd in schedule:
            key = f"{day}:{name}"
            if now.time() >= threshold and key not in completed:
                ok = await self._run_script(cmd, timeout=120)
                checks[f"{name}_trigger_ok"] = ok
                actions.append(key)
        if now.time() >= dtime(16, 30) and f"{day}:eod_shutdown_signal" not in completed:
            write_json("void-systems/intelligence/agents/signals/eod_shutdown_ready.json", {"date": today_ist(), "created_at": now.isoformat(), "ready": True, "source": self.name})
            actions.append(f"{day}:eod_shutdown_signal")
        return actions

    async def _closed_actions(self, now: datetime, completed: set[str]) -> list[str]:
        day = now.strftime("%Y%m%d")
        if f"{day}:closed_state" in completed:
            return []
        self.config_manager.write_param("session", "new_orders_allowed", False)
        return [f"{day}:closed_state"]

    def _go_no_go_reason(self, checks: dict[str, Any]) -> str:
        failures = []
        if not checks.get("health_ok"):
            failures.append("health endpoint not green")
        if safe_float(checks.get("available_margin")) < safe_float(checks.get("min_required_margin")):
            failures.append("margin below requirement")
        if safe_float(checks.get("heartbeat_age_s")) >= 60:
            failures.append("heartbeat stale")
        if safe_float(checks.get("market_data_age_s")) >= 600:
            failures.append("market data stale")
        if safe_float(checks.get("recent_agent_errors")) >= 25:
            failures.append("agent error rate elevated")
        return "GO" if not failures else "; ".join(failures)

    async def _run_script(self, cmd: list[str], timeout: float) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        try:
            proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return proc.returncode == 0
        except Exception as exc:
            self.log("ERROR", "managed_script_failed", cmd=cmd, error=str(exc))
            return False

    async def snapshot_eod(self) -> dict[str, Any]:
        snapshot = await api_snapshot()
        payload = {"date": today_ist(), "created_at": datetime.now(IST).isoformat(), **snapshot}
        write_report(f"void-systems/research/data/eod/session_snapshot_{today_ist(compact=True)}.json", payload)
        return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--snapshot-eod", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = SessionManager()
    if args.snapshot_eod:
        result = asyncio.run(agent.snapshot_eod())
    else:
        result = asyncio.run(agent.run_once())
    print(json.dumps({"ok": True, "phase": result.get("phase", "snapshot"), "path": str(agent.state_path)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
