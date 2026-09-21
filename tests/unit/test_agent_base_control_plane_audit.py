"""MFT-104: an independent, AST-derived cross-check of every agent's
TOUCHES_CONTROL_PLANE declaration.

This is the "dedicated test" agent_base.py's own class-attribute comment
promises exists -- the mechanism that keeps the flag from silently drifting
out of date the way a hardcoded list elsewhere in this repo once did (see
void-systems/intelligence/agents/shared/strategy_capability.py's history). It does not trust the
per-agent audit that produced the flags in the first place; it re-derives
the answer from each file's own source and fails if the two disagree, in
either direction:

- declared True but the source reaches no control-plane call -- an
  over-broad flag that would refuse --force-real-run for no reason.
- declared False but the source DOES reach one -- the dangerous direction,
  and the exact miss this test caught twice while it was being written
  (capital_allocation_agent.py, drawdown_control_agent.py -- both had a
  real, unconditional self.config.write_strategy_params()/write_param()
  call reachable from run_once() with no TOUCHES_CONTROL_PLANE=True set).

Scope, matching the class-attribute comment and verified against the real
method inventories of both classes (not just the comment's own list --
ConfigManager has a third write method, write_risk_limits, that the
original comment did not name; no agent currently calls it, confirmed
below, but the audit checks for it anyway so a future caller cannot slip
through unflagged): InternalAPIClient.trigger_killswitch/pause_trading/
resume_trading/reload_config/cancel_order, and ConfigManager.write_param/
write_strategy_params/write_risk_limits.

The AST walk matches on attribute NAME only (any `<anything>.<name>(...)`
call), not on the receiver being literally self.api/self.config -- the
same scope this test's own audit used by hand, and deliberately broader
than "self.api.X()" so a differently-named client variable cannot escape
detection.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

CONTROL_PLANE_METHOD_NAMES = {
    "trigger_killswitch",
    "pause_trading",
    "resume_trading",
    "reload_config",
    "cancel_order",
    "write_param",
    "write_strategy_params",
    "write_risk_limits",
}


def _agents_importing_run_agent_cli() -> list[Path]:
    """Every .py file under void-systems/intelligence/agents/ or void-systems/infrastructure/ops/ that actually CALLS
    run_agent_cli(<something>) -- not merely mentions the name in a
    comment, which is exactly the false positive a plain grep -l would
    include (void-systems/intelligence/agents/layer3_data/reference_data_agent.py: MFT-005 gave it
    its own bespoke CLI and its only remaining mentions of the name are
    explanatory prose)."""
    grep = subprocess.run(
        ["grep", "-rl", "run_agent_cli", "void-systems/intelligence/agents/", "void-systems/infrastructure/ops/", "--include=*.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    candidates = [REPO_ROOT / line for line in grep.stdout.split()]
    real: list[Path] = []
    call_pattern = re.compile(r"run_agent_cli\(\s*[A-Za-z_]")
    for path in candidates:
        if path.name == "agent_base.py":
            continue
        if call_pattern.search(path.read_text(encoding="utf-8")):
            real.append(path)
    return sorted(real)


def _declared_touches_control_plane(tree: ast.Module) -> bool | None:
    """Returns the literal value of TOUCHES_CONTROL_PLANE assigned inside
    the module's AgentBase subclass, or None if the file never declares it
    (in which case AgentBase's own default, False, applies)."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for stmt in node.body:
            targets: list[ast.expr] = []
            if isinstance(stmt, ast.Assign):
                targets = stmt.targets
                value = stmt.value
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                targets = [stmt.target]
                value = stmt.value
            else:
                continue
            for target in targets:
                if isinstance(target, ast.Name) and target.id == "TOUCHES_CONTROL_PLANE":
                    if isinstance(value, ast.Constant) and isinstance(value.value, bool):
                        return value.value
    return None


def _reaches_control_plane_call(tree: ast.Module) -> str | None:
    """Returns the first control-plane method name found anywhere in the
    module as a real Call node's attribute (comments are not AST nodes,
    so a file whose only mention is explanatory prose -- e.g.
    regime_detection_agent.py's comment citing reload_config() by name to
    say it was REMOVED -- correctly reports None here), or None if none
    is reachable anywhere in the file."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in CONTROL_PLANE_METHOD_NAMES
        ):
            return node.func.attr
    return None


def test_every_run_agent_cli_user_has_a_correct_touches_control_plane_flag() -> None:
    agent_files = _agents_importing_run_agent_cli()
    assert len(agent_files) >= 40, (
        f"expected roughly 45 agents to import run_agent_cli for real, found {len(agent_files)} -- "
        "the discovery command itself may have changed shape; re-check before trusting this test's silence"
    )

    mismatches: list[str] = []
    for path in agent_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        declared = _declared_touches_control_plane(tree)
        declared_or_default = bool(declared)  # AgentBase's own default is False
        reaches = _reaches_control_plane_call(tree)
        reaches_bool = reaches is not None

        if declared_or_default != reaches_bool:
            rel = path.relative_to(REPO_ROOT)
            if reaches_bool:
                mismatches.append(
                    f"{rel}: TOUCHES_CONTROL_PLANE is not set to True, but the source calls "
                    f".{reaches}() -- add TOUCHES_CONTROL_PLANE = True with a comment naming the call site"
                )
            else:
                mismatches.append(
                    f"{rel}: TOUCHES_CONTROL_PLANE = True is declared, but no control-plane "
                    f"call ({sorted(CONTROL_PLANE_METHOD_NAMES)}) is reachable anywhere in the "
                    "module -- the flag is stale and should be removed or the call it once guarded "
                    "found and re-added"
                )

    assert not mismatches, "TOUCHES_CONTROL_PLANE audit mismatches:\n" + "\n".join(mismatches)


def test_no_agent_file_declares_touches_control_plane_as_a_non_bool_or_dynamic_value() -> None:
    """A guard against a future edit turning this into
    `TOUCHES_CONTROL_PLANE = some_function()` or similar -- the audit
    above can only see a literal True/False; anything else must fail
    loudly rather than be silently read as the AgentBase default."""
    agent_files = _agents_importing_run_agent_cli()
    bad: list[str] = []
    for path in agent_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for stmt in node.body:
                targets: list[ast.expr] = []
                if isinstance(stmt, ast.Assign):
                    targets, value = stmt.targets, stmt.value
                elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                    targets, value = [stmt.target], stmt.value
                else:
                    continue
                for target in targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id == "TOUCHES_CONTROL_PLANE"
                        and not (isinstance(value, ast.Constant) and isinstance(value.value, bool))
                    ):
                        bad.append(str(path.relative_to(REPO_ROOT)))
    assert not bad, f"TOUCHES_CONTROL_PLANE must be a literal True/False, found a non-literal in: {bad}"


def test_the_write_risk_limits_scope_addition_is_not_currently_load_bearing() -> None:
    """Documents why write_risk_limits is in CONTROL_PLANE_METHOD_NAMES
    above even though it was not in agent_base.py's own original comment:
    no agent currently calls it, so this audit adding it did not itself
    change any file's expected flag -- but it closes the gap for whichever
    agent calls it first."""
    agent_files = _agents_importing_run_agent_cli()
    callers = [
        str(p.relative_to(REPO_ROOT))
        for p in agent_files
        if "write_risk_limits" in p.read_text(encoding="utf-8")
    ]
    assert callers == []
