from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.log_parser import LogParser


class ReportingAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("reporting_agent", 24 * 60 * 60, market_hours_only=False)
        self.parser = LogParser()

    async def run_once(self) -> None:
        path = await self.daily_report()
        await self.telegram.send_report(str(path), f"VOID SYSTEMS daily report {time.strftime('%Y-%m-%d')}")
        self.log("INFO", "reporting", report=str(path))

    async def daily_report(self) -> Path:
        fills = [r for r in self.parser.get_trades_today() if r.get("event") == "fill"]
        risk_events = self.parser.get_risk_events_today()
        errors = self.parser.get_errors_today()
        narrative = await self.ai(
            "Write daily trading desk summary.",
            data={"fills": len(fills), "risk_events": len(risk_events), "errors": len(errors)},
        )
        report_dir = Path("void-systems/intelligence/agents/reports")
        report_dir.mkdir(parents=True, exist_ok=True)
        json_path = report_dir / f"daily_{time.strftime('%Y%m%d')}.json"
        pdf_path = report_dir / f"daily_{time.strftime('%Y%m%d')}.pdf"
        data = {"ts_ns": time.time_ns(), "fills": fills, "risk_events": risk_events, "errors": errors, "narrative": narrative}
        json_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        self._write_pdf(pdf_path, data)
        return pdf_path

    @staticmethod
    def _write_pdf(path: Path, data: dict) -> None:
        try:
            from fpdf import FPDF
            pdf = FPDF()
            pdf.add_page()
            pdf.set_font("Helvetica", size=12)
            pdf.cell(0, 10, "VOID SYSTEMS Daily Report", ln=True)
            pdf.multi_cell(0, 8, f"Fills: {len(data['fills'])}\nRisk events: {len(data['risk_events'])}\nErrors: {len(data['errors'])}\n\n{data.get('narrative','')}")
            pdf.output(str(path))
        except Exception:
            path.write_bytes(b"%PDF-1.4\n% VOID SYSTEMS report unavailable without fpdf2\n")


if __name__ == "__main__":
    run_agent_cli(ReportingAgent())
