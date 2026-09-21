from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager


class DeadMansSwitchAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.trigger_killswitch()

    def __init__(
        self,
        config_path: str | Path = "config.yaml",
        heartbeat_path: str | Path | None = None,
    ) -> None:
        super().__init__("dead_mans_switch_agent", 10, market_hours_only=False)
        self.config_manager = ConfigManager(config_path)
        self._heartbeat_path_override: Path | None = Path(heartbeat_path) if heartbeat_path is not None else None

    @property
    def heartbeat_path(self) -> Path:
        if self._heartbeat_path_override is not None:
            return self._heartbeat_path_override
        cfg = self.config_manager.read()
        return Path(cfg.get("heartbeat_path", "/tmp/trading_heartbeat"))

    @heartbeat_path.setter
    def heartbeat_path(self, val: str | Path) -> None:
        self._heartbeat_path_override = Path(val)

    async def run_once(self) -> None:
        action = "none"
        age_s = None
        if not self.heartbeat_path.exists():
            action = "killswitch_missing_heartbeat"
            await self.alert("Heartbeat file missing", "CRITICAL")
            await self.api.trigger_killswitch("Dead mans switch - heartbeat file missing")
        else:
            ts = self._parse_timestamp(self.heartbeat_path.read_text(encoding="utf-8", errors="ignore").strip())
            age_s = max(0.0, time.time() - ts)
            if age_s > 60:
                action = "killswitch_lost_heartbeat"
                await self.alert(f"Heartbeat lost age={age_s:.1f}s", "CRITICAL")
                await self.api.trigger_killswitch("Dead mans switch - no heartbeat")
            elif age_s > 30:
                action = "warning_delayed_heartbeat"
                await self.alert(f"Heartbeat delayed age={age_s:.1f}s", "WARNING")
        health = await self.api.get_health()
        self.log("INFO", "dead_mans_check", heartbeat_age_s=age_s, action_taken=action, internal_health=health)

    @staticmethod
    def _parse_timestamp(text: str) -> float:
        try:
            value = float(text)
            return value / 1_000_000_000.0 if value > 10_000_000_000 else value
        except Exception:
            return 0.0


if __name__ == "__main__":
    run_agent_cli(DeadMansSwitchAgent())
