from __future__ import annotations

import re
import socket
import sys
import time
import os
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore
from agents.shared.utils import run_command


class NetworkMonitorAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()

    def __init__(self) -> None:
        super().__init__("network_monitor_agent", 30, market_hours_only=False)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.store.insert_metric(self.name, "network_latency", 0.0, {
                "rtt_ms": 0.0,
                "websocket_probe_ms": 0.0,
                "packet_loss_pct": 0.0,
                "status": "TEST_MODE",
            })
            self.log("INFO", "network_check_test_mode", rtt_ms=0.0, websocket_probe_ms=0.0, packet_loss_pct=0.0, status="TEST_MODE")
            return
        rtt_ms, loss_pct = self._ping("api.upstox.com")
        ws_ms, _ = self._tcp_probe("api.upstox.com", 443)
        status = "OK"
        if rtt_ms > 500 or loss_pct > 10:
            status = "CRITICAL"
            await self.alert(f"Upstox network critical rtt={rtt_ms:.1f}ms loss={loss_pct:.1f}%", "CRITICAL")
            await self.api.pause_trading("network critical")
        elif rtt_ms > 100:
            status = "WARNING"
            await self.alert(f"Upstox network latency elevated rtt={rtt_ms:.1f}ms", "WARNING")
        self.store.insert_metric(self.name, "network_latency", rtt_ms, {
            "rtt_ms": rtt_ms,
            "websocket_probe_ms": ws_ms,
            "packet_loss_pct": loss_pct,
            "status": status,
        })
        critical_runs = self.store.get_json("network_critical_runs", 0)
        critical_runs = critical_runs + 1 if status == "CRITICAL" else 0
        self.store.set_json("network_critical_runs", critical_runs)
        if critical_runs >= 3:
            await self.alert("Three consecutive critical network checks; orchestrator action required", "CRITICAL")
        self.log("INFO", "network_check", rtt_ms=rtt_ms, websocket_probe_ms=ws_ms, packet_loss_pct=loss_pct, status=status)

    def _ping(self, host: str) -> tuple[float, float]:
        rc, out, _ = run_command(["ping", "-c", "3", "-W", "1", host], timeout=5)
        if rc == 0 or out:
            loss = re.search(r"(\d+(?:\.\d+)?)% packet loss", out)
            rtt = re.search(r"= [\d.]+/([\d.]+)/", out)
            loss_pct = float(loss.group(1)) if loss else 100.0
            rtt_ms = float(rtt.group(1)) if rtt else 999.0
            return rtt_ms, loss_pct
        tcp_ms, ok = self._tcp_probe(host, 443)
        return tcp_ms, 0.0 if ok else 100.0

    @staticmethod
    def _tcp_probe(host: str, port: int) -> tuple[float, bool]:
        rc, out, _ = run_command(["getent", "ahostsv4", host], timeout=2)
        if rc != 0 or not out:
            return 999.0, False
        ip = out.split()[0]
        start = time.perf_counter()
        try:
            with socket.create_connection((ip, port), timeout=2.0):
                return (time.perf_counter() - start) * 1000.0, True
        except Exception:
            return 999.0, False


if __name__ == "__main__":
    run_agent_cli(NetworkMonitorAgent())
