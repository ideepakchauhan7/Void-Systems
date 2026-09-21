from __future__ import annotations

import ast
import asyncio
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from agents.trading.session_manager import SessionManager

IST = ZoneInfo("Asia/Kolkata")


class _FakeProc:
    returncode = 0

    async def communicate(self) -> tuple[bytes, bytes]:
        return b"", b""


def _agent_with_no_side_effects(monkeypatch) -> tuple[SessionManager, list[list[str]]]:
    """AGENT_TEST_MODE must be UNSET for this: SessionManager._run_script()
    short-circuits to a no-op under it (the same trap MFT-107/115 already
    hit -- a test-mode no-op cannot prove which argv would really have
    been used). Everything _pre_market_actions()/_post_market_actions()
    could otherwise do to real state is neutralised directly instead:
    config_manager.write_param() and alert() are stood in with recording
    no-ops (so no real config.yaml write or Telegram call is attempted,
    matching MFT-111's precedent of never exercising a side-effecting
    real path just to prove an argv list), and
    asyncio.create_subprocess_exec is replaced with a recording stand-in
    that never actually spawns anything.
    """
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    agent = SessionManager()

    monkeypatch.setattr(agent.config_manager, "write_param", lambda *a, **k: True)

    async def fake_alert(message: str, level: str = "INFO") -> None:
        return None

    agent.alert = fake_alert  # type: ignore[method-assign]

    recorded_cmds: list[list[str]] = []

    async def fake_create_subprocess_exec(*cmd: str, **kwargs: object) -> _FakeProc:
        recorded_cmds.append(list(cmd))
        return _FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    return agent, recorded_cmds


def test_pre_market_hermes_smoke_uses_sys_executable(monkeypatch) -> None:
    agent, recorded_cmds = _agent_with_no_side_effects(monkeypatch)
    now = datetime(2026, 9, 9, 9, 6, tzinfo=IST)
    asyncio.run(agent._pre_market_actions(now, checks={}, completed=set()))
    assert recorded_cmds == [[sys.executable, "void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py", "--test"]]


def test_post_market_eod_sequence_uses_sys_executable_throughout(monkeypatch) -> None:
    agent, recorded_cmds = _agent_with_no_side_effects(monkeypatch)
    # Past every threshold in the EOD schedule (16:15 is the last) so all
    # five subprocess launches in _post_market_actions() fire in one call.
    now = datetime(2026, 9, 9, 16, 20, tzinfo=IST)
    asyncio.run(agent._post_market_actions(now, checks={"open_orders": 0}, completed=set()))

    assert recorded_cmds == [
        [sys.executable, "void-systems/intelligence/agents/trading/session_manager.py", "--snapshot-eod"],
        [sys.executable, "void-systems/infrastructure/ops/reconciliation/full_reconcile.py", "--run-once"],
        [sys.executable, "void-systems/intelligence/agents/layer9_operations/reporting_agent.py", "--test"],
        [sys.executable, "void-systems/intelligence/agents/layer8_portfolio/performance_attribution_agent.py", "--test"],
        [sys.executable, "void-systems/infrastructure/ops/compliance/sebi_monitor.py", "--run-once"],
    ]
    # None of the recorded argvs may fall back to a bare interpreter name.
    for cmd in recorded_cmds:
        assert cmd[0] == sys.executable


def test_no_bare_python3_string_constant_appears_anywhere_in_the_module() -> None:
    """AST-based (walks ast.Constant nodes), not a text search, matching
    the technique MFT-107/111/115 established -- so this fix's own
    explanatory comments, which name the replaced literal by description,
    cannot trip a false positive either way."""
    source = Path("void-systems/intelligence/agents/trading/session_manager.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    string_constants = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "python3" not in string_constants


def test_session_manager_identifies_holiday_as_closed(monkeypatch) -> None:
    agent, _ = _agent_with_no_side_effects(monkeypatch)
    # Republic Day (Friday 2024-01-26) during normal trading hours (10:30 IST)
    holiday_dt = datetime(2024, 1, 26, 10, 30, tzinfo=IST)
    assert agent._phase(holiday_dt) == "CLOSED"

    # Ordinary trading day (Thursday 2024-01-25) at 10:30 IST
    trading_dt = datetime(2024, 1, 25, 10, 30, tzinfo=IST)
    assert agent._phase(trading_dt) == "MARKET"
