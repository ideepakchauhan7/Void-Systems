#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import os
import signal
import sys
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))
# The same three roots pytest.ini uses, so the documented command needs no PYTHONPATH.
for _root in ("intelligence", "research"):
    sys.path.append(str(Path(__file__).resolve().parents[3] / _root))

from agents.shared.firm_management import log_agent  # noqa: E402
from ops.monitoring.live_dashboard import LiveDashboard  # noqa: E402


ROOT = Path(__file__).resolve().parents[3]
AGENT = "monitoring_main"


class MonitoringOrchestrator:
    def __init__(self) -> None:
        self.processes: list[asyncio.subprocess.Process] = []
        self.running = True

    async def start_prometheus_exporter(self) -> asyncio.subprocess.Process:
        port = os.getenv("VOID_SYSTEMS_EXPORTER_PORT", "9108")
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "infrastructure/ops/monitoring/prometheus_exporter.py",
            "--port",
            port,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=str(ROOT),
        )
        self.processes.append(proc)
        log_agent(AGENT, "INFO", "prometheus_exporter_spawned", pid=proc.pid, port=port)
        return proc

    async def start_telegram_monitor(self) -> asyncio.subprocess.Process:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "infrastructure/ops/monitoring/telegram_monitor.py",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=str(ROOT),
        )
        self.processes.append(proc)
        log_agent(AGENT, "INFO", "telegram_monitor_spawned", pid=proc.pid)
        return proc

    async def start(self, args: argparse.Namespace) -> None:
        tasks: list[asyncio.Task[Any]] = []
        if not args.dashboard_only:
            await self.start_prometheus_exporter()
            await self.start_telegram_monitor()
        if args.post_market:
            await self.post_market()
            return
        if not args.headless:
            dashboard = LiveDashboard(mode=args.mode)
            await dashboard.run()
        else:
            await self.wait_forever()

    async def wait_forever(self) -> None:
        while self.running:
            live = [p for p in self.processes if p.returncode is None]
            if len(live) != len(self.processes):
                for proc in self.processes:
                    if proc.returncode is not None:
                        log_agent(AGENT, "ERROR", "monitoring_child_exited", pid=proc.pid, returncode=proc.returncode)
                return
            await asyncio.sleep(5)

    async def post_market(self) -> None:
        today = __import__("datetime").datetime.now().strftime("%Y%m%d")
        cmds = [
            [sys.executable, "infrastructure/ops/monitoring/latency_heatmap.py", "--date", today],
            [sys.executable, "infrastructure/ops/monitoring/pnl_chart_generator.py", "--chart", "intraday_pnl", "--date", today],
            [sys.executable, "infrastructure/ops/monitoring/pnl_chart_generator.py", "--chart", "drawdown", "--date", today],
        ]
        for cmd in cmds:
            proc = await asyncio.create_subprocess_exec(*cmd, cwd=str(ROOT))
            rc = await proc.wait()
            log_agent(AGENT, "INFO" if rc == 0 else "ERROR", "post_market_command_complete", command=" ".join(cmd), returncode=rc)

    async def stop(self) -> None:
        self.running = False
        for proc in self.processes:
            if proc.returncode is None:
                proc.terminate()
        await asyncio.sleep(1)
        for proc in self.processes:
            if proc.returncode is None:
                proc.kill()


async def _run(args: argparse.Namespace) -> int:
    orchestrator = MonitoringOrchestrator()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(orchestrator.stop()))
        except NotImplementedError:
            pass
    await orchestrator.start(args)
    await orchestrator.stop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Start VOID SYSTEMS monitoring components.")
    parser.add_argument("--mode", default="paper", choices=["paper", "live"])
    parser.add_argument("--dashboard-only", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--post-market", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
        args.dashboard_only = True
        args.headless = True
        print('{"ok":true,"mode":"test"}')
        return 0
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
