from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.log_parser import LogParser
from agents.shared.utils import run_command

IST = ZoneInfo("Asia/Kolkata")


class ReconciliationAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("reconciliation_agent", 24 * 60 * 60, market_hours_only=False)
        self.parser = LogParser()

    async def run_once(self) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            rc, out, err = 0, "test_mode", ""
        else:
            rc, out, err = run_command(["void-systems/infrastructure/ops/scripts/reconcile.sh"], timeout=120)
        fills = [r for r in self.parser.get_trades_today() if r.get("event") == "fill"]
        charges = self._charges(fills)
        report_path = Path(f"void-systems/intelligence/agents/reports/reconciliation_{datetime.now(IST).strftime('%Y%m%d')}.json")
        script_report = self._read_script_report(out)
        reconcile_status = str(script_report.get("status") or ("local_only" if rc == 0 else "failed"))
        action_required = rc != 0 and reconcile_status not in {"paper_local_only", "local_only", "matched"}
        report = {
            "ts_ns": time.time_ns(),
            "script_rc": rc,
            "script_output": out,
            "script_error": err,
            "reconciliation_status": reconcile_status,
            "action_required": action_required,
            "fills": len(fills),
            "charges": charges,
            "script_report": script_report,
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        level = "INFO" if not action_required else "CRITICAL"
        await self.alert(f"Reconciliation complete rc={rc} fills={len(fills)} charges={charges['total_charges_paise']/100:.2f} INR", level)
        self.log(level, "reconciliation", report=str(report_path), rc=rc, fills=len(fills), charges=charges)

    @staticmethod
    def _read_script_report(stdout: str) -> dict:
        for line in reversed(str(stdout or "").splitlines()):
            candidate = Path(line.strip())
            if candidate.exists() and candidate.is_file():
                try:
                    payload = json.loads(candidate.read_text(encoding="utf-8"))
                    return payload if isinstance(payload, dict) else {}
                except Exception:
                    return {}
        return {}

    @staticmethod
    def _charges(fills: list[dict]) -> dict:
        brokerage = 2000 * len(fills)
        sell_notional = sum(int(f.get("qty", 0) or 0) * int(f.get("price_paise", 0) or 0) for f in fills if str(f.get("side", "")).upper() == "SELL")
        stt = int(sell_notional * 0.00025)
        exchange = int((sell_notional) * 0.0000345)
        gst = int((brokerage + exchange) * 0.18)
        sebi = int(sell_notional * 0.000001)
        total = brokerage + stt + exchange + gst + sebi
        return {"brokerage_paise": brokerage, "stt_paise": stt, "exchange_paise": exchange, "gst_paise": gst, "sebi_paise": sebi, "total_charges_paise": total}


if __name__ == "__main__":
    run_agent_cli(ReconciliationAgent())
