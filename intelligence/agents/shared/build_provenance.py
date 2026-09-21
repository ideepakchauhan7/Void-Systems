"""Build/release provenance for the checked-out repository (MFT-090).

This is deliberately the only place that computes "what commit, and how
clean, is this build" -- every other consumer (a CI SBOM step, the
`void-systems/infrastructure/ops/scripts/cut_release.sh` tagging script, and eventually the per-session
evidence pack MFT-083 will define and archive) is meant to call
`get_build_provenance()` rather than re-derive the same `git` plumbing.

There is nothing baked into a compiled binary. `trading_firm` is built from
source at deploy/session time in this repo's operating model, so the
commit checked out at build time already *is* the build's provenance --
reading live git state here is simpler and cannot drift from a value
embedded at an earlier compile step. See CLAUDE.md's C++ Invariants
section for why `void-systems/apps/trading-core/` itself is not touched by this task (no
`[CORE-AUTH]` marker on MFT-090, and its own `evidence_paths` names only
`.github/workflows/build-and-test.yml` and the session evidence pack).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agents.shared.utils import run_command

_REPO_ROOT = Path(__file__).resolve().parents[4]
_CMAKE_VERSION_RE = re.compile(r"project\([^)]*\bVERSION\s+([0-9]+\.[0-9]+\.[0-9]+)")


def _cmake_project_version(cmake_path: Path) -> str | None:
    try:
        text = cmake_path.read_text(encoding="utf-8")
    except OSError:
        return None
    match = _CMAKE_VERSION_RE.search(text)
    return match.group(1) if match else None


def get_build_provenance(repo_root: Path | None = None) -> dict[str, Any]:
    """Return the git/build identity of `repo_root` (default: this repo).

    Every field is `None` when it cannot be determined (no `.git`, `git`
    not on PATH, a non-repo directory) rather than raising -- a provenance
    record with a null field is still useful evidence; an exception from a
    reporting helper is not something a session script should have to
    guard against.
    """
    root = repo_root or _REPO_ROOT

    rc, sha_out, _ = run_command(["git", "-C", str(root), "rev-parse", "HEAD"], timeout=5)
    git_sha = sha_out.strip() if rc == 0 and sha_out.strip() else None

    rc, describe_out, _ = run_command(
        ["git", "-C", str(root), "describe", "--tags", "--always", "--dirty"], timeout=5
    )
    git_describe = describe_out.strip() if rc == 0 and describe_out.strip() else None

    rc, status_out, _ = run_command(["git", "-C", str(root), "status", "--porcelain"], timeout=5)
    dirty = bool(status_out.strip()) if rc == 0 else None

    rc, branch_out, _ = run_command(
        ["git", "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"], timeout=5
    )
    git_branch = branch_out.strip() if rc == 0 and branch_out.strip() else None

    return {
        "git_sha": git_sha,
        "git_sha_short": git_sha[:12] if git_sha else None,
        "git_describe": git_describe,
        "git_branch": git_branch,
        "dirty": dirty,
        "cmake_project_version": _cmake_project_version(root / "CMakeLists.txt"),
    }


if __name__ == "__main__":
    import json

    print(json.dumps(get_build_provenance(), indent=2))
