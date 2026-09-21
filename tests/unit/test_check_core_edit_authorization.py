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
