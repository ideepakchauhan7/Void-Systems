from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, IST, run_agent_cli
from agents.shared.utils import read_json, write_json


class MacroDataAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("macro_data_agent", 30 * 60, market_hours_only=False)

    async def run_once(self) -> None:
        calendar = read_json("void-systems/research/data/reference_data/calendar.json", {"events": []})
        today = datetime.now(IST).date().isoformat()
        events = []
        for event in calendar.get("events", []):
            if event.get("date") == today and str(event.get("impact", "")).upper() in {"HIGH", "MEDIUM"}:
                events.append(event)
        indicators = await self._fetch_indicators()
        output = {
            "ts_ns": time.time_ns(),
            "events": events,
            "usd_inr": indicators.get("usd_inr", 0),
            "crude_oil": indicators.get("crude_oil", 0),
        }
        write_json("void-systems/intelligence/agents/signals/macro_events.json", output)
        for event in events:
            await self.alert(f"Macro event today: {event.get('name', 'event')} at {event.get('time_ist', '')}", "WARNING")
        self.log("INFO", "macro_data", event_count=len(events), **indicators)

    async def _fetch_indicators(self) -> dict:
        return {"usd_inr": 0.0, "crude_oil": 0.0}


if __name__ == "__main__":
    run_agent_cli(MacroDataAgent())
