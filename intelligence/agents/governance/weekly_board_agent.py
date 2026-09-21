from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import datetime

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.firm_management import load_recent_reports, read_jsonl, safe_float


IST = ZoneInfo("Asia/Kolkata")


class WeeklyBoardAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("weekly_board_agent", 7 * 24 * 60 * 60, market_hours_only=False)

    async def run_once(self) -> Path:
        now = datetime.now(IST)
        daily = load_recent_reports("void-systems/intelligence/agents/reports/daily_*.json", days=10)
        reconciliation = load_recent_reports("void-systems/intelligence/agents/reports/reconciliation_*.json", days=10)
        risk_events = [r for r in read_jsonl("logs/risk.log", limit=20000) if r.get("level") in {"WARN", "ERROR", "CRITICAL"} or r.get("event")]
        proposals = [str(p) for p in Path("void-systems/intelligence/agents/proposals").glob("*") if p.is_file()]
        latency = read_jsonl("logs/latency.log", limit=1000)
        data = {
            "daily_reports": daily[-7:],
            "reconciliation": reconciliation[-7:],
            "risk_event_count": len(risk_events),
            "risk_events_tail": risk_events[-50:],
            "proposal_count": len(proposals),
            "latency_tail": latency[-50:],
        }
        model_text = await self.ai("Write a weekly board review with performance, risk, tech reliability, research, priorities, capital recommendation, and founder action items.", data)
        if not model_text:
            pnl = sum(safe_float(r.get("data", {}).get("net_pnl") or r.get("data", {}).get("pnl")) for r in daily)
            model_text = f"# Weekly Board Review - {now.date()}\n\n## Week Performance Summary\nNet PnL observed in reports: Rs {pnl:.2f}.\n\n## Risk Events Review\nRisk events counted: {len(risk_events)}.\n\n## Technology Reliability\nLatency logs captured: {len(latency)} rows.\n\n## Research Pipeline\nPending proposals: {len(proposals)}.\n\n## Next Week Priorities\n1. Improve paper reconciliation labels.\n2. Prioritize active universe data.\n3. Validate risk lock thresholds.\n\n## Capital Allocation Recommendation\nAdvisory only: keep conservative allocation until paper fill anomalies are resolved.\n\n## Action Items\nReview pending proposals before enabling any new strategy.\n"
        path = Path(f"void-systems/intelligence/agents/governance/weekly_board_{now.strftime('%Y%m%d')}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(model_text.strip() + "\n", encoding="utf-8")
        self.log("INFO", "weekly_board_written", path=str(path))
        if os.getenv("AGENT_TEST_MODE") != "true":
            await self.telegram.send_report(str(path), "Weekly VOID SYSTEMS board review")
        return path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    path = asyncio.run(WeeklyBoardAgent().run_once())
    print(json.dumps({"ok": True, "path": str(path)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
