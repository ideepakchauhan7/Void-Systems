from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore
from agents.shared.utils import run_command


class SystemHealthAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()

    def __init__(self) -> None:
        super().__init__("system_health_agent", 30, market_hours_only=False)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        try:
            import psutil
            cpu_per_core = psutil.cpu_percent(interval=0.2, percpu=True)
            ram_pct = psutil.virtual_memory().percent
            procs = sorted(psutil.process_iter(["pid", "name", "memory_percent"]), key=lambda p: p.info.get("memory_percent") or 0, reverse=True)[:5]
            top_memory = [p.info for p in procs]
            trading_running = any("trading_firm" in (p.info.get("name") or "") or "trading_engine" in (p.info.get("name") or "") for p in psutil.process_iter(["name"]))
        except Exception:
            rc, out, _ = run_command(["pgrep", "-f", "trading_firm|trading_engine"], timeout=2)
            cpu_per_core = []
            ram_pct = 0.0
            top_memory = []
            trading_running = rc == 0 and bool(out.strip())
        disk = shutil.disk_usage(".")
        free_gb = disk.free / (1024 ** 3)
        status = "OK"
        if not trading_running:
            status = "CRITICAL"
            await self.alert("trading_firm process not found", "CRITICAL")
        if ram_pct > 85:
            status = "WARNING" if status == "OK" else status
            await self.alert(f"RAM usage high: {ram_pct:.1f}%", "WARNING")
        if free_gb < 5:
            status = "CRITICAL"
            await self.api.pause_trading("disk space below 5GB")
            await self.alert(f"Disk space critical: {free_gb:.2f}GB free", "CRITICAL")
        trading_core_hot = max(cpu_per_core or [0.0]) > 90.0
        self.store.insert_metric(self.name, "system_health", ram_pct, {
            "cpu_per_core": cpu_per_core,
            "ram_pct": ram_pct,
            "disk_free_gb": free_gb,
            "trading_running": trading_running,
            "top_memory": top_memory,
            "status": status,
        })
        self.log("INFO", "system_health", cpu_per_core=cpu_per_core, trading_core_hot=trading_core_hot,
                 ram_pct=ram_pct, disk_free_gb=free_gb, trading_running=trading_running, status=status)


if __name__ == "__main__":
    run_agent_cli(SystemHealthAgent())

