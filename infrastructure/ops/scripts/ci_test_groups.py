#!/usr/bin/env python3
"""Print the pytest files belonging to one CI component.

A file's component is decided by what it imports, not by a hand-kept list, so a
new test can never fall between groups: every file lands in exactly one.

    research  imports `data`   (research pipeline, incl. the C++ cost cross-check)
    agents    imports `agents` (Python control plane)
    ops       everything else  (ops scripts, monitoring, governance)

Standard library only.
"""
import re
import sys
from pathlib import Path

GROUPS = ("research", "agents", "ops")
IMPORT = re.compile(r"^\s*(?:from|import)\s+(data|agents)\b", re.MULTILINE)


def group_of(path: Path) -> str:
    found = set(IMPORT.findall(path.read_text(encoding="utf-8")))
    if "data" in found:
        return "research"
    if "agents" in found:
        return "agents"
    return "ops"


def files_in(group: str, root: Path = Path("tests/unit")) -> list[str]:
    return sorted(str(p) for p in root.glob("test_*.py") if group_of(p) == group)


def demo() -> None:
    every = sorted(str(p) for p in Path("tests/unit").glob("test_*.py"))
    split = [f for g in GROUPS for f in files_in(g)]
    assert sorted(split) == every, "a test file is in no group, or in two"
    assert "tests/unit/test_india_costs.py" in files_in("research")
    assert "tests/unit/test_cost_parity.py" in files_in("research")
    print({g: len(files_in(g)) for g in GROUPS})


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in GROUPS + ("--demo",):
        sys.exit(f"usage: {sys.argv[0]} {{{','.join(GROUPS)}}} | --demo")
    if sys.argv[1] == "--demo":
        demo()
    else:
        print(" ".join(files_in(sys.argv[1])))
