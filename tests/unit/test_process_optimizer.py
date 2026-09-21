from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

from agents.shared.process_optimizer import ProcessOptimizer


class _RecordingPopen:
    """Stands in for subprocess.Popen to record the argv it was called
    with, without actually spawning a process. MFT-116's fix routes
    launch_agent_script() through preferred_interpreter(); this proves the
    resolved interpreter actually reaches Popen's argv, not just that the
    helper function returns the right string in isolation."""

    def __init__(self, argv: list[str], **kwargs: object) -> None:
        self.argv = argv


def test_preferred_interpreter_defaults_to_sys_executable_for_normal_agents(monkeypatch) -> None:
    # This module has no current caller, but per the single-interpreter
    # policy any legitimate one already runs under .venv/bin/python --
    # sys.executable (whatever interpreter is executing this code) is the
    # correct fallback in the absence of an explicit PYTHON_BIN override.
    monkeypatch.delenv("PYTHON_BIN", raising=False)
    assert ProcessOptimizer.preferred_interpreter("kill_switch_agent") == sys.executable


def test_preferred_interpreter_honors_python_bin_override(monkeypatch) -> None:
    # The explicit escape hatch (mirroring void-systems/infrastructure/ops/scripts/*.sh's own
    # PYTHON_BIN convention from MFT-112) must still win over the default.
    monkeypatch.setenv("PYTHON_BIN", "/opt/custom/bin/python3.11")
    assert ProcessOptimizer.preferred_interpreter("kill_switch_agent") == "/opt/custom/bin/python3.11"


def test_preferred_interpreter_pypy_agents_are_unaffected(monkeypatch) -> None:
    # Regression pin: this task's scope is the bare "python3" default,
    # never the deliberately-different pypy3 branch for PYPY_AGENTS.
    monkeypatch.delenv("PYPY_BIN", raising=False)
    assert ProcessOptimizer.preferred_interpreter("signal_generation_agent") == "pypy3"


def test_cython_build_command_uses_sys_executable() -> None:
    cmd = ProcessOptimizer.cython_build_command()
    assert cmd[0] == sys.executable
    assert cmd[1:3] == ["-m", "cythonize"]


def test_launch_agent_script_passes_the_resolved_interpreter_to_popen(monkeypatch) -> None:
    monkeypatch.delenv("PYTHON_BIN", raising=False)
    monkeypatch.setattr(subprocess, "Popen", _RecordingPopen)
    proc = ProcessOptimizer.launch_agent_script("some_agent", "void-systems/intelligence/agents/some_agent.py")
    assert proc.argv[0] == sys.executable
    assert proc.argv[1:] == ["void-systems/intelligence/agents/some_agent.py", "--mode", "paper"]


def test_no_bare_python3_string_constant_appears_anywhere_in_the_module() -> None:
    """AST-based (walks ast.Constant nodes), not a text search, matching
    the technique MFT-107/111/115 established -- so this fix's own
    explanatory comments, which name the replaced default by description,
    cannot trip a false positive either way."""
    source = Path("void-systems/intelligence/agents/shared/process_optimizer.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    string_constants = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "python3" not in string_constants
