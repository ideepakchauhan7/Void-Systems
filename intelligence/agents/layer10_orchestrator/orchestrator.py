from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
import time
import urllib.request
import httpx
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "intelligence"))
sys.path.insert(0, str(REPO_ROOT / "research"))

from agents.layer1_infrastructure.clock_sync_agent import ClockSyncAgent
from agents.layer1_infrastructure.dead_mans_switch_agent import DeadMansSwitchAgent
from agents.layer1_infrastructure.log_management_agent import LogManagementAgent
from agents.layer1_infrastructure.network_monitor_agent import NetworkMonitorAgent
from agents.layer1_infrastructure.system_health_agent import SystemHealthAgent
from agents.layer2_connectivity.auth_token_agent import AuthTokenAgent
from agents.layer2_connectivity.broker_api_agent import BrokerAPIAgent
from agents.layer2_connectivity.feed_health_agent import FeedHealthAgent
from agents.layer2_connectivity.order_gateway_monitor_agent import OrderGatewayMonitorAgent
from agents.layer3_data.alternative_data_agent import AlternativeDataAgent
from agents.layer3_data.historical_data_agent import HistoricalDataAgent
from agents.layer3_data.macro_data_agent import MacroDataAgent
from agents.layer3_data.market_data_agent import MarketDataAgent
from agents.layer3_data.reference_data_agent import ReferenceDataAgent
from agents.layer4_risk.kill_switch_agent import KillSwitchAgent
from agents.layer4_risk.market_risk_agent import MarketRiskAgent
from agents.layer4_risk.pnl_risk_agent import PnLRiskAgent
from agents.layer4_risk.pretrade_risk_agent import PretradeRiskAgent
from agents.layer4_risk.realtime_exposure_agent import RealtimeExposureAgent
from agents.layer5_execution.fill_analysis_agent import FillAnalysisAgent
from agents.layer5_execution.order_management_agent import OrderManagementAgent
from agents.layer5_execution.position_reconciliation_agent import PositionReconciliationAgent
from agents.layer5_execution.smart_order_routing_agent import SmartOrderRoutingAgent
from agents.layer6_strategy.arbitrage_agent import ArbitrageAgent
from agents.layer6_strategy.market_making_agent import MarketMakingAgent
from agents.layer6_strategy.momentum_agent import MomentumAgent
from agents.layer6_strategy.options_strategy_agent import OptionsStrategyAgent
from agents.layer6_strategy.regime_detection_agent import RegimeDetectionAgent
from agents.layer6_strategy.signal_generation_agent import SignalGenerationAgent
from agents.layer6_strategy.statistical_arb_agent import StatisticalArbAgent
from agents.layer7_intelligence.alpha_research_agent import AlphaResearchAgent
from agents.layer7_intelligence.anomaly_detection_agent import AnomalyDetectionAgent
from agents.layer7_intelligence.news_sentiment_agent import NewsSentimentAgent
from agents.layer7_intelligence.parameter_optimization_agent import ParameterOptimizationAgent
from agents.layer7_intelligence.pattern_recognition_agent import PatternRecognitionAgent
from agents.layer8_portfolio.capital_allocation_agent import CapitalAllocationAgent
from agents.layer8_portfolio.correlation_management_agent import CorrelationManagementAgent
from agents.layer8_portfolio.drawdown_control_agent import DrawdownControlAgent
from agents.layer8_portfolio.performance_attribution_agent import PerformanceAttributionAgent
from agents.layer9_operations.compliance_agent import ComplianceAgent
from agents.layer9_operations.deployment_agent import DeploymentAgent
from agents.layer9_operations.reconciliation_agent import ReconciliationAgent
from agents.layer9_operations.reporting_agent import ReportingAgent
from agents.governance.capital_decision_support_agent import CapitalDecisionSupportAgent
from agents.governance.firm_state_agent import FirmStateAgent
from agents.governance.weekly_board_agent import WeeklyBoardAgent
from agents.risk.incident_postmortem import IncidentPostmortem
from agents.risk.risk_limit_reviewer import RiskLimitReviewer
from agents.risk.var_calculator import VaRCalculator
from agents.shared.agent_base import AgentBase, load_dotenv
from agents.shared.config_manager import ConfigManager
from agents.shared.hermes.evolution_engine import HermesEvolutionEngine
from agents.shared.memory.long_term import LongTermMemory
from agents.shared.models.model_health import ModelHealthChecker
from agents.shared.models.model_router import ModelRouter
from agents.shared.storage import SQLiteStore
from agents.shared.telegram_bot import TelegramBot
from agents.trading.intraday_monitor import IntradayMonitor
from agents.trading.session_manager import SessionManager
from agents.trading.strategy_lifecycle_manager import StrategyLifecycleManager


class ManagedScriptAgent(AgentBase):
    script_path = ""
    schedule_kind = "interval"

    def __init__(self, name: str, interval_seconds: int, market_hours_only: bool = False) -> None:
        super().__init__(name, interval_seconds, market_hours_only=market_hours_only)

    async def run_once(self) -> dict[str, Any]:
        if not self._due_now():
            self.log("DEBUG", "managed_script_not_due", schedule_kind=self.schedule_kind)
            return {"ran": False, "reason": "not_due"}
        # MFT-116: this method runs as part of the orchestrator process
        # itself, which void-systems/infrastructure/ops/scripts/start_agent_orchestrator.sh always
        # launches under .venv/bin/python (MFT-112) -- sys.executable is
        # therefore the interpreter already running this code, and is
        # what must launch the nested per-agent subprocess too.
        cmd = [sys.executable, self.script_path, "--test" if os.getenv("AGENT_TEST_MODE") == "true" else "--run-once"]
        try:
            proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=900)
            payload = {
                "ran": True,
                "returncode": proc.returncode,
                "stdout_tail": stdout.decode("utf-8", "ignore")[-1000:],
                "stderr_tail": stderr.decode("utf-8", "ignore")[-1000:],
            }
            self.log("INFO" if proc.returncode == 0 else "ERROR", "managed_script_complete", **payload)
            return payload
        except Exception as exc:
            self.log("ERROR", "managed_script_failed", error=str(exc), script=self.script_path)
            return {"ran": True, "returncode": 127, "error": str(exc)}

    def _due_now(self) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        day_key = now.strftime("%Y%m%d")
        stamp_path = Path(f"runtime/managed_script_stamps/{self.name}.stamp")
        stamp_path.parent.mkdir(parents=True, exist_ok=True)
        previous = stamp_path.read_text(encoding="utf-8").strip() if stamp_path.exists() else ""
        if self.schedule_kind == "daily_1600" and now.time() >= dtime(16, 0) and previous != day_key:
            stamp_path.write_text(day_key, encoding="utf-8")
            return True
        if self.schedule_kind == "daily_1540" and now.time() >= dtime(15, 40) and previous != day_key:
            stamp_path.write_text(day_key, encoding="utf-8")
            return True
        if self.schedule_kind == "daily_1550" and now.time() >= dtime(15, 50) and previous != day_key:
            stamp_path.write_text(day_key, encoding="utf-8")
            return True
        if self.schedule_kind == "daily_1615" and now.time() >= dtime(16, 15) and previous != day_key:
            stamp_path.write_text(day_key, encoding="utf-8")
            return True
        if self.schedule_kind == "daily_0830" and now.time() >= dtime(8, 30) and previous != day_key:
            stamp_path.write_text(day_key, encoding="utf-8")
            return True
        if self.schedule_kind == "monday_0700" and now.weekday() == 0 and now.time() >= dtime(7, 0) and previous != day_key:
            stamp_path.write_text(day_key, encoding="utf-8")
            return True
        if self.schedule_kind == "event_hourly":
            return True
        if self.schedule_kind == "hourly":
            return True
        return self.schedule_kind == "interval"


class DataPipelineManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/intelligence/agents/research/data_pipeline.py"
    schedule_kind = "daily_1600"

    def __init__(self) -> None:
        super().__init__("data_pipeline", 15 * 60, market_hours_only=False)


class BacktestRunnerManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/intelligence/agents/research/backtest_runner.py"
    schedule_kind = "event_hourly"

    def __init__(self) -> None:
        super().__init__("backtest_runner", 60 * 60, market_hours_only=False)


class AlphaCandidateRankerManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/intelligence/agents/research/alpha_candidate_ranker.py"
    schedule_kind = "monday_0700"

    def __init__(self) -> None:
        super().__init__("alpha_candidate_ranker", 60 * 60, market_hours_only=False)


class InstrumentUniverseManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/intelligence/agents/research/instrument_universe_agent.py"
    schedule_kind = "daily_0830"

    def __init__(self) -> None:
        super().__init__("instrument_universe_agent", 60 * 60, market_hours_only=False)


class FullReconcileManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/infrastructure/ops/reconciliation/full_reconcile.py"
    schedule_kind = "daily_1540"

    def __init__(self) -> None:
        super().__init__("full_reconcile", 15 * 60, market_hours_only=False)


class TaxTrackerManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/infrastructure/ops/tax/tax_tracker.py"
    schedule_kind = "daily_1615"

    def __init__(self) -> None:
        super().__init__("tax_tracker", 60 * 60, market_hours_only=False)


class SebiMonitorManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/infrastructure/ops/compliance/sebi_monitor.py"
    schedule_kind = "daily_1550"

    def __init__(self) -> None:
        super().__init__("sebi_monitor", 15 * 60, market_hours_only=False)


class UpstoxHealthManagedAgent(ManagedScriptAgent):
    script_path = "void-systems/infrastructure/ops/broker/upstox_health.py"
    schedule_kind = "hourly"

    def __init__(self) -> None:
        super().__init__("upstox_health", 60 * 60, market_hours_only=True)


STARTUP_ORDER: list[type[AgentBase]] = [
    KillSwitchAgent,
    DeadMansSwitchAgent,
    AuthTokenAgent,
    FeedHealthAgent,
    SystemHealthAgent,
    NetworkMonitorAgent,
    ClockSyncAgent,
    BrokerAPIAgent,
    PretradeRiskAgent,
    PositionReconciliationAgent,
    MarketDataAgent,
    AlternativeDataAgent,
    MacroDataAgent,
    ReferenceDataAgent,
    HistoricalDataAgent,
    SignalGenerationAgent,
    RegimeDetectionAgent,
    RealtimeExposureAgent,
    PnLRiskAgent,
    MarketRiskAgent,
    OrderGatewayMonitorAgent,
    OrderManagementAgent,
    SmartOrderRoutingAgent,
    FillAnalysisAgent,
    MarketMakingAgent,
    ArbitrageAgent,
    MomentumAgent,
    StatisticalArbAgent,
    OptionsStrategyAgent,
    NewsSentimentAgent,
    AnomalyDetectionAgent,
    PatternRecognitionAgent,
    CapitalAllocationAgent,
    CorrelationManagementAgent,
    DrawdownControlAgent,
    PerformanceAttributionAgent,
    ReconciliationAgent,
    ComplianceAgent,
    ReportingAgent,
    DeploymentAgent,
    LogManagementAgent,
    AlphaResearchAgent,
    ParameterOptimizationAgent,
    FirmStateAgent,
    WeeklyBoardAgent,
    CapitalDecisionSupportAgent,
    DataPipelineManagedAgent,
    InstrumentUniverseManagedAgent,
    BacktestRunnerManagedAgent,
    AlphaCandidateRankerManagedAgent,
    SessionManager,
    IntradayMonitor,
    StrategyLifecycleManager,
    VaRCalculator,
    RiskLimitReviewer,
    IncidentPostmortem,
    FullReconcileManagedAgent,
    TaxTrackerManagedAgent,
    SebiMonitorManagedAgent,
    UpstoxHealthManagedAgent,
]


class Orchestrator:
    def __init__(self, mode: str = "paper") -> None:
        load_dotenv()
        self.mode = mode
        self.telegram = TelegramBot()
        self.router = ModelRouter()
        self.store = SQLiteStore()
        self.config = ConfigManager()
        self.hermes_config = self._load_hermes_config()
        self.hermes = HermesEvolutionEngine(router=self.router, store=self.store)
        self.agents: list[AgentBase] = []
        self.tasks: dict[str, asyncio.Task] = {}
        self.hermes_task: asyncio.Task | None = None
        self.hermes_last_eod_date: str | None = None
        self.restart_counts: dict[str, int] = {}
        self.running = True
        self.failover_config = self.config.get("failover", {})
        self._register_commands()

    def _register_commands(self) -> None:
        self.telegram.register_command("status", self.command_status)
        self.telegram.register_command("positions", self.command_positions)
        self.telegram.register_command("pnl", self.command_pnl)
        self.telegram.register_command("pause", self.command_pause)
        self.telegram.register_command("resume", self.command_resume)
        self.telegram.register_command("killswitch", self.command_killswitch)
        self.telegram.register_command("health", self.command_health)
        self.telegram.register_command("risk", self.command_risk)
        self.telegram.register_command("agents", self.command_agents)
        self.telegram.register_command("report", self.command_report)
        self.telegram.register_command("hermes", self.command_hermes)
        self.telegram.register_command("hermes_memory", self.command_hermes_memory)
        self.telegram.register_command("hermes_skills", self.command_hermes_skills)
        self.telegram.register_command("hermes_review", self.command_hermes_review)
        self.telegram.register_command("hermes_report", self.command_hermes_report)
        self.telegram.register_command("briefing", self.command_briefing)
        self.telegram.register_command("board", self.command_board)
        self.telegram.register_command("capital", self.command_capital)
        self.telegram.register_command("var", self.command_var)
        self.telegram.register_command("tax", self.command_tax)
        self.telegram.register_command("comply", self.command_comply)
        self.telegram.register_command("research", self.command_research)
        self.telegram.register_command("universe", self.command_universe)
        self.telegram.register_command("postmortem", self.command_postmortem)
        self.telegram.register_command("help", self.command_help)

    async def start(self) -> None:
        self._install_signal_handlers()
        await self._startup_model_and_memory_checks()
        for cls in STARTUP_ORDER:
            agent = cls()
            self.agents.append(agent)
            self._start_agent(agent)
            await asyncio.sleep(0.05)
        await self.telegram.send(f"All {len(self.agents) + 1} agents online", "INFO")
        self._start_hermes_loop()
        self._start_failover_monitor()
        await self._monitor_loop()

    def _start_agent(self, agent: AgentBase) -> None:
        if isinstance(agent, KillSwitchAgent):
            task = asyncio.create_task(agent._listen(), name=agent.name)
        else:
            task = asyncio.create_task(agent._run_loop_fallback(), name=agent.name)
        self.tasks[agent.name] = task
        self.restart_counts.setdefault(agent.name, 0)

    async def _monitor_loop(self) -> None:
        while self.running:
            await asyncio.sleep(60)
            status = {}
            for agent in list(self.agents):
                task = self.tasks.get(agent.name)
                healthy = bool(task and not task.done())
                status[agent.name] = {
                    "healthy": healthy,
                    "last_run": agent.last_run,
                    "errors": agent.error_count,
                    "restart_count": self.restart_counts.get(agent.name, 0),
                }
                if not healthy and self.restart_counts.get(agent.name, 0) < 3:
                    self.restart_counts[agent.name] += 1
                    replacement = type(agent)()
                    self.agents[self.agents.index(agent)] = replacement
                    self._start_agent(replacement)
                elif not healthy:
                    await self.telegram.send(f"Agent failed permanently: {agent.name}", "CRITICAL")
            self.store.set_json("orchestrator_agent_status", status)

    def _start_hermes_loop(self) -> None:
        if not self.hermes_config.get("enabled", True):
            self._log("INFO", "hermes_disabled")
            return
        if os.getenv("AGENT_TEST_MODE") == "true":
            return
        self.hermes_task = asyncio.create_task(self._hermes_loop(), name="hermes_evolution_loop")

    def _start_failover_monitor(self) -> None:
        # Failover monitor should only run in production-like modes, not test mode
        if os.getenv("AGENT_TEST_MODE") == "true":
            self._log("INFO", "failover_monitor_disabled_in_test_mode")
            return
        asyncio.create_task(self._failover_monitor(), name="failover_monitor")

    async def _hermes_loop(self) -> None:
        interval = max(300, int(self.hermes_config.get("cycle_interval_minutes", 60)) * 60)
        max_lines = int(self.hermes_config.get("max_ingest_lines_per_cycle", 400))
        await asyncio.sleep(10)
        while self.running:
            try:
                result = await self.hermes.run_cycle(
                    "hourly",
                    max_lines=max_lines,
                    include_internal_snapshot=True,
                    propose_skill=False,
                )
                self._log("INFO", "hermes_cycle_complete", cycle_type="hourly", source_counts=result.get("source_counts", {}))
            except Exception as exc:
                self._log("ERROR", "hermes_cycle_failed", error=str(exc))
            await self._maybe_run_hermes_eod(max_lines)
            try:
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break

    async def _maybe_run_hermes_eod(self, max_lines: int) -> None:
        if not self.hermes_config.get("eod_enabled", True):
            return
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        if now.weekday() >= 5 or now.time() < dtime(16, 0):
            return
        today = now.strftime("%Y%m%d")
        if self.hermes_last_eod_date == today:
            return
        self.hermes_last_eod_date = today
        try:
            result = await self.hermes.run_cycle("eod", max_lines=max(max_lines, 800), include_internal_snapshot=True, propose_skill=True)
            self._log("INFO", "hermes_eod_complete", source_counts=result.get("source_counts", {}), skill_count=len(result.get("skills", [])))
        except Exception as exc:
            self._log("ERROR", "hermes_eod_failed", error=str(exc))

    async def _failover_monitor(self) -> None:
        """
        Monitors the primary engine's health and triggers failover if it becomes unreachable.
        """
        primary_host = self.failover_config.get("primary_engine_host", "127.0.0.1")
        interval = self.failover_config.get("heartbeat_interval_sec", 5)
        timeout_ms = self.failover_config.get("timeout_ms", 15000)

        # We only monitor if we are configured as the secondary/orchestrator
        # and if the primary is on a different host or we have a reason to monitor.
        # In a real setup, the orchestrator runs on the secondary.

        self._log("INFO", "failover_monitor_started", primary_host=primary_host, interval=interval)

        async with httpx.AsyncClient(timeout=timeout_ms / 1000.0) as client:
            while self.running:
                try:
                    # Check primary health
                    resp = await client.get(f"http://{primary_host}:18081/internal/health")
                    if resp.status_code != 200:
                        raise httpx.HTTPStatusError("Non-200 response", request=resp.request, response=resp)
                except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                    self._log("WARNING", "primary_heartbeat_failed", error=str(exc))
                    await self._perform_failover()
                    break # Failover is a one-time event per session

                await asyncio.sleep(interval)

    async def _perform_failover(self) -> None:
        """
        Orchestrates the failover sequence: Fence Primary -> Promote Secondary -> Verify.
        """
        self._log("CRITICAL", "failover_initiated", detail="Primary failure detected. Starting failover sequence.")
        await self.telegram.send("🚨 Primary Engine failure detected! Initiating failover sequence...", "CRITICAL")

        try:
            # 1. Fencing
            fenced = await self._fence_primary()
            if not fenced:
                self._log("ERROR", "fencing_failed", detail="Could not definitively fence primary. Proceeding with caution.")
                await self.telegram.send("⚠️ Fencing primary failed or was inconclusive. Potential split-brain risk!", "WARNING")
            else:
                self._log("INFO", "fencing_complete", detail="Primary engine successfully fenced.")

            # 2. Promotion
            promoted = await self._promote_secondary()
            if not promoted:
                self._log("ERROR", "promotion_failed", detail="Failed to promote secondary engine.")
                await self.telegram.send("❌ Failover failed: Secondary engine could not be promoted.", "CRITICAL")
                return

            # 3. Verification
            verified = await self._verify_promotion()
            if not verified:
                self._log("ERROR", "verification_failed", detail="Secondary promoted but not reporting ACTIVE state.")
                await self.telegram.send("⚠️ Secondary promoted but verification failed. Manual check required.", "WARNING")
            else:
                self._log("INFO", "failover_complete", detail="Secondary engine is now ACTIVE.")
                await self.telegram.send("✅ Failover complete. Secondary engine is now ACTIVE and trading.", "INFO")

        except Exception as exc:
            self._log("ERROR", "failover_exception", error=str(exc))
            await self.telegram.send(f"💥 Unexpected error during failover: {exc}", "CRITICAL")

    async def _fence_primary(self) -> bool:
        """
        Fences the primary engine by killing the process via SSH.
        """
        user = self.failover_config.get("primary_ssh_user", "eventstreet")
        host = self.failover_config.get("primary_engine_host", "127.0.0.1")

        self._log("INFO", "fencing_primary", host=host, user=user)

        # In a real environment, we would use a private key.
        # We assume the orchestrator has SSH access.
        # Command: kill -9 <pid of trading_engine>
        # Since we might not know the PID, we use pkill.
        cmd = ["ssh", f"{user}@{host}", "pkill -9 -f trading_engine"]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await proc.communicate()
            if proc.returncode == 0:
                return True
            self._log("DEBUG", "ssh_kill_returned_nonzero", returncode=proc.returncode, stderr=stderr.decode())
            return False
        except Exception as exc:
            self._log("ERROR", "fencing_ssh_error", error=str(exc))
            return False

    async def _promote_secondary(self) -> bool:
        """
        Promotes the secondary engine to ACTIVE state.
        """
        host = self.failover_config.get("secondary_engine_host", "127.0.0.1")
        url = f"http://{host}:18081/internal/promote"

        self._log("INFO", "promoting_secondary", url=url)

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(url)
                return resp.status_code == 200
        except Exception as exc:
            self._log("ERROR", "promotion_http_error", error=str(exc))
            return False

    async def _verify_promotion(self) -> bool:
        """
        Verifies that the secondary engine is now in the ACTIVE state.
        """
        host = self.failover_config.get("secondary_engine_host", "127.0.0.1")
        url = f"http://{host}:18081/internal/health"

        self._log("INFO", "verifying_promotion", url=url)

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    # TradingSystem::render_health_json includes promotion_state
                    return data.get("promotion_state") == "ACTIVE"
                return False
        except Exception as exc:
            self._log("ERROR", "verification_http_error", error=str(exc))
            return False

    async def _startup_model_and_memory_checks(self) -> None:
        await self._ensure_ollama()
        health = ModelHealthChecker()
        if os.getenv("AGENT_TEST_MODE") != "true":
            report = await health.pre_market_warmup()
        else:
            report = await health.check_all()
        gpu = health.get_gpu_memory()
        if gpu.get("total_gb", 0.0) and gpu.get("free_gb", 0.0) < 2.0:
            await self.telegram.send(f"GPU memory warning free_gb={gpu.get('free_gb')}", "WARNING")
        expired = LongTermMemory().delete_expired()
        self.store.set_json("model_health_startup", report)
        self.store.set_json("gpu_memory_startup", gpu)
        self.store.set_json("memory_startup_cleanup", {"expired_memories": expired})

    async def _ensure_ollama(self) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return
        try:
            with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=1.5):
                return
        except Exception:
            os.system("ollama serve >/tmp/void_systems_ollama.log 2>&1 &")
            await asyncio.sleep(5)

    async def shutdown(self) -> None:
        self.running = False
        if self.hermes_task:
            self.hermes_task.cancel()
        for agent in reversed(self.agents):
            agent.stop()
            task = self.tasks.get(agent.name)
            if task:
                task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        if self.hermes_task:
            await asyncio.gather(self.hermes_task, return_exceptions=True)
        await self.telegram.send("Agents shutdown complete", "INFO")

    def _install_signal_handlers(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, lambda: asyncio.create_task(self.shutdown()))
            except NotImplementedError:
                continue

    async def command_status(self, *_: Any) -> None:
        await self.telegram.send(await self.status_text(), "INFO")

    async def command_positions(self, *_: Any) -> None:
        data = await self._api().get_positions()
        await self.telegram.send(f"Positions: {json.dumps(data)[:3500]}", "INFO")

    async def command_pnl(self, *_: Any) -> None:
        data = await self._api().get_pnl()
        await self.telegram.send(f"PnL: {json.dumps(data)[:3500]}", "INFO")

    async def command_risk(self, *_: Any) -> None:
        data = await self._api().get_risk_metrics()
        await self.telegram.send(f"Risk: {json.dumps(data)[:3500]}", "INFO")

    async def command_pause(self, *_: Any) -> None:
        await self._api().pause_trading("telegram command")
        await self.telegram.send("Trading pause requested", "WARNING")

    async def command_resume(self, *_: Any) -> None:
        await self._api().resume_trading()
        await self.telegram.send("Trading resume requested", "INFO")

    async def command_killswitch(self, *_: Any) -> None:
        await self._api().trigger_killswitch("telegram command")
        await self.telegram.send("Kill switch requested", "CRITICAL")

    async def command_health(self, *_: Any) -> None:
        data = await self._api().get_health()
        await self.telegram.send(f"Health: {json.dumps(data)[:3500]}", "INFO")

    async def command_agents(self, *_: Any) -> None:
        await self.telegram.send(await self.status_text(), "INFO")

    async def command_report(self, *_: Any) -> None:
        reporter = ReportingAgent()
        path = await reporter.daily_report()
        await self.telegram.send_report(str(path), "On-demand VOID SYSTEMS report")

    async def command_help(self, *_: Any) -> None:
        await self.telegram.send(
            "/status /positions /pnl /risk /pause /resume /killswitch /agents /health /report "
            "/hermes /hermes_memory /hermes_skills /hermes_review /hermes_report "
            "/briefing /board /capital /var /tax /comply /research /universe /postmortem /help",
            "INFO",
        )

    async def command_briefing(self, *_: Any) -> None:
        result = await FirmStateAgent().run_once()
        await self.telegram.send(f"Briefing:\n{json.dumps(result, ensure_ascii=False, default=str)[:3500]}", "INFO")

    async def command_board(self, *_: Any) -> None:
        path = self._latest_path("void-systems/intelligence/agents/governance/weekly_board_*.md")
        if not path:
            path = await WeeklyBoardAgent().run_once()
        text = Path(path).read_text(encoding="utf-8", errors="ignore") if path else "No board report available."
        await self.telegram.send(text[:3900], "INFO")

    async def command_capital(self, *_: Any) -> None:
        result = await CapitalDecisionSupportAgent().run_once()
        await self.telegram.send(f"Capital advisory:\n{json.dumps(result, ensure_ascii=False, default=str)[:3500]}", "INFO")

    async def command_var(self, *_: Any) -> None:
        result = await VaRCalculator().run_once()
        await self.telegram.send(f"VaR:\n{json.dumps(result, ensure_ascii=False, default=str)[:3500]}", "INFO")

    async def command_tax(self, *_: Any) -> None:
        path = self._latest_path("void-systems/intelligence/agents/reports/tax_*.json")
        if not path:
            agent = TaxTrackerManagedAgent()
            await agent.run_once()
            path = self._latest_path("void-systems/intelligence/agents/reports/tax_*.json")
        data = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
        await self.telegram.send(f"Tax summary:\n{json.dumps(data, ensure_ascii=False, default=str)[:3500]}", "INFO")

    async def command_comply(self, *_: Any) -> None:
        path = self._latest_path("void-systems/intelligence/agents/reports/compliance_*.json")
        if not path:
            agent = SebiMonitorManagedAgent()
            await agent.run_once()
            path = self._latest_path("void-systems/intelligence/agents/reports/compliance_*.json")
        data = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
        await self.telegram.send(f"Compliance:\n{json.dumps(data, ensure_ascii=False, default=str)[:3500]}", "INFO")

    async def command_research(self, *_: Any) -> None:
        path = Path("void-systems/intelligence/agents/proposals/ranked_candidates.json")
        if not path.exists():
            agent = AlphaCandidateRankerManagedAgent()
            await agent.run_once()
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        await self.telegram.send(f"Research candidates:\n{json.dumps(data[:10] if isinstance(data, list) else data, ensure_ascii=False, default=str)[:3500]}", "INFO")

    async def command_universe(self, *_: Any) -> None:
        path = Path("void-systems/research/data/universe/approved_trading_universe_latest.json")
        if not path.exists():
            agent = InstrumentUniverseManagedAgent()
            await agent.run_once()
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        summary = data.get("summary", {}) if isinstance(data, dict) else {}
        quality = data.get("data_quality", {}) if isinstance(data, dict) else {}
        text = (
            "Instrument universe:\n"
            f"Policy: {data.get('policy_version', '-') if isinstance(data, dict) else '-'}\n"
            f"Approved keys: {summary.get('approved_key_count', 0)}\n"
            f"Tier A instruments: {summary.get('tier_a_count', 0)}\n"
            f"Signal keys: {summary.get('signal_key_count', 0)}\n"
            f"Data quality: {quality.get('classification', 'UNKNOWN')}\n"
            f"Activation allowed: {quality.get('activation_allowed', False)}\n"
            "Artifact: void-systems/research/data/universe/approved_trading_universe_latest.json"
        )
        await self.telegram.send(text[:3500], "INFO")

    async def command_postmortem(self, *_: Any) -> None:
        path = self._latest_path("void-systems/intelligence/agents/reports/postmortem_*.md")
        if not path:
            path = await IncidentPostmortem().generate_postmortem({"type": "ON_DEMAND", "summary": "Manual postmortem command", "timestamp": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()})
        text = Path(path).read_text(encoding="utf-8", errors="ignore") if path else "No postmortem available."
        await self.telegram.send(text[:3900], "INFO")

    async def command_hermes(self, *_: Any) -> None:
        latest = self.hermes.latest_summary()
        if not latest:
            await self.telegram.send("Hermes has not completed a learning cycle yet.", "INFO")
            return
        await self.telegram.send(f"Hermes {latest.get('cycle_type')}:\n{str(latest.get('summary', ''))[:3500]}", "INFO")

    async def command_hermes_memory(self, *_: Any) -> None:
        report = self.hermes.memory_report()
        await self.telegram.send(f"Hermes memory: {json.dumps(report, ensure_ascii=False)[:3500]}", "INFO")

    async def command_hermes_skills(self, *_: Any) -> None:
        await self.telegram.send(self.hermes.skills_summary()[:3500], "INFO")

    async def command_hermes_review(self, *_: Any) -> None:
        try:
            result = await self.hermes.run_cycle(
                "on_demand",
                max_lines=int(self.hermes_config.get("max_ingest_lines_per_cycle", 400)),
                include_internal_snapshot=True,
                propose_skill=True,
            )
            await self.telegram.send(f"Hermes review complete:\n{str(result.get('summary', ''))[:3200]}", "INFO")
        except Exception as exc:
            self._log("ERROR", "hermes_review_failed", error=str(exc))
            await self.telegram.send(f"Hermes review failed safely: {exc}", "WARNING")

    async def command_hermes_report(self, *_: Any) -> None:
        try:
            result = self.hermes.generate_review_report()
            paths = result.get("paths", {})
            await self.telegram.send(
                "Hermes report generated:\n"
                f"{paths.get('markdown_path', '')}\n"
                f"skills={len(result.get('proposed_skills', []))} reviews={len(result.get('openclaw_reviews', []))}",
                "INFO",
            )
        except Exception as exc:
            self._log("ERROR", "hermes_report_failed", error=str(exc))
            await self.telegram.send(f"Hermes report failed safely: {exc}", "WARNING")

    async def weekly_firm_review(self) -> Path:
        logs = Path("void-systems/intelligence/agents/logs/agents.jsonl").read_text(encoding="utf-8", errors="ignore")[-50000:] if Path("void-systems/intelligence/agents/logs/agents.jsonl").exists() else ""
        review = await self.router.call(
            "orchestrator",
            f"Write a comprehensive weekly firm review from this trading and agent data:\n{logs}",
        )
        if not review:
            review = "# Weekly Firm Review\n\nNo local model review was generated. Agent logs were captured for manual review.\n"
        path = Path(f"void-systems/docs/weekly_reviews/week_{time.strftime('%Y%m%d')}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(review + "\n", encoding="utf-8")
        if self.hermes_config.get("weekly_skill_synthesis", True):
            try:
                await self.hermes.run_cycle("weekly_skill_synthesis", max_lines=800, include_internal_snapshot=True, propose_skill=True)
            except Exception as exc:
                self._log("ERROR", "hermes_weekly_skill_synthesis_failed", error=str(exc))
        for i in range(0, len(review), 3900):
            await self.telegram.send(review[i:i + 3900], "INFO")
        return path

    async def status_text(self) -> str:
        lines = [f"VOID SYSTEMS Agents mode={self.mode}"]
        for agent in self.agents:
            task = self.tasks.get(agent.name)
            ok = bool(task and not task.done())
            icon = "OK" if ok else "DOWN"
            lines.append(f"{icon} {agent.name} errors={agent.error_count} restarts={self.restart_counts.get(agent.name, 0)}")
        return "\n".join(lines)[:3900]

    def _api(self):
        return self.agents[0].api if self.agents else KillSwitchAgent().api

    def _latest_path(self, pattern: str) -> Path | None:
        files = sorted(Path(".").glob(pattern), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
        return files[0] if files else None

    def _load_hermes_config(self) -> dict[str, Any]:
        cfg = self.config.read()
        agents = cfg.get("agents", {}) if isinstance(cfg, dict) else {}
        hermes = agents.get("hermes", {}) if isinstance(agents, dict) else {}
        defaults = {
            "enabled": True,
            "learn_from_all_agents": True,
            "cycle_interval_minutes": 60,
            "eod_enabled": True,
            "weekly_skill_synthesis": True,
            "skill_policy": "propose_only",
            "max_ingest_lines_per_cycle": 400,
            "redact_secrets": True,
        }
        if isinstance(hermes, dict):
            defaults.update(hermes)
        defaults["skill_policy"] = "propose_only"
        defaults["redact_secrets"] = True
        return defaults

    def _log(self, level: str, message: str, **kwargs: Any) -> None:
        record = {"ts_ns": time.time_ns(), "component": "orchestrator", "level": level, "message": message, **kwargs}
        line = json.dumps(record, separators=(",", ":"), ensure_ascii=False)
        path = REPO_ROOT / "intelligence/agents/logs/orchestrator.jsonl"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as out:
                out.write(line + "\n")
            with (REPO_ROOT / "intelligence/agents/logs/agents.jsonl").open("a", encoding="utf-8") as out:
                out.write(line + "\n")
        except Exception:
            print(line)


async def run_test() -> int:
    orchestrator = Orchestrator("paper")
    instantiated = [cls().name for cls in STARTUP_ORDER]
    ok = len(instantiated) == len(STARTUP_ORDER) and len(set(instantiated)) == len(STARTUP_ORDER)
    test_path = REPO_ROOT / "intelligence/agents/logs/orchestrator_test.json"
    test_path.parent.mkdir(parents=True, exist_ok=True)
    test_path.write_text(json.dumps({"agents": instantiated, "count": len(instantiated), "ok": ok}, indent=2) + "\n", encoding="utf-8")
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["paper", "live"], default="paper")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    try:
        import uvloop  # type: ignore
        uvloop.install()
    except Exception:
        pass
    if args.test:
        raise SystemExit(asyncio.run(run_test()))
    orchestrator = Orchestrator(args.mode)
    try:
        asyncio.run(orchestrator.start())
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
