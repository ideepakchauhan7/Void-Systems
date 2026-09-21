#!/usr/bin/env python3
"""MFT-092: enforce that a diff touching void-systems/apps/trading-core/ or void-systems/markets/connectivity/ also adds or
updates a core-edit authorization record in the same diff.

This is the CI half of the policy `CLAUDE.md`'s Working Rules and
`void-systems/docs/mft_readiness/core_edit_authorizations/README.md` describe: no PR may
land a change under `void-systems/apps/trading-core/` or `void-systems/markets/connectivity/` without a named, dated
authorization record under `void-systems/docs/mft_readiness/core_edit_authorizations/`
present in that same PR. The record's *content* (does it genuinely state
what/why/who approved/when, and is the approver a real named person rather
than this session itself) is a human review question this script cannot and
does not attempt to answer -- it only checks that a record file was added or
touched alongside the protected-path change, which is the part a machine can
verify reliably.

Usage: check_core_edit_authorization.py <base-ref> <head-ref>
Exits 0 (silently informative) when no protected path is touched, or when a
record accompanies the change. Exits 1 with a message naming the touched
paths and what is missing otherwise.
"""

from __future__ import annotations

import subprocess
import sys

PROTECTED_PREFIXES = ("void-systems/apps/trading-core/", "void-systems/markets/connectivity/")
AUTHORIZATION_DIR = "void-systems/docs/mft_readiness/core_edit_authorizations/"
# These two live in the authorization directory but are not themselves a
# record of anything -- editing only the template or the process doc must
# not be mistaken for authorizing a trading-core/connectivity change.
NON_RECORD_FILES = {AUTHORIZATION_DIR + "TEMPLATE.md", AUTHORIZATION_DIR + "README.md"}


def changed_files(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def evaluate(paths: list[str]) -> tuple[bool, str]:
    """Pure decision function, kept separate from git plumbing so it can be
    unit-tested directly against a fabricated file list."""
    touched = sorted(p for p in paths if p.startswith(PROTECTED_PREFIXES))
    if not touched:
        return True, "No void-systems/apps/trading-core/ or void-systems/markets/connectivity/ paths touched in this diff -- nothing to authorize."

    has_record = any(p.startswith(AUTHORIZATION_DIR) and p not in NON_RECORD_FILES for p in paths)
    if has_record:
        return (
            True,
            "trading-core/connectivity paths touched (" + ", ".join(touched) + ") "
            "and an authorization record is present in this diff.",
        )

    return (
        False,
        "This diff touches a protected directory (void-systems/apps/trading-core/ or void-systems/markets/connectivity/) "
        "without adding or updating a core-edit authorization record in the "
        f"same diff.\nTouched protected paths: {', '.join(touched)}\n"
        f"Per CLAUDE.md's Working Rules and MFT-092, add "
        f"{AUTHORIZATION_DIR}mft-<NNN>.md (copy {AUTHORIZATION_DIR}TEMPLATE.md) "
        "naming what is being changed, why, who approved it by name, and "
        "when -- before this can merge. See "
        f"{AUTHORIZATION_DIR}README.md for the process.",
    )


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: check_core_edit_authorization.py <base-ref> <head-ref>", file=sys.stderr)
        return 2
    base, head = argv[1], argv[2]
    paths = changed_files(base, head)
    ok, message = evaluate(paths)
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
