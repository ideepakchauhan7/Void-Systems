from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore
from agents.shared.utils import run_command


class DeploymentAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("deployment_agent", 60, market_hours_only=False)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        rc, commit, _ = run_command(["git", "rev-parse", "HEAD"], timeout=3)
        if rc != 0:
            self.log("INFO", "deployment_skip_no_git")
            return
        commit = commit.strip()
        last = self.store.get_json("last_seen_commit", "")
        if last == commit:
            self.log("DEBUG", "deployment_no_new_commit", commit=commit)
            return
        test_rc, _, test_err = run_command(["./build/prod_core_tests"], timeout=120)
        if test_rc != 0:
            await self.alert(f"Deployment tests failed for {commit}: {test_err[-300:]}", "CRITICAL")
            return
        self.store.set_json("last_seen_commit", commit)
        self.log("INFO", "deployment_validated_new_commit", commit=commit)
        await self.alert(f"New commit validated in tests: {commit[:12]}. Live deploy requires manual approval.", "INFO")


if __name__ == "__main__":
    run_agent_cli(DeploymentAgent())
