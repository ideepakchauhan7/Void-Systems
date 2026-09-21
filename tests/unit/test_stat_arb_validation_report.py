from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import agents.research.stat_arb_validation_report as svr
from agents.research.stat_arb_validation_report import PYTHON_AGENT_TESTS, REPO_ROOT, VENV_PYTHON


def test_venv_python_resolves_to_the_venv_under_repo_root() -> None:
    # MFT-116: this script is operator-launched directly from a shell, so
    # (unlike orchestrator.py/session_manager.py, which only ever run
    # already under .venv/bin/python via the orchestrator daemon)
    # sys.executable is not a safe substitute here -- the launching
    # interpreter could itself be the bare system one. VENV_PYTHON is
    # resolved absolute against REPO_ROOT, matching MFT-111's identical
    # fix to pre_market_readiness.py.
    assert VENV_PYTHON == str(REPO_ROOT / ".venv" / "bin" / "python")
    assert Path(VENV_PYTHON).is_absolute()


def test_repo_root_resolves_to_the_actual_repository_root() -> None:
    assert (REPO_ROOT / "CMakeLists.txt").exists()
    assert (REPO_ROOT / "void-systems" / "intelligence" / "agents" / "research" / "stat_arb_validation_report.py").exists()


def test_build_report_uses_venv_python_for_every_python_subprocess(monkeypatch) -> None:
    """Replaces run_cmd() itself with a recording stand-in so build_report()
    can run end to end -- exercising the real py_compile and per-agent
    --test argv construction -- without actually invoking any C++ test
    binary (several named in UNIT_TESTS do not exist as real build
    targets, per CLAUDE.md) or any real agent subprocess."""
    recorded_cmds: list[list[str]] = []

    def fake_run_cmd(cmd: list[str], timeout: int = 60) -> dict[str, Any]:
        recorded_cmds.append(cmd)
        return {"command": cmd, "returncode": 0, "stdout": "", "stderr": "", "status": "PASS"}

    monkeypatch.setattr(svr, "run_cmd", fake_run_cmd)

    svr.build_report(dates=[], skip_tests=False)

    py_compile_cmd = next(cmd for cmd in recorded_cmds if "py_compile" in cmd)
    assert py_compile_cmd[0] == VENV_PYTHON
    assert py_compile_cmd[1:3] == ["-m", "py_compile"]

    agent_test_cmds = [cmd for cmd in recorded_cmds if len(cmd) > 1 and cmd[1] in PYTHON_AGENT_TESTS]
    assert len(agent_test_cmds) == len(PYTHON_AGENT_TESTS)
    for cmd in agent_test_cmds:
        assert cmd[-1] == "--test"
    for cmd in agent_test_cmds:
        assert cmd[0] == VENV_PYTHON

    for cmd in recorded_cmds:
        if len(cmd) > 0 and Path(cmd[0]).name.startswith("python"):
            assert cmd[0] == VENV_PYTHON


def test_no_bare_python3_string_constant_appears_anywhere_in_the_module() -> None:
    """AST-based (walks ast.Constant nodes), not a text search, matching
    the technique MFT-107/111/115 established -- so this fix's own
    explanatory comment, which names the replaced literal by description,
    cannot trip a false positive either way."""
    source = Path("void-systems/intelligence/agents/research/stat_arb_validation_report.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    string_constants = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "python3" not in string_constants
