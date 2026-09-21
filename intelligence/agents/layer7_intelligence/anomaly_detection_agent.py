from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore


class AnomalyDetectionAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.pause_trading()

    def __init__(self) -> None:
        super().__init__("anomaly_detection_agent", 15 * 60, market_hours_only=True)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        metrics = await self.api.get_risk_metrics()
        anomalies = []
        for key in ("order_rate", "fill_rate", "cancel_rate", "pnl_per_trade", "latency_ms"):
            current = float(metrics.get(key, 0) or 0)
            history = self.store.get_json(f"baseline_{key}", [])
            if len(history) >= 10:
                mean = sum(history) / len(history)
                var = sum((x - mean) ** 2 for x in history) / len(history)
                std = math.sqrt(var)
                z = (current - mean) / std if std > 0 else 0.0
                if abs(z) > 3:
                    explanation = await self.ai_json(
                        "Diagnose this anomalous trading system metric and recommend action.",
                        data={"metric": key, "baseline_mean": mean, "baseline_std": std, "current": current, "z": z},
                    )
                    anomalies.append({"metric": key, "current": current, "z": z, "explanation": explanation})
            history = (history + [current])[-30 * 24 * 4:]
            self.store.set_json(f"baseline_{key}", history)
        for anomaly in anomalies:
            await self.alert(f"Anomaly {anomaly['metric']} z={anomaly['z']:.2f}", "WARNING")
            if anomaly.get("explanation", {}).get("action") == "PAUSE":
                await self.api.pause_trading(f"anomaly {anomaly['metric']}")
        self.log("INFO", "anomaly_detection", anomalies=anomalies)


if __name__ == "__main__":
    run_agent_cli(AnomalyDetectionAgent())
