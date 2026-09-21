from __future__ import annotations

import json
import os
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from agents.layer1_infrastructure.dead_mans_switch_agent import DeadMansSwitchAgent


@pytest.fixture(autouse=True)
def test_mode_env():
    os.environ["AGENT_TEST_MODE"] = "true"
    yield
    os.environ.pop("AGENT_TEST_MODE", None)


def test_dead_mans_switch_default_path():
    agent = DeadMansSwitchAgent()
    # If config.yaml has /tmp/trading_heartbeat or is default
    assert agent.heartbeat_path == Path("/tmp/trading_heartbeat")


def test_dead_mans_switch_constructor_override(tmp_path: Path):
    custom = tmp_path / "custom_heartbeat"
    agent = DeadMansSwitchAgent(heartbeat_path=custom)
    assert agent.heartbeat_path == custom


def test_dead_mans_switch_setter_override(tmp_path: Path):
    agent = DeadMansSwitchAgent()
    custom = tmp_path / "setter_heartbeat"
    agent.heartbeat_path = custom
    assert agent.heartbeat_path == custom


def test_dead_mans_switch_config_override(tmp_path: Path):
    cfg_file = tmp_path / "custom_config.json"
    hb_file = tmp_path / "from_config_heartbeat"
    cfg_file.write_text(json.dumps({"heartbeat_path": str(hb_file)}), encoding="utf-8")

    agent = DeadMansSwitchAgent(config_path=cfg_file)
    assert agent.heartbeat_path == hb_file


@pytest.mark.asyncio
async def test_dead_mans_switch_run_once_healthy(tmp_path: Path):
    hb_file = tmp_path / "heartbeat"
    hb_file.write_text(str(int(time.time() * 1_000_000_000)), encoding="utf-8")

    agent = DeadMansSwitchAgent(heartbeat_path=hb_file)
    agent.alert = AsyncMock()
    agent.api.trigger_killswitch = AsyncMock()
    agent.api.get_health = AsyncMock(return_value={"status": "ok"})

    await agent.run_once()

    agent.alert.assert_not_called()
    agent.api.trigger_killswitch.assert_not_called()


@pytest.mark.asyncio
async def test_dead_mans_switch_run_once_delayed(tmp_path: Path):
    hb_file = tmp_path / "heartbeat"
    delayed_ts = time.time() - 35.0  # 35 seconds ago
    hb_file.write_text(str(int(delayed_ts * 1_000_000_000)), encoding="utf-8")

    agent = DeadMansSwitchAgent(heartbeat_path=hb_file)
    agent.alert = AsyncMock()
    agent.api.trigger_killswitch = AsyncMock()
    agent.api.get_health = AsyncMock(return_value={"status": "ok"})

    await agent.run_once()

    agent.alert.assert_called_once()
    assert "delayed" in agent.alert.call_args[0][0]
    assert agent.alert.call_args[0][1] == "WARNING"
    agent.api.trigger_killswitch.assert_not_called()


@pytest.mark.asyncio
async def test_dead_mans_switch_run_once_stale(tmp_path: Path):
    hb_file = tmp_path / "heartbeat"
    stale_ts = time.time() - 70.0  # 70 seconds ago
    hb_file.write_text(str(int(stale_ts * 1_000_000_000)), encoding="utf-8")

    agent = DeadMansSwitchAgent(heartbeat_path=hb_file)
    agent.alert = AsyncMock()
    agent.api.trigger_killswitch = AsyncMock()
    agent.api.get_health = AsyncMock(return_value={"status": "ok"})

    await agent.run_once()

    agent.alert.assert_called_once()
    assert "lost" in agent.alert.call_args[0][0]
    assert agent.alert.call_args[0][1] == "CRITICAL"
    agent.api.trigger_killswitch.assert_called_once()


@pytest.mark.asyncio
async def test_dead_mans_switch_run_once_missing(tmp_path: Path):
    missing_file = tmp_path / "non_existent_heartbeat"

    agent = DeadMansSwitchAgent(heartbeat_path=missing_file)
    agent.alert = AsyncMock()
    agent.api.trigger_killswitch = AsyncMock()
    agent.api.get_health = AsyncMock(return_value={"status": "ok"})

    await agent.run_once()

    agent.alert.assert_called_once()
    assert "missing" in agent.alert.call_args[0][0]
    assert agent.alert.call_args[0][1] == "CRITICAL"
    agent.api.trigger_killswitch.assert_called_once()
