from __future__ import annotations

import ast
import asyncio
import json
import os
from pathlib import Path

from agents.layer6_strategy.regime_detection_agent import RegimeDetectionAgent


class _RecordingAPI:
    """Stands in for InternalAPIClient to record whether reload_config() was
    called, without touching the network. AGENT_TEST_MODE already makes the
    real client's reload_config() a safe no-op, but it does not record
    whether it was CALLED -- which is the thing this test needs to see."""

    def __init__(self) -> None:
        self.reload_config_calls = 0

    async def reload_config(self) -> bool:
        self.reload_config_calls += 1
        return True


def _agent(tmp_path: Path, monkeypatch) -> RegimeDetectionAgent:
    os.environ["AGENT_TEST_MODE"] = "true"
    monkeypatch.chdir(tmp_path)
    agent = RegimeDetectionAgent()
    agent.api = _RecordingAPI()  # type: ignore[assignment]
    # MemoryManager resolves its on-disk store independent of CWD (not
    # relative to the chdir above), so log_event()/remember() would
    # otherwise append real rows to the repo's tracked
    # void-systems/intelligence/agents/shared/memory/store/*.jsonl on every test run -- confirmed by
    # git status after an earlier version of this test polluted it.
    # log_event() and remember() both already guard on self.mem is None
    # (see agent_base.py), so this is the intended way to disable memory
    # for a unit test, not a workaround.
    agent.mem = None
    return agent


# MFT-107: regime_detection_agent.py never writes config.yaml -- only
# void-systems/intelligence/agents/signals/market_regime.json -- so its unconditional
# await self.api.reload_config() at the end of every scheduled run (every
# 30 minutes during market hours) had nothing behind it to justify sending
# POST /internal/config/reload to the live engine. These tests pin the
# fix: the call is gone entirely, not merely gated, since gating it behind
# a "did I just write config" check would always be false for this agent.


def test_run_once_never_calls_reload_config(tmp_path: Path, monkeypatch) -> None:
    agent = _agent(tmp_path, monkeypatch)

    asyncio.run(agent.run_once())

    assert agent.api.reload_config_calls == 0


def test_run_once_never_calls_reload_config_even_on_a_regime_change(
    tmp_path: Path, monkeypatch
) -> None:
    # A regime change is the one branch with extra side effects (an alert,
    # a memory log event) -- worth covering separately in case a future
    # edit adds the reload call back inside that branch specifically.
    agent = _agent(tmp_path, monkeypatch)
    signals_dir = tmp_path / "void-systems" / "intelligence" / "agents" / "signals"
    signals_dir.mkdir(parents=True, exist_ok=True)
    (signals_dir / "market_regime.json").write_text(
        json.dumps({"regime": "TRENDING_BULL"}), encoding="utf-8"
    )
    (signals_dir / "alternative_data.json").write_text(
        json.dumps({"vix": 40.0}), encoding="utf-8"
    )  # vix > 25 forces HIGH_VOL, guaranteed to differ from the seeded TRENDING_BULL

    asyncio.run(agent.run_once())

    written = json.loads((signals_dir / "market_regime.json").read_text(encoding="utf-8"))
    assert written["regime"] == "HIGH_VOL"
    assert agent.api.reload_config_calls == 0


def test_run_once_still_writes_the_regime_signal(tmp_path: Path, monkeypatch) -> None:
    # The fix must not have collaterally removed the agent's actual output --
    # only the unjustified config reload.
    agent = _agent(tmp_path, monkeypatch)

    asyncio.run(agent.run_once())

    written_path = tmp_path / "void-systems" / "intelligence" / "agents" / "signals" / "market_regime.json"
    assert written_path.exists()
    written = json.loads(written_path.read_text(encoding="utf-8"))
    assert "regime" in written
    assert "confidence" in written


def test_reload_config_is_never_called_anywhere_in_the_module() -> None:
    """A cheap, direct guard against the call being silently reintroduced --
    walks the module's own AST rather than only observing run_once()'s
    behavior. Checks the AST, not the raw source text, deliberately: the
    fix's own explanatory comment above mentions "reload_config" by name
    (to say why it was removed), and a plain substring search over the
    source would trip on that comment. Comments are not nodes, so the AST
    walk only ever sees a real attribute access or call."""
    source = Path("void-systems/intelligence/agents/layer6_strategy/regime_detection_agent.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    attr_names = {
        node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
    }
    assert "reload_config" not in attr_names
