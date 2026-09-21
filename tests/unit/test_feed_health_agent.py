from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

from agents.layer2_connectivity.feed_health_agent import FeedHealthAgent


class _MockAPI:
    def __init__(self, health_data: dict[str, Any]) -> None:
        self.health_data = health_data
        self.pause_called = False
        self.pause_reason = ""

    async def get_health(self) -> dict[str, Any]:
        return self.health_data

    async def pause_trading(self, reason: str) -> bool:
        self.pause_called = True
        self.pause_reason = reason
        return True


class _MockStore:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get_json(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set_json(self, key: str, value: Any) -> None:
        self.data[key] = value


def _create_agent(tmp_path: Path, monkeypatch, health_data: dict[str, Any]) -> tuple[FeedHealthAgent, list[tuple[str, str]]]:
    os.environ["AGENT_TEST_MODE"] = "true"
    monkeypatch.chdir(tmp_path)
    agent = FeedHealthAgent()
    agent.api = _MockAPI(health_data)  # type: ignore[assignment]
    agent.store = _MockStore()  # type: ignore[assignment]
    agent.mem = None
    alerts: list[tuple[str, str]] = []

    async def mock_alert(msg: str, level: str = "INFO") -> None:
        alerts.append((msg, level))

    agent.alert = mock_alert  # type: ignore[assignment]
    return agent, alerts


def test_feed_health_agent_handles_health_without_expected_minimum_tick_count(tmp_path: Path, monkeypatch) -> None:
    """MFT-074: Verify that when expected_minimum_tick_count is absent from health,
    the agent operates honestly without raising KeyError or assuming fictitious 1."""
    monkeypatch.delenv("EXPECTED_MINIMUM_TICK_COUNT", raising=False)
    now_s = time.time()
    health = {
        "ok": True,
        "last_tick_timestamp": int(now_s * 1_000_000_000),
        "tick_count_per_minute": 0,  # 0 ticks, but fresh timestamp
    }
    agent, alerts = _create_agent(tmp_path, monkeypatch, health)
    monkeypatch.setattr(agent, "is_market_hours", lambda: True)

    asyncio.run(agent.run_once())

    # Staleness is ~0s, so status is OK, no alerts
    assert len(alerts) == 0


def test_feed_health_agent_honors_configured_expected_minimum_ticks(tmp_path: Path, monkeypatch) -> None:
    """MFT-074: If EXPECTED_MINIMUM_TICK_COUNT is configured via env, the agent warns
    when tick count falls below the configured threshold during market hours."""
    monkeypatch.setenv("EXPECTED_MINIMUM_TICK_COUNT", "10")
    now_s = time.time()
    health = {
        "ok": True,
        "last_tick_timestamp": int(now_s * 1_000_000_000),
        "tick_count_per_minute": 5,  # 5 < 10 threshold
    }
    agent, alerts = _create_agent(tmp_path, monkeypatch, health)
    monkeypatch.setattr(agent, "is_market_hours", lambda: True)

    logged_status = []

    def mock_log(level: str, event: str, **kwargs: Any) -> None:
        logged_status.append(kwargs.get("status"))

    agent.log = mock_log  # type: ignore[assignment]

    asyncio.run(agent.run_once())

    assert logged_status == ["WARNING"]
