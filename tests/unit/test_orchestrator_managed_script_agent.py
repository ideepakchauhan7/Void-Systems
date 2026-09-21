from __future__ import annotations

import ast
import asyncio
import os
import sys
from pathlib import Path

from agents.layer10_orchestrator.orchestrator import DataPipelineManagedAgent


class _FakeProc:
    """Stands in for the object asyncio.create_subprocess_exec() returns,
    recording only what run_once() actually reads from it."""

    returncode = 0

    async def communicate(self) -> tuple[bytes, bytes]:
        return b"", b""


def test_managed_script_agent_launches_its_subprocess_via_sys_executable(monkeypatch) -> None:
    """MFT-116: ManagedScriptAgent.run_once() runs as part of the
    orchestrator process itself, which start_agent_orchestrator.sh always
    launches under .venv/bin/python (MFT-112) -- so the nested per-agent
    subprocess it spawns must use sys.executable, not the literal
    "python3" that used to hardcode a possibly-different interpreter.

    AGENT_TEST_MODE is left set (it already makes run_once() treat the
    script as due immediately and requests "--test" in the child argv),
    but asyncio.create_subprocess_exec itself is replaced with a recording
    stand-in so the real argv is observable without actually spawning
    void-systems/intelligence/agents/research/data_pipeline.py as a child process.
    """
    os.environ["AGENT_TEST_MODE"] = "true"
    recorded: dict[str, object] = {}

    async def fake_create_subprocess_exec(*cmd: str, **kwargs: object) -> _FakeProc:
        recorded["cmd"] = list(cmd)
        return _FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)

    agent = DataPipelineManagedAgent()
    asyncio.run(agent.run_once())

    assert recorded["cmd"] == [sys.executable, "void-systems/intelligence/agents/research/data_pipeline.py", "--test"]


def test_no_bare_python3_string_constant_appears_anywhere_in_the_module() -> None:
    """AST-based (walks ast.Constant nodes), not a text search, matching
    the technique MFT-107/111/115 established -- so this fix's own
    explanatory comment, which names the replaced literal by description,
    cannot trip a false positive either way."""
    source = Path("intelligence/agents/layer10_orchestrator/orchestrator.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    string_constants = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "python3" not in string_constants
