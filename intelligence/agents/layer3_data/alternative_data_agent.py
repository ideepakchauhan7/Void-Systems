from __future__ import annotations

import sys
import time
import os
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import read_json, write_json


class AlternativeDataAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("alternative_data_agent", 300, market_hours_only=True)

    async def run_once(self) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            prev = read_json("void-systems/intelligence/agents/signals/alternative_data.json", {})
            self.log("INFO", "alternative_data_test_mode", keys=sorted(prev.keys()))
            return
        announcements = await self._fetch_json("https://www.nseindia.com/api/corporate-announcements")
        prev = read_json("void-systems/intelligence/agents/signals/alternative_data.json", {})
        vix = await self._fetch_vix()
        previous_vix = float(prev.get("vix", vix or 0) or 0)
        pcr_nifty = float(prev.get("pcr_nifty", 0) or 0)
        data = {
            "ts_ns": time.time_ns(),
            "vix": vix,
            "pcr_nifty": pcr_nifty,
            "pcr_banknifty": float(prev.get("pcr_banknifty", 0) or 0),
            "fii_net": float(prev.get("fii_net", 0) or 0),
            "dii_net": float(prev.get("dii_net", 0) or 0),
            "announcements": announcements[:20] if isinstance(announcements, list) else [],
        }
        write_json("void-systems/intelligence/agents/signals/alternative_data.json", data)
        if previous_vix and vix and abs(vix - previous_vix) / previous_vix > 0.15:
            await self.alert(f"India VIX moved >15%: {previous_vix:.2f} -> {vix:.2f}", "WARNING")
        if pcr_nifty > 1.5 or (pcr_nifty and pcr_nifty < 0.5):
            await self.alert(f"NIFTY PCR extreme {pcr_nifty:.2f}", "WARNING")
        self.log("INFO", "alternative_data", vix=vix, pcr_nifty=pcr_nifty, announcements=len(data["announcements"]))

    async def _fetch_json(self, url: str):
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": "Mozilla/5.0"}) as client:
                response = await client.get(url)
                return response.json() if response.status_code < 400 else []
        except Exception:
            return []

    async def _fetch_vix(self) -> float:
        data = await self._fetch_json("https://www.nseindia.com/api/allIndices")
        try:
            for item in data.get("data", []):
                if "VIX" in item.get("index", ""):
                    return float(item.get("last", 0))
        except Exception:
            return 0.0
        return 0.0


if __name__ == "__main__":
    run_agent_cli(AlternativeDataAgent())
