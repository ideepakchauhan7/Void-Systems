from __future__ import annotations

import sys
import os
from datetime import date
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.log_parser import LogParser
from agents.shared.storage import SQLiteStore


class PnLRiskAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call trigger_killswitch()/pause_trading()/reload_config()

    def __init__(self) -> None:
        super().__init__("pnl_risk_agent", 60, market_hours_only=True)
        self.config = ConfigManager()
        self.store = SQLiteStore()
        self.parser = LogParser()
        self.trades_log_start_line = self._line_count(Path("logs/trades.log"))
        self.session_id = f"{date.today().isoformat()}:{os.getpid()}"
        self.peak_key = f"peak_pnl_session:{self.session_id}"

    async def run_once(self) -> None:
        pnl = await self.api.get_pnl()
        cfg = self.config.read()
        current = float(pnl.get("total_pnl_paise", pnl.get("daily_pnl_paise", 0)) or 0)
        dll = float(cfg.get("daily_loss_limit", 0) or 0) * 100.0
        peak = max(float(self.store.get_json(self.peak_key, current)), current)
        self.store.set_json(self.peak_key, peak)
        drawdown = peak - current
        dll_used = abs(current) / dll * 100.0 if current < 0 and dll > 0 else 0.0
        test_mode = os.getenv("AGENT_TEST_MODE") == "true"
        if dll_used > 100:
            await self.alert(f"DLL breached {dll_used:.1f}%", "CRITICAL")
            if not test_mode:
                await self.api.trigger_killswitch("DLL breached")
        elif dll_used > 80:
            new_limit = max(1, int(float(cfg.get("max_position_qty", 1)) * 0.5))
            if not test_mode:
                self.config.write_param(".", "max_position_qty", new_limit)
                await self.api.reload_config()
            await self.alert(f"DLL usage {dll_used:.1f}%; reduced max_position_qty to {new_limit}", "CRITICAL")
        elif dll_used > 50:
            await self.alert(f"DLL usage warning {dll_used:.1f}%", "WARNING")
        fills = [r for r in self._session_trade_rows() if r.get("event") == "fill"]
        losing_streak = self._losing_streak()
        if losing_streak >= 10:
            if not test_mode:
                await self.api.pause_trading("10 consecutive losing fills")
        elif losing_streak >= 5:
            await self.alert(f"Losing streak warning: {losing_streak}", "WARNING")
        self.log("INFO", "pnl_risk", current_pnl_paise=current, peak_pnl_paise=peak,
                 intraday_drawdown_paise=drawdown, dll_used_pct=dll_used, fills=len(fills), losing_streak=losing_streak)

    def _losing_streak(self) -> int:
        streak = 0
        rows = self._session_trade_rows()
        for row in reversed(rows):
            if row.get("event") != "pnl_update":
                continue
            if float(row.get("realized_paise", 0) or 0) < 0:
                streak += 1
            else:
                break
        return streak

    def _session_trade_rows(self) -> list[dict]:
        path = Path("logs/trades.log")
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[self.trades_log_start_line:]
        rows: list[dict] = []
        for line in lines[-500:]:
            try:
                import json
                row = json.loads(line)
            except Exception:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows

    @staticmethod
    def _line_count(path: Path) -> int:
        if not path.exists():
            return 0
        return len(path.read_text(encoding="utf-8", errors="ignore").splitlines())


if __name__ == "__main__":
    run_agent_cli(PnLRiskAgent())
