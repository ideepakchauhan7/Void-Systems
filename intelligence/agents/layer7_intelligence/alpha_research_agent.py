from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.log_parser import LogParser
from agents.shared.utils import read_json, run_command


class AlphaResearchAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("alpha_research_agent", 7 * 24 * 60 * 60, market_hours_only=False)
        self.parser = LogParser()

    async def run_once(self) -> None:
        trades = self.parser.get_trades_today()
        stats = self._stats_from_market_data()
        perf = {"fills": len([t for t in trades if t.get("event") == "fill"])}
        trade_context = {"trade_count": len(trades), "trades": trades}
        result = await self.ai(
            "Research 3 new alpha hypotheses.",
            data={"stats": stats, "performance": perf, "trade_context": trade_context},
        )
        hypotheses = {"result": result} if result else {}
        proposal_path = Path(f"void-systems/intelligence/agents/proposals/alpha_{time.strftime('%Y%m%d')}.md")
        proposal_path.parent.mkdir(parents=True, exist_ok=True)
        proposal_path.write_text(self._render_markdown(stats, perf, hypotheses), encoding="utf-8")
        if Path("build/backtest_runner").exists() and os.getenv("AGENT_TEST_MODE") != "true":
            run_command(["./build/backtest_runner", "--config=config.yaml", "--replay=data/market_data/prod_replay.jsonl", f"--out-dir=agents/reports/alpha_backtest_{time.strftime('%Y%m%d')}"], timeout=60)
        self.remember("last_alpha_research", {"date": time.strftime("%Y-%m-%d"), "result": str(hypotheses)[:500]}, importance=5)
        self.log_event("ALPHA_RESEARCH", "Weekly research complete", {"summary": str(hypotheses)[:200]})
        await self.alert(f"Alpha research proposal written: {proposal_path}", "INFO")
        self.log("INFO", "alpha_research", proposal=str(proposal_path), stats=stats)

    def _stats_from_market_data(self) -> dict:
        stats = read_json("void-systems/research/data/market_data/stats.json", {}).get("stats", {})
        return {"instrument_count": len(stats), "stats": stats}

    @staticmethod
    def _render_markdown(stats: dict, perf: dict, hypotheses: dict) -> str:
        return f"# Alpha Research {time.strftime('%Y-%m-%d')}\n\n## Stats\n\n```json\n{stats}\n```\n\n## Performance\n\n```json\n{perf}\n```\n\n## Hypotheses\n\n```json\n{hypotheses}\n```\n"


if __name__ == "__main__":
    run_agent_cli(AlphaResearchAgent())
