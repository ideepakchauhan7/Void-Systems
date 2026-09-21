from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.utils import run_command


class ParameterOptimizationAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("parameter_optimization_agent", 7 * 24 * 60 * 60, market_hours_only=False)
        self.config = ConfigManager()

    async def run_once(self) -> None:
        out_dir = f"void-systems/intelligence/agents/reports/optimizer_{time.strftime('%Y%m%d')}"
        if Path("build/optimizer_runner").exists() and os.getenv("AGENT_TEST_MODE") != "true":
            run_command(["./build/optimizer_runner", "--config=config.yaml", "--replay=data/market_data/prod_replay.jsonl", f"--out-dir={out_dir}"], timeout=120)
        result_path = Path(out_dir) / "optimizer_results.json"
        results = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else []
        top = results[:10] if isinstance(results, list) else []
        recommendation = await self.ai_json("Compare parameter sets and select the robust set, penalizing overfitting.", data={"top": top})
        proposal = Path(f"void-systems/intelligence/agents/proposals/params_{time.strftime('%Y%m%d')}.json")
        proposal.parent.mkdir(parents=True, exist_ok=True)
        proposal.write_text(json.dumps({"top": top, "recommendation": recommendation}, indent=2) + "\n", encoding="utf-8")
        await self.alert(f"Parameter optimization proposal written: {proposal}", "INFO")
        self.log("INFO", "parameter_optimization", proposal=str(proposal), result_count=len(top))


if __name__ == "__main__":
    run_agent_cli(ParameterOptimizationAgent())
