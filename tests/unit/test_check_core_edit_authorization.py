"""MFT-092: unit tests for the pure decision function behind CI's
core-edit-authorization gate. The git-plumbing half (changed_files(), which
shells out to `git diff`) is exercised by rehearsing the script directly
against real git refs in this repo, not unit-tested here -- see
void-systems/docs/mft_readiness/evidence/mft-092-2026-09-09.md for that rehearsal."""

from __future__ import annotations

from ops.scripts.check_core_edit_authorization import (
    AUTHORIZATION_DIR,
    evaluate,
)


def test_a_diff_touching_neither_protected_directory_passes() -> None:
    ok, message = evaluate(["void-systems/intelligence/agents/layer2_connectivity/auth_token_agent.py", "void-systems/tests/unit/test_auth_token_agent.py"])
    assert ok is True
    assert "nothing to authorize" in message


def test_an_empty_diff_passes() -> None:
    ok, _ = evaluate([])
    assert ok is True


def test_touching_core_without_a_record_fails() -> None:
    ok, message = evaluate(["void-systems/apps/trading-core/engine/trading_system.h"])
    assert ok is False
    assert "void-systems/apps/trading-core/engine/trading_system.h" in message
    assert AUTHORIZATION_DIR in message


def test_touching_connectivity_without_a_record_fails() -> None:
    ok, message = evaluate(["void-systems/markets/connectivity/upstox/UpstoxAuth.cpp"])
    assert ok is False
    assert "void-systems/markets/connectivity/upstox/UpstoxAuth.cpp" in message


def test_touching_core_with_a_new_record_in_the_same_diff_passes() -> None:
    ok, message = evaluate(["void-systems/apps/trading-core/engine/trading_system.h", f"{AUTHORIZATION_DIR}mft-110.md"])
    assert ok is True
    assert "authorization record is present" in message


def test_touching_connectivity_with_an_updated_record_passes() -> None:
    # A record can already exist and be UPDATED (not just added) in the same
    # diff -- e.g. a follow-up PR against an item that already has a record.
    ok, message = evaluate(["void-systems/markets/connectivity/upstox/UpstoxAuth.cpp", f"{AUTHORIZATION_DIR}mft-117.md"])
    assert ok is True


def test_editing_only_the_template_does_not_count_as_a_record() -> None:
    """The template and README live in the authorization directory but are
    not themselves an authorization of anything -- a PR that touches void-systems/apps/trading-core/
    and edits TEMPLATE.md alone must still fail."""
    ok, message = evaluate(["void-systems/apps/trading-core/risk/risk_gate.h", f"{AUTHORIZATION_DIR}TEMPLATE.md"])
    assert ok is False
    assert "void-systems/apps/trading-core/risk/risk_gate.h" in message


def test_editing_only_the_readme_does_not_count_as_a_record() -> None:
    ok, message = evaluate(["void-systems/markets/connectivity/session/session_manager.h", f"{AUTHORIZATION_DIR}README.md"])
    assert ok is False


def test_a_path_that_merely_contains_core_as_a_substring_is_not_protected() -> None:
    """Exact top-level prefix match only -- a directory like
    `quant_components/` or a file mentioning "trading-core" in its own name
    must never trip the gate; only a real path under the protected prefixes
    should."""
    ok, message = evaluate(["void-systems/markets/strategies/quant_components/scoreboard.py", "void-systems/docs/trading-core-notes.md"])
    assert ok is True
    assert "nothing to authorize" in message


def test_multiple_touched_protected_paths_are_all_named_in_the_failure() -> None:
    ok, message = evaluate(["void-systems/apps/trading-core/risk/risk_gate.h", "void-systems/markets/connectivity/upstox/UpstoxAuth.cpp"])
    assert ok is False
    assert "void-systems/apps/trading-core/risk/risk_gate.h" in message
    assert "void-systems/markets/connectivity/upstox/UpstoxAuth.cpp" in message


# --- 2026-09-21: layout, rename and deleted-record fixes -------------------------
# Each of these was a real bypass, confirmed against git before being fixed.

import subprocess
from pathlib import Path

import pytest

from ops.scripts.check_core_edit_authorization import changed_files


def test_a_flat_layout_core_edit_without_a_record_fails() -> None:
    """THE HEADLINE DEFECT. The constants were hardcoded `void-systems/apps/...`, the
    layout when the repo root was the parent directory. In the flat layout git emits
    `apps/trading-core/...`, which matched nothing, so every core edit passed."""
    ok, message = evaluate(["apps/trading-core/engine/main.cpp"])
    assert ok is False
    assert "apps/trading-core/engine/main.cpp" in message


def test_a_flat_layout_connectivity_edit_without_a_record_fails() -> None:
    ok, _ = evaluate(["markets/connectivity/upstox/UpstoxAuth.cpp"])
    assert ok is False


def test_a_flat_layout_core_edit_with_a_flat_record_passes() -> None:
    ok, _ = evaluate(["apps/trading-core/engine/main.cpp", f"{AUTHORIZATION_DIR}mft-200.md"])
    assert ok is True


def test_the_two_layouts_are_interchangeable_within_one_diff() -> None:
    """A legacy-prefixed record must authorize a flat core edit and vice versa; the
    diff is one PR and the layout of a path must not decide the verdict."""
    assert evaluate(["apps/trading-core/x.h", f"void-systems/{AUTHORIZATION_DIR}mft-201.md"])[0] is True
    assert evaluate(["void-systems/apps/trading-core/x.h", f"{AUTHORIZATION_DIR}mft-202.md"])[0] is True


def test_a_flat_path_that_merely_contains_core_as_a_substring_is_still_not_protected() -> None:
    assert evaluate(["markets/strategies/quant_components/scoreboard.py", "docs/trading-core-notes.md"])[0] is True


def test_a_doubled_prefix_still_fails_closed() -> None:
    """Only ONE prefix is stripped. A path with the directory name doubled must be
    treated as protected rather than escaping by being unrecognisable."""
    assert evaluate(["void-systems/void-systems/apps/trading-core/x.h"])[0] is False


def test_a_deleted_authorization_record_does_not_count_as_a_record() -> None:
    """Editing core while DELETING an old record used to pass: the deleted path is
    in the name list, so the control saw 'a record is present in this diff'."""
    record = f"{AUTHORIZATION_DIR}mft-001.md"
    ok, message = evaluate(["apps/trading-core/engine/main.h", record], deleted={record})
    assert ok is False
    assert "a deleted record does not count" in message


def test_a_deleted_protected_file_still_counts_as_touching_core() -> None:
    ok, _ = evaluate(["apps/trading-core/engine/main.h"], deleted={"apps/trading-core/engine/main.h"})
    assert ok is False


def test_an_added_record_still_counts_when_another_record_is_deleted() -> None:
    added, gone = f"{AUTHORIZATION_DIR}mft-300.md", f"{AUTHORIZATION_DIR}mft-001.md"
    ok, _ = evaluate(["apps/trading-core/x.h", added, gone], deleted={gone})
    assert ok is True


# --- the git plumbing, against real git ------------------------------------------
# The docstring above says changed_files() is "rehearsed, not unit-tested". That is
# how the rename bypass survived: the pure function was fine and the plumbing fed it
# the wrong list. These run real git in a throwaway repository.

def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                        "PATH": __import__("os").environ["PATH"], "HOME": str(repo)})


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "apps/trading-core/engine").mkdir(parents=True)
    (tmp_path / AUTHORIZATION_DIR).mkdir(parents=True)
    (tmp_path / "apps/trading-core/engine/main.h").write_text("int a;\n")
    (tmp_path / AUTHORIZATION_DIR / "mft-001.md").write_text("old record\n")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_real_git_moving_a_core_file_out_of_the_protected_directory_is_caught(repo: Path) -> None:
    _git(repo, "checkout", "-qb", "b")
    _git(repo, "mv", "apps/trading-core/engine/main.h", "elsewhere.h")
    _git(repo, "commit", "-qam", "move")
    paths, deleted = changed_files("main", "b")
    assert "apps/trading-core/engine/main.h" in paths and "apps/trading-core/engine/main.h" in deleted
    assert evaluate(paths, deleted)[0] is False


def test_real_git_editing_core_while_deleting_a_record_is_caught(repo: Path) -> None:
    _git(repo, "checkout", "-qb", "b")
    _git(repo, "rm", "-q", f"{AUTHORIZATION_DIR}mft-001.md")
    (repo / "apps/trading-core/engine/main.h").write_text("int b;\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "edit + delete record")
    paths, deleted = changed_files("main", "b")
    assert f"{AUTHORIZATION_DIR}mft-001.md" in deleted
    assert evaluate(paths, deleted)[0] is False


def test_real_git_editing_core_with_a_new_record_passes(repo: Path) -> None:
    _git(repo, "checkout", "-qb", "b")
    (repo / "apps/trading-core/engine/main.h").write_text("int c;\n")
    (repo / AUTHORIZATION_DIR / "mft-400.md").write_text("new record\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "edit + new record")
    paths, deleted = changed_files("main", "b")
    assert evaluate(paths, deleted)[0] is True


def test_real_git_an_unrelated_change_passes(repo: Path) -> None:
    _git(repo, "checkout", "-qb", "b")
    (repo / "notes.txt").write_text("hi\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "unrelated")
    paths, deleted = changed_files("main", "b")
    assert evaluate(paths, deleted)[0] is True
