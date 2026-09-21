from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import os
import signal
import sys
import time
import traceback
from abc import ABC, abstractmethod
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from agents.shared.internal_api_client import InternalAPIClient
from agents.shared.memory.memory_manager import MemoryManager
from agents.shared.models.model_config import AGENT_MODEL_CONFIG
from agents.shared.models.model_router import ModelRouter
from agents.shared.telegram_bot import TelegramBot


IST = ZoneInfo("Asia/Kolkata")
AGENTS_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = AGENTS_ROOT.parent.parent
AGENT_LOG_DIR = AGENTS_ROOT / "logs"
MASTER_LOG = AGENT_LOG_DIR / "agents.jsonl"


def load_dotenv(path: Path | str = REPO_ROOT / ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


class AgentBase(ABC):
    # MFT-104: set True on any subclass whose run_once() (directly or via a
    # helper it calls) can reach a real control-plane action --
    # InternalAPIClient.trigger_killswitch/pause_trading/resume_trading/
    # reload_config/cancel_order, or ConfigManager.write_param/
    # write_strategy_params. run_agent_cli()'s --force-real-run refuses to
    # run any agent declaring this True unless
    # --i-accept-control-plane-risk is also passed, per this repo's
    # standing rule: "Never trigger live execution, pause/resume, kill
    # switch, or config reload unless asked for that exact control
    # action" -- asking for one real run is not the same as asking for
    # that action specifically. test_once() (AGENT_TEST_MODE=true) is
    # unaffected: every one of those methods already no-ops under that
    # flag, which is why --test has always been safe for all 45 agents
    # that import run_agent_cli (a 46th, reference_data_agent.py, only
    # mentions the name in a comment -- it has its own bespoke CLI, MFT-005).
    # A dedicated test (test_agent_base_control_plane_audit.py) re-derives
    # this flag from an AST scan of every agent importing run_agent_cli and
    # fails if any file's declared flag disagrees with what its own source
    # can actually reach -- so this cannot silently drift out of date the
    # way a hardcoded list elsewhere in this repo once did.
    TOUCHES_CONTROL_PLANE: bool = False

    def __init__(self, name: str, interval_seconds: int, market_hours_only: bool = True) -> None:
        load_dotenv()
        if "--test" in sys.argv:
            os.environ["AGENT_TEST_MODE"] = "true"
        self.name = name
        self.interval_seconds = max(1, int(interval_seconds))
        self.market_hours_only = market_hours_only
        self.running = False
        self.last_run: float | None = None
        self.error_count = 0
        self.api = InternalAPIClient()
        self.telegram = TelegramBot()
        self.router = ModelRouter()
        self.layer = self.router._get_layer(self.name)
        model_cfg = AGENT_MODEL_CONFIG.get(self.name, {})
        self.mem = (
            MemoryManager(self.name, self.layer, model_cfg.get("memory_types", []))
            if model_cfg.get("use_memory")
            else None
        )
        self.log_path = AGENT_LOG_DIR / f"{self.name}.jsonl"
        AGENT_LOG_DIR.mkdir(parents=True, exist_ok=True)
        self._stop_event = asyncio.Event()

    def now_ns(self) -> int:
        return time.time_ns()

    def log(self, level: str, message: str, **kwargs: Any) -> None:
        record = {
            "ts_ns": self.now_ns(),
            "ts_ist": datetime.now(IST).isoformat(),
            "agent": self.name,
            "level": level.upper(),
            "message": message,
            **kwargs,
        }
        line = json.dumps(record, separators=(",", ":"), ensure_ascii=False)
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
            with MASTER_LOG.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            print(line, file=sys.stderr)

    async def alert(self, message: str, level: str = "INFO") -> None:
        self.log(level, "alert", alert_message=message)
        try:
            await self.telegram.send(f"{self.name}: {message}", level=level)
        except Exception as exc:
            self.log("ERROR", "telegram_alert_failed", error=str(exc))

    async def ai(self, task: str, data: dict[str, Any] | None = None) -> str:
        try:
            return await self.router.call(self.name, task, data)
        except Exception as exc:
            self.log("ERROR", "model_call_failed", error=str(exc))
            return ""

    async def ai_json(self, task: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        raw = await self.ai(task, data)
        cleaned = raw.strip().strip("`").strip()
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except Exception:
            return {}

    def remember(self, key: str, value: Any, importance: int = 1) -> None:
        if self.mem is None:
            self.log("DEBUG", "memory_skipped_for_agent", key=key)
            return
        self.mem.remember(key, value, importance=importance)

    def recall(self, key: str) -> Any:
        if self.mem is None:
            return None
        return self.mem.recall(key)

    def log_event(self, event_type: str, summary: str, context: dict[str, Any]) -> str:
        if self.mem is None:
            self.log("INFO", "event_without_memory", event_type=event_type, summary=summary, context=context)
            return ""
        return self.mem.log_event(event_type, summary, context)

    def is_market_hours(self) -> bool:
        now = datetime.now(IST)
        if now.weekday() >= 5:
            return False
        current = now.time()
        return dtime(9, 0) <= current <= dtime(15, 45)

    def is_pre_open(self) -> bool:
        now = datetime.now(IST)
        if now.weekday() >= 5:
            return False
        return dtime(9, 0) <= now.time() < dtime(9, 15)

    async def _execute_once(self) -> None:
        if self.market_hours_only and not self.is_market_hours():
            self.log("DEBUG", "skipped_outside_market_hours")
            return
        try:
            result = self.run_once()
            if inspect.isawaitable(result):
                await result
            self.last_run = time.time()
            self.error_count = 0
            self.log("DEBUG", "run_once_complete")
        except Exception as exc:
            await self.on_error(exc)

    async def on_error(self, exc: Exception) -> None:
        self.error_count += 1
        self.log(
            "ERROR",
            "agent_error",
            error=str(exc),
            error_type=type(exc).__name__,
            consecutive_errors=self.error_count,
            traceback=traceback.format_exc(limit=8),
        )
        if self.error_count > 5:
            await self.alert(f"{self.error_count} consecutive errors: {exc}", level="CRITICAL")

    async def _run_loop_fallback(self) -> None:
        self.running = True
        self.log("INFO", "agent_started", interval_seconds=self.interval_seconds)
        while self.running and not self._stop_event.is_set():
            await self._execute_once()
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.interval_seconds)
            except asyncio.TimeoutError:
                continue
        self.log("INFO", "agent_stopped")

    async def _run_loop_scheduler(self) -> None:
        try:
            from apscheduler.schedulers.asyncio import AsyncIOScheduler
        except Exception:
            await self._run_loop_fallback()
            return
        self.running = True
        scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")
        scheduler.add_job(self._execute_once, "interval", seconds=self.interval_seconds, max_instances=1)
        scheduler.start()
        self.log("INFO", "agent_started", scheduler="apscheduler", interval_seconds=self.interval_seconds)
        await self._execute_once()
        try:
            await self._stop_event.wait()
        finally:
            scheduler.shutdown(wait=False)
            self.log("INFO", "agent_stopped")

    def start(self) -> None:
        def request_stop(*_: Any) -> None:
            self.stop()

        try:
            signal.signal(signal.SIGTERM, request_stop)
            signal.signal(signal.SIGINT, request_stop)
        except Exception:
            self.log("DEBUG", "signal_handler_install_failed")
        asyncio.run(self._run_loop_scheduler())

    def stop(self) -> None:
        self.running = False
        try:
            self._stop_event.set()
        except Exception:
            self.running = False

    async def test_once(self) -> bool:
        os.environ["AGENT_TEST_MODE"] = "true"
        previous_market_hours_only = self.market_hours_only
        self.market_hours_only = False
        try:
            await self._execute_once()
        finally:
            self.market_hours_only = previous_market_hours_only
        return self.error_count == 0

    async def force_real_once(self) -> bool:
        """MFT-104: the CLI-safe real-execution counterpart to test_once().

        Mirrors test_once()'s shape exactly (bypass market_hours_only for
        one on-demand run, then restore it) but the opposite of its one
        purpose: test_once() FORCES AGENT_TEST_MODE on; this FORCES it off,
        including clearing an inherited AGENT_TEST_MODE=true from the
        calling shell's own environment. Without that explicit pop, an
        operator who still had AGENT_TEST_MODE exported from an earlier
        session would silently get a no-op run while believing they had
        forced a real one -- exactly the kind of false confidence this
        item exists to prevent, not just to add.

        Caller (run_agent_cli) is responsible for refusing this on a
        TOUCHES_CONTROL_PLANE agent unless the operator explicitly accepted
        that risk -- this method itself does not gate on that flag, since
        a caller other than the CLI (a future ops script, say) may have
        its own, differently-scoped confirmation mechanism.
        """
        os.environ.pop("AGENT_TEST_MODE", None)
        previous_market_hours_only = self.market_hours_only
        self.market_hours_only = False
        try:
            await self._execute_once()
        finally:
            self.market_hours_only = previous_market_hours_only
        return self.error_count == 0

    @abstractmethod
    def run_once(self) -> Any:
        raise NotImplementedError


def run_agent_cli(agent: AgentBase) -> None:
    # MFT-104: --once/--run-once above are UNCHANGED and still mean "one
    # SAFE (AGENT_TEST_MODE) run" -- identical to --test, as they always
    # have been. That is a real hazard by itself: two of this repo's own
    # bespoke agent CLIs (reference_data_agent.py, instrument_universe_
    # agent.py) already use "--run-once" for a REAL run, the opposite
    # meaning, because they were written around this exact gap before it
    # was fixed here. Do not rename --once/--run-once to close that
    # inconsistency -- that would be a silent behavior change for every
    # void-systems/infrastructure/ops/scripts/*.sh invocation and CI step that already calls one of
    # these 44 agents with --once expecting the safe run it has always
    # gotten. --force-real-run is deliberately a new, unambiguous name
    # instead of overloading an existing one.
    parser = argparse.ArgumentParser(description=f"Run {agent.name}")
    parser.add_argument("--test", action="store_true", help="Execute one safe run (AGENT_TEST_MODE) and exit")
    parser.add_argument("--once", "--run-once", action="store_true", help="Execute one safe run (AGENT_TEST_MODE) and exit -- identical to --test")
    parser.add_argument(
        "--force-real-run",
        action="store_true",
        help=(
            "Execute ONE REAL (non-test-mode) run outside this agent's normal "
            "scheduled/market-hours gating, then exit -- does not run the daemon "
            "loop. Refused for an agent whose run_once() can reach a real "
            "control-plane action (kill switch, pause/resume, config reload, "
            "order cancel) unless --i-accept-control-plane-risk is also passed."
        ),
    )
    parser.add_argument(
        "--i-accept-control-plane-risk",
        action="store_true",
        help=(
            "Required alongside --force-real-run for an agent whose run_once() "
            "can reach a real control-plane action. Only pass this if you "
            "specifically intend that action (kill switch / pause / resume / "
            "config reload / order cancel) to happen for real."
        ),
    )
    parser.add_argument("--interval", type=int, default=None, help="Override interval seconds")
    args = parser.parse_args()
    if args.interval:
        agent.interval_seconds = max(1, args.interval)
    if args.test or args.once:
        os.environ["AGENT_TEST_MODE"] = "true"
        ok = asyncio.run(agent.test_once())
        raise SystemExit(0 if ok else 1)
    if args.force_real_run:
        if type(agent).TOUCHES_CONTROL_PLANE and not args.i_accept_control_plane_risk:
            print(
                f"refusing: {agent.name} can reach a real control-plane action "
                "(kill switch / pause / resume / config reload / order cancel) "
                "from run_once() -- pass --i-accept-control-plane-risk to force "
                "it anyway",
                file=sys.stderr,
            )
            raise SystemExit(2)
        ok = asyncio.run(agent.force_real_once())
        raise SystemExit(0 if ok else 1)
    agent.start()
