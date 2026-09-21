from __future__ import annotations

import sys
import os
from datetime import date
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.storage import SQLiteStore


class DrawdownControlAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.trigger_killswitch()/pause_trading()/reload_config()

    def __init__(self) -> None:
        super().__init__("drawdown_control_agent", 60, market_hours_only=True)
        self.store = SQLiteStore()
        self.config = ConfigManager()
        self.session_id = f"{date.today().isoformat()}:{os.getpid()}"
        self.peak_key = f"portfolio_peak_equity_session:{self.session_id}"

    async def run_once(self) -> None:
        pnl = await self.api.get_pnl()
        current = float(pnl.get("total_pnl_paise", pnl.get("daily_pnl_paise", 0)) or 0)
        cfg = self.config.read()
        capital_rupees = float(
            cfg.get("trading_capital", cfg.get("portfolio_capital", cfg.get("max_gross_exposure", 0))) or 0
        )
        if capital_rupees <= 0:
            capital_rupees = max(float(cfg.get("daily_loss_limit", 0) or 0) * 10.0, 1.0)
        capital_paise = capital_rupees * 100.0
        current_equity = capital_paise + current
        peak = max(float(self.store.get_json(self.peak_key, current_equity)), current_equity)
        self.store.set_json(self.peak_key, peak)
        drawdown_paise = max(0.0, peak - current_equity)
        dd_pct = drawdown_paise / peak * 100.0 if peak > 0 else 0.0
        dll_paise = float(cfg.get("daily_loss_limit", 0) or 0) * 100.0
        min_action_drawdown = max(1000.0, dll_paise * 0.10)
        action = "none"
        test_mode = os.getenv("AGENT_TEST_MODE") == "true"
        if drawdown_paise < min_action_drawdown:
            action = "none"
        elif dd_pct > 12:
            action = "killswitch"
            if not test_mode:
                await self.api.trigger_killswitch("max drawdown breach")
        elif dd_pct > 8:
            action = "halt_entries"
            if not test_mode:
                await self.api.pause_trading("drawdown above 8 percent")
        elif dd_pct > 5:
            action = "reduce_limits"
            current_limit = int(cfg.get("max_position_qty", 1) or 1)
            if not test_mode:
                self.config.write_param(".", "max_position_qty", max(1, current_limit // 2))
                await self.api.reload_config()
        elif dd_pct > 3:
            await self.alert(f"Portfolio drawdown warning {dd_pct:.2f}%", "WARNING")
        self.log(
            "INFO",
            "drawdown_control",
            current_pnl_paise=current,
            capital_paise=capital_paise,
            current_equity_paise=current_equity,
            peak_equity_paise=peak,
            drawdown_paise=drawdown_paise,
            drawdown_pct=dd_pct,
            min_action_drawdown_paise=min_action_drawdown,
            action=action,
        )


if __name__ == "__main__":
    run_agent_cli(DrawdownControlAgent())
