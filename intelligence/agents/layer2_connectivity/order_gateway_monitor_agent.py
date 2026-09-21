from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.log_parser import LogParser
from agents.shared.storage import SQLiteStore


class OrderGatewayMonitorAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("order_gateway_monitor_agent", 60, market_hours_only=True)
        self.parser = LogParser()
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        latency = self.parser.get_latency_stats()
        risk = await self.api.get_risk_metrics()
        health = await self.api.get_health()
        rejection_rate = float(risk.get("rejection_rate", risk.get("reject_rate", 0)) or 0)
        # MFT-074: order_ack_delay_ms was a fictitious literal 0 in health.
        # Prefer measured gateway stage latency from health["latency"]["gateway"]
        # or explicit order_ack_delay_ms if present; otherwise None.
        ack_delay: float | None = None
        if health.get("order_ack_delay_ms") is not None:
            ack_delay = float(health["order_ack_delay_ms"])
        elif isinstance(health.get("latency"), dict) and isinstance(health["latency"].get("gateway"), dict):
            gw_p99 = health["latency"]["gateway"].get("p99_us")
            if gw_p99 is not None:
                ack_delay = float(gw_p99) / 1000.0
        if ack_delay is not None:
            if ack_delay > 1000:
                await self.alert(f"Order gateway ACK delay critical: {ack_delay:.0f}ms", "CRITICAL")
            elif ack_delay > 250:
                await self.alert(f"Order gateway ACK delay elevated: {ack_delay:.0f}ms", "WARNING")
        p99 = latency.get("p99_ms", 0.0)
        if p99 > 5000:
            await self.alert(f"Order gateway p99 latency critical {p99:.1f}ms", "CRITICAL")
        elif p99 > 2000:
            await self.alert(f"Order gateway p99 latency warning {p99:.1f}ms", "WARNING")
        if rejection_rate > 0.25:
            await self.alert(f"Order rejection rate critical {rejection_rate:.2%}", "CRITICAL")
        elif rejection_rate > 0.10:
            await self.alert(f"Order rejection rate elevated {rejection_rate:.2%}", "WARNING")
        self.store.insert_metric(self.name, "gateway_latency", p99, {
            **latency,
            "rejection_rate": rejection_rate,
            "ack_delay_ms": ack_delay,
        })
        self.log("INFO", "order_gateway_monitor", **latency, rejection_rate=rejection_rate, ack_delay_ms=ack_delay)


if __name__ == "__main__":
    run_agent_cli(OrderGatewayMonitorAgent())

