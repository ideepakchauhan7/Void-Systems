from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import append_jsonl


class KillSwitchAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once()/_execute_kill() call self.api.trigger_killswitch()

    def __init__(self) -> None:
        super().__init__("kill_switch_agent", 1, market_hours_only=False)
        self.queue = Path("void-systems/intelligence/agents/signals/kill_signal_queue.jsonl")
        self.offset = 0

    def start(self) -> None:
        asyncio.run(self._listen())

    async def _listen(self) -> None:
        self.running = True
        self.log("INFO", "kill_switch_listener_started")
        while self.running:
            await self.run_once()
            await asyncio.sleep(0.5)

    async def run_once(self) -> None:
        self.queue.parent.mkdir(parents=True, exist_ok=True)
        if not self.queue.exists():
            self.queue.touch()
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.log("INFO", "kill_switch_test_mode", queue=str(self.queue))
            return
        with self.queue.open("r", encoding="utf-8") as f:
            f.seek(self.offset)
            lines = f.readlines()
            self.offset = f.tell()
        for line in lines:
            try:
                signal = json.loads(line)
            except Exception:
                continue
            await self._execute_kill(signal.get("source", "unknown"), signal.get("reason", "no reason provided"))

    async def _execute_kill(self, source: str, reason: str) -> None:
        positions = await self.api.get_positions()
        acknowledged = False
        for _ in range(5):
            acknowledged = await self.api.trigger_killswitch(reason)
            if acknowledged:
                break
            await asyncio.sleep(1)
        await asyncio.sleep(5)
        remaining = await self.api.get_positions()
        if remaining:
            await self.api.trigger_killswitch(reason)
        event = {
            "ts_ns": time.time_ns(),
            "trigger_source": source,
            "reason": reason,
            "acknowledged": acknowledged,
            "positions_at_trigger": positions,
            "positions_after": remaining,
        }
        append_jsonl("void-systems/intelligence/agents/logs/kill_events.jsonl", event)
        await self.alert(f"KILL SWITCH TRIGGERED source={source} reason={reason}", "CRITICAL")
        self.log("CRITICAL", "kill_switch_triggered", **event)


if __name__ == "__main__":
    run_agent_cli(KillSwitchAgent())
