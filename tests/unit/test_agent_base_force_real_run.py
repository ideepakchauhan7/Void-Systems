"""MFT-104: run_agent_cli's --test/--once/--run-once all forced
AGENT_TEST_MODE on and there was no way to perform one real (non-test-mode)
run without bypassing the helper by hand -- these tests pin the fix:
AgentBase.force_real_once() and run_agent_cli's new --force-real-run /
--i-accept-control-plane-risk flags."""

from __future__ import annotations

import asyncio
import os
from typing import Any

import pytest

from agents.shared.agent_base import AgentBase, run_agent_cli


class _RecordingAgent(AgentBase):
    """A minimal concrete AgentBase for testing run_once()'s execution
    context directly, without any real agent's own network/file side
    effects. TOUCHES_CONTROL_PLANE is set per-test via a subclass or a
    direct class-attribute override -- never via a real control-plane
    call, so these tests never touch InternalAPIClient/ConfigManager for
    real regardless of AGENT_TEST_MODE."""

    def __init__(self, market_hours_only: bool = True) -> None:
        super().__init__("recording_agent", 60, market_hours_only=market_hours_only)
        self.run_once_calls: list[dict[str, Any]] = []

    async def run_once(self) -> None:
        self.run_once_calls.append(
            {
                "agent_test_mode": os.environ.get("AGENT_TEST_MODE"),
                "market_hours_only_during_call": self.market_hours_only,
            }
        )


class _ControlPlaneAgent(_RecordingAgent):
    TOUCHES_CONTROL_PLANE = True


def _agent(monkeypatch, argv: list[str], market_hours_only: bool = True) -> _RecordingAgent:
    monkeypatch.setattr("sys.argv", argv)
    return _RecordingAgent(market_hours_only=market_hours_only)


# ---------------------------------------------------------------------------
# force_real_once() itself
# ---------------------------------------------------------------------------


def test_force_real_once_clears_agent_test_mode_even_if_preset(monkeypatch) -> None:
    # The exact hazard the method's own docstring names: an operator whose
    # shell still has AGENT_TEST_MODE=true exported from an earlier session
    # must not silently get a no-op while believing they forced a real run.
    monkeypatch.setenv("AGENT_TEST_MODE", "true")
    agent = _agent(monkeypatch, ["recording_agent.py"])
    ok = asyncio.run(agent.force_real_once())
    assert ok is True
    assert len(agent.run_once_calls) == 1
    assert agent.run_once_calls[0]["agent_test_mode"] is None


def test_force_real_once_bypasses_market_hours_only_during_the_call(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    agent = _agent(monkeypatch, ["recording_agent.py"], market_hours_only=True)
    assert agent.market_hours_only is True
    asyncio.run(agent.force_real_once())
    assert agent.run_once_calls[0]["market_hours_only_during_call"] is False


def test_force_real_once_restores_market_hours_only_after_the_call(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    agent = _agent(monkeypatch, ["recording_agent.py"], market_hours_only=True)
    asyncio.run(agent.force_real_once())
    assert agent.market_hours_only is True


def test_force_real_once_restores_market_hours_only_even_when_it_was_false(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    agent = _agent(monkeypatch, ["recording_agent.py"], market_hours_only=False)
    asyncio.run(agent.force_real_once())
    assert agent.market_hours_only is False


# ---------------------------------------------------------------------------
# run_agent_cli()'s new flags
# ---------------------------------------------------------------------------


def test_force_real_run_is_refused_for_a_control_plane_agent_without_the_risk_flag(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["control_plane_agent.py", "--force-real-run"])
    agent = _ControlPlaneAgent()
    with pytest.raises(SystemExit) as exc_info:
        run_agent_cli(agent)
    assert exc_info.value.code == 2
    # The refusal must happen BEFORE any execution -- run_once() never ran.
    assert agent.run_once_calls == []


def test_force_real_run_proceeds_for_a_control_plane_agent_with_the_risk_flag_accepted(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setattr(
        "sys.argv",
        ["control_plane_agent.py", "--force-real-run", "--i-accept-control-plane-risk"],
    )
    agent = _ControlPlaneAgent()
    with pytest.raises(SystemExit) as exc_info:
        run_agent_cli(agent)
    assert exc_info.value.code == 0
    assert len(agent.run_once_calls) == 1
    assert agent.run_once_calls[0]["agent_test_mode"] is None


def test_force_real_run_proceeds_without_the_risk_flag_for_a_non_control_plane_agent(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    agent = _agent(monkeypatch, ["recording_agent.py", "--force-real-run"])
    with pytest.raises(SystemExit) as exc_info:
        run_agent_cli(agent)
    assert exc_info.value.code == 0
    assert len(agent.run_once_calls) == 1
    assert agent.run_once_calls[0]["agent_test_mode"] is None


def test_the_risk_flag_alone_without_force_real_run_does_nothing_special(monkeypatch) -> None:
    # --i-accept-control-plane-risk with no --force-real-run must not, by
    # itself, trigger a real run -- it only ever matters alongside the flag
    # that actually requests one.
    monkeypatch.setattr("sys.argv", ["control_plane_agent.py", "--test", "--i-accept-control-plane-risk"])
    agent = _ControlPlaneAgent()
    with pytest.raises(SystemExit) as exc_info:
        run_agent_cli(agent)
    assert exc_info.value.code == 0
    assert agent.run_once_calls[0]["agent_test_mode"] == "true"


def test_once_and_test_flags_remain_unchanged_and_still_force_test_mode(monkeypatch) -> None:
    """Regression pin: --once/--run-once/--test must still mean exactly
    what they always have -- one SAFE (AGENT_TEST_MODE) run -- even for a
    TOUCHES_CONTROL_PLANE agent, and even though --force-real-run now
    exists as a separate, unambiguous flag."""
    for flag in ("--test", "--once", "--run-once"):
        monkeypatch.setattr("sys.argv", ["control_plane_agent.py", flag])
        agent = _ControlPlaneAgent()
        with pytest.raises(SystemExit) as exc_info:
            run_agent_cli(agent)
        assert exc_info.value.code == 0
        assert agent.run_once_calls[0]["agent_test_mode"] == "true"


def test_no_flags_at_all_still_runs_the_daemon_loop_not_a_one_shot(monkeypatch) -> None:
    """--force-real-run must not become the default path merely because it
    exists now -- an agent invoked with no flags must still fall through to
    agent.start() (the daemon loop), unchanged from before this task."""
    monkeypatch.setattr("sys.argv", ["recording_agent.py"])
    agent = _RecordingAgent()
    started = {"called": False}

    def fake_start() -> None:
        started["called"] = True

    agent.start = fake_start  # type: ignore[method-assign]
    run_agent_cli(agent)
    assert started["called"] is True
    assert agent.run_once_calls == []
