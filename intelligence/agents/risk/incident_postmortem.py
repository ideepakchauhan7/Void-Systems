from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.firm_management import latest_file, read_jsonl, today_ist


IST = ZoneInfo("Asia/Kolkata")


class IncidentPostmortem(AgentBase):
    def __init__(self) -> None:
        super().__init__("incident_postmortem", 300, market_hours_only=False)

    async def run_once(self) -> Path | None:
        incident = self._detect_incident()
        if not incident and os.getenv("AGENT_TEST_MODE") != "true":
            self.log("DEBUG", "no_incident_detected")
            return None
        if incident is None:
            incident = {"type": "TEST_INCIDENT", "summary": "Test-mode synthetic postmortem trigger", "timestamp": datetime.now(IST).isoformat()}
        report = await self.generate_postmortem(incident)
        if os.getenv("AGENT_TEST_MODE") != "true":
            await self.alert(f"Incident postmortem generated: {report}", "CRITICAL")
        return report

    async def generate_postmortem(self, incident: dict[str, Any]) -> Path:
        evidence = self._collect_evidence()
        model_text = await self.ai(
            "Create a risk incident postmortem with sections: Incident Summary, Timeline, Root Cause, Impact, What Worked, Corrective Actions. Advisory only.",
            {"incident": incident, "evidence": evidence},
        )
        if not model_text:
            model_text = self._fallback_report(incident, evidence)
        timestamp = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
        path = Path(f"void-systems/intelligence/agents/reports/postmortem_{timestamp}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(model_text.rstrip() + "\n", encoding="utf-8")
        self.log("INFO", "incident_postmortem_written", path=str(path), incident_type=incident.get("type"))
        return path

    def _detect_incident(self) -> dict[str, Any] | None:
        rows = read_jsonl("logs/risk.log", limit=500) + read_jsonl("void-systems/intelligence/agents/logs/kill_switch_agent.jsonl", limit=500) + read_jsonl("void-systems/intelligence/agents/logs/pnl_risk_agent.jsonl", limit=500)
        cutoff_ns = int((time.time() - 4 * 3600) * 1_000_000_000)
        for row in reversed(rows):
            text = json.dumps(row, ensure_ascii=False).lower()
            ts_ns = int(row.get("ts_ns") or row.get("timestamp_ns") or 0)
            recent = ts_ns == 0 or ts_ns >= cutoff_ns
            if recent and ("kill" in text or "dll" in text or "breach" in text or "critical" in text):
                return {"type": "RISK_INCIDENT", "summary": str(row.get("message") or row.get("event") or text[:180]), "timestamp": row.get("ts_ist") or row.get("timestamp") or datetime.now(IST).isoformat()}
        return None

    def _collect_evidence(self) -> dict[str, Any]:
        files = {
            "orders": "logs/orders.log",
            "trades": "logs/trades.log",
            "risk": "logs/risk.log",
            "latency": "logs/latency.log",
            "heartbeat": "/tmp/trading_heartbeat",
        }
        evidence: dict[str, Any] = {}
        for name, path in files.items():
            if path.endswith(".log"):
                evidence[name] = read_jsonl(path, limit=500)
            else:
                p = Path(path)
                evidence[name] = {"exists": p.exists(), "mtime": p.stat().st_mtime if p.exists() else None}
        latest_regime = latest_file("void-systems/intelligence/agents/signals/market_regime.json")
        if latest_regime:
            evidence["market_regime_path"] = str(latest_regime)
        return evidence

    def _fallback_report(self, incident: dict[str, Any], evidence: dict[str, Any]) -> str:
        risk_count = len(evidence.get("risk", []))
        trade_count = len(evidence.get("trades", []))
        latency_count = len(evidence.get("latency", []))
        return (
            f"# Incident Postmortem\n\n"
            f"## Incident Summary\n{incident.get('summary', 'Incident detected')} at {incident.get('timestamp')}.\n\n"
            f"## Timeline\nCollected last four hours of orders, fills, risk events, latency events, and heartbeat state.\n\n"
            f"## Root Cause\nModel unavailable or inconclusive. Manual review required.\n\n"
            f"## Impact\nEvidence counts: risk={risk_count}, trades={trade_count}, latency={latency_count}.\n\n"
            f"## What Worked\nPostmortem generation and evidence capture completed without touching live execution.\n\n"
            f"## Corrective Actions\nReview risk log and latency spikes. Approve any corrective action manually before implementation.\n"
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--trigger", default="", help="Manual incident summary")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = IncidentPostmortem()
    if args.trigger:
        path = asyncio.run(agent.generate_postmortem({"type": "MANUAL", "summary": args.trigger, "timestamp": datetime.now(IST).isoformat()}))
    else:
        path = asyncio.run(agent.run_once())
    print(json.dumps({"ok": True, "path": str(path) if path else ""}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
