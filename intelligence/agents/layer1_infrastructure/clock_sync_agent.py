from __future__ import annotations

import sys
import os
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore


class ClockSyncAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()

    def __init__(self) -> None:
        super().__init__("clock_sync_agent", 60, market_hours_only=False)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            result = {"reachable": True, "ntp_server": "test_mode", "offset_ms": 0.0, "status": "OK"}
            self.store.insert_metric(self.name, "clock_offset_ms", 0.0, result)
            self.log("INFO", "clock_sync", **result)
            return
        result = self._query_ntp()
        offset_ms = abs(result["offset_ms"])
        status = "OK"
        if not result["reachable"]:
            status = "CRITICAL"
            await self.alert("NTP servers unreachable", "CRITICAL")
        elif offset_ms > 100:
            status = "CRITICAL"
            await self.api.pause_trading("clock offset above 100ms")
            await self.alert(f"Clock offset critical: {offset_ms:.2f}ms", "CRITICAL")
        elif offset_ms > 10:
            status = "WARNING"
            await self.alert(f"Clock offset warning: {offset_ms:.2f}ms", "WARNING")
        result["status"] = status
        self.store.insert_metric(self.name, "clock_offset_ms", offset_ms, result)
        self.log("INFO", "clock_sync", **result)

    @staticmethod
    def _query_ntp() -> dict:
        try:
            import ntplib
            client = ntplib.NTPClient()
            for server in ("pool.ntp.org", "time.google.com"):
                try:
                    response = client.request(server, version=3, timeout=2)
                    return {"reachable": True, "ntp_server": server, "offset_ms": response.offset * 1000.0}
                except Exception:
                    continue
        except Exception:
            return {"reachable": False, "ntp_server": "", "offset_ms": 0.0}
        return {"reachable": False, "ntp_server": "", "offset_ms": 0.0}


if __name__ == "__main__":
    run_agent_cli(ClockSyncAgent())
