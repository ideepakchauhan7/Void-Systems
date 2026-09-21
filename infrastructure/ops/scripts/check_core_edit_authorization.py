#!/usr/bin/env python3
"""MFT-092: enforce that a diff touching apps/trading-core/ or markets/connectivity/ also adds or
updates a core-edit authorization record in the same diff.

This is the CI half of the policy `CLAUDE.md`'s Working Rules and
`docs/mft_readiness/core_edit_authorizations/README.md` describe: no PR may
land a change under `apps/trading-core/` or `markets/connectivity/` without a named, dated
authorization record under `docs/mft_readiness/core_edit_authorizations/`
present in that same PR. The record's *content* (does it genuinely state
what/why/who approved/when, and is the approver a real named person rather
than this session itself) is a human review question this script cannot and
does not attempt to answer -- it only checks that a record file was added or
touched alongside the protected-path change, which is the part a machine can
verify reliably.

Three defects were fixed on 2026-09-21 (each rehearsed against real git first):

  1. LAYOUT. The protected prefixes were hardcoded with a leading `void-systems/`,
     the layout when the repository root was the parent directory. In the current
     flat layout `git diff --name-only` emits `apps/trading-core/...`, which matched
     nothing, so the control passed every core edit. Paths are now canonicalised by
     stripping any leading `void-systems/`, so BOTH layouts are protected.
  2. RENAMES. `--name-only` lists only the destination of a rename, so moving a
     file OUT of a protected directory showed nothing touched. Rename detection is
     now off (`--no-renames`): a rename is a deletion plus an addition, and the
     deletion is under the protected prefix.
  3. DELETED RECORDS. A deleted authorization record appears in the name list, so
     editing core while deleting an old record counted as "a record is present".
     A record now has to be added or modified, never deleted.

All three only make the control stricter. The protected set itself is unchanged.

Usage: check_core_edit_authorization.py <base-ref> <head-ref>
Exits 0 (silently informative) when no protected path is touched, or when a
record accompanies the change. Exits 1 with a message naming the touched
paths and what is missing otherwise.
"""

from __future__ import annotations

import subprocess
import sys

# Canonical (flat-layout) forms. Every incoming path is passed through _canonical()
# first, so the legacy `void-systems/`-prefixed form is protected identically.
LEGACY_PREFIX = "void-systems/"
PROTECTED_PREFIXES = ("apps/trading-core/", "markets/connectivity/")
AUTHORIZATION_DIR = "docs/mft_readiness/core_edit_authorizations/"
# These two live in the authorization directory but are not themselves a
# record of anything -- editing only the template or the process doc must
# not be mistaken for authorizing a trading-core/connectivity change.
NON_RECORD_FILES = {AUTHORIZATION_DIR + "TEMPLATE.md", AUTHORIZATION_DIR + "README.md"}


def _canonical(path: str) -> str:
    """Strip every leading `void-systems/` so both repository layouts map onto the
    same protected paths. Stripping ALL of them, not one, is what makes this fail
    closed: this repository already contains a tracked duplicate `void-systems/`
    directory from tooling that wrote to the prefixed path, so a doubled prefix is
    not hypothetical. Stripping only once would leave `void-systems/apps/...`
    unrecognised and let it escape the control."""
    while path.startswith(LEGACY_PREFIX):
        path = path[len(LEGACY_PREFIX):]
    return path


def changed_files(base: str, head: str) -> tuple[list[str], set[str]]:
    """Return (all changed paths, the subset that were DELETED).

    `--no-renames` makes a rename appear as a deletion of the old path plus an
    addition of the new one, so a file moved out of a protected directory is still
    seen. `--name-status` is what lets a deleted authorization record be told
    apart from an added or modified one."""
    result = subprocess.run(
        ["git", "diff", "--name-status", "--no-renames", f"{base}...{head}"],
        capture_output=True,
        text=True,
        check=True,
    )
    paths: list[str] = []
    deleted: set[str] = set()
    for line in result.stdout.splitlines():
        if not line:
            continue
        status, _, path = line.partition("\t")
        paths.append(path)
        if status.startswith("D"):
            deleted.add(path)
    return paths, deleted


def evaluate(paths: list[str], deleted: set[str] | frozenset[str] = frozenset()) -> tuple[bool, str]:
    """Pure decision function, kept separate from git plumbing so it can be
    unit-tested directly against a fabricated file list.

    `deleted` names the paths in `paths` that were removed. A deleted path under a
    protected prefix still counts as a touch (deleting core code is an edit), but
    a deleted authorization record does NOT count as a record."""
    # Report touched paths exactly as given, canonicalise only for matching.
    touched = sorted(p for p in paths if _canonical(p).startswith(PROTECTED_PREFIXES))
    if not touched:
        return True, "No apps/trading-core/ or markets/connectivity/ paths touched in this diff -- nothing to authorize."

    has_record = any(
        _canonical(p).startswith(AUTHORIZATION_DIR)
        and _canonical(p) not in NON_RECORD_FILES
        and p not in deleted
        for p in paths
    )
    if has_record:
        return (
            True,
            "trading-core/connectivity paths touched (" + ", ".join(touched) + ") "
            "and an authorization record is present in this diff.",
        )

    return (
        False,
        "This diff touches a protected directory (apps/trading-core/ or markets/connectivity/) "
        "without adding or updating a core-edit authorization record in the "
        f"same diff (a deleted record does not count).\nTouched protected paths: {', '.join(touched)}\n"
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
    paths, deleted = changed_files(base, head)
    ok, message = evaluate(paths, deleted)
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
