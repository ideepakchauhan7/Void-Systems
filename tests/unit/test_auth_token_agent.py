from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from unittest.mock import patch

import pytest

from agents.layer2_connectivity.auth_token_agent import AuthTokenAgent
from agents.shared.upstox_token_vault import TokenVaultError, decrypt_token_envelope

SECRET = "test-upstox-api-secret"


def _agent_with_token_path(tmp_path: Path, monkeypatch) -> AuthTokenAgent:
    os.environ["AGENT_TEST_MODE"] = "true"
    monkeypatch.setenv("UPSTOX_SECRET_KEY", SECRET)
    agent = AuthTokenAgent()
    agent.token_path = tmp_path / "upstox_token.json"
    return agent


# MFT-088 secret-handling review: this file used to persist the OAuth token
# bundle in plaintext with default file permissions, unlike the C++ engine's
# own AES-256-GCM-encrypted, 0600-restricted vault
# (void-systems/markets/connectivity/upstox/UpstoxAuth.cpp). These tests pin the mitigation added
# by that review (file permissions).
#
# MFT-105: closed the actual plaintext gap MFT-088 tracked separately --
# _persist_token_response() now encrypts using the exact same scheme as the
# C++ vault (void-systems/intelligence/agents/shared/upstox_token_vault.py). These tests were updated
# to decrypt before asserting on the token content, and new tests below pin
# the encryption-specific behavior: refusal without a secret, the legacy-
# plaintext migration path, and decrypt-failure handling.


def test_persist_token_response_writes_an_encrypted_envelope_not_plaintext(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent._persist_token_response({"access_token": "sample", "refresh_token": "sample2"})
    on_disk = agent.token_path.read_text(encoding="utf-8")
    # The whole point of MFT-105: the plaintext token values must not
    # appear anywhere in the file.
    assert "sample" not in on_disk
    envelope = json.loads(on_disk)
    assert envelope["cipher"] == "AES-256-GCM"
    assert "ciphertext" in envelope
    decrypted = json.loads(decrypt_token_envelope(on_disk, SECRET))
    assert decrypted["access_token"] == "sample"
    assert decrypted["refresh_token"] == "sample2"


def test_persist_token_response_restricts_file_permissions_to_owner_only(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent._persist_token_response({"access_token": "sample"})
    mode = stat.S_IMODE(agent.token_path.stat().st_mode)
    assert mode == 0o600


def test_persist_token_response_creates_parent_directory(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent.token_path = tmp_path / "nested" / "dir" / "upstox_token.json"
    agent._persist_token_response({"access_token": "sample"})
    assert agent.token_path.exists()
    assert stat.S_IMODE(agent.token_path.stat().st_mode) == 0o600


# Copilot review on PR #2: the previous implementation wrote the token
# bundle via the shared write_json() helper (default, umask-only file
# permissions) and only chmod'd it to 0600 afterward -- a real window,
# under a permissive umask, where the file existed world/group-readable
# between the atomic rename and the chmod call. This test pins the actual
# mechanism of the fix (the restrictive mode is requested AT creation, via
# os.open's own mode argument, not applied after the fact), not just the
# end state the three tests above already covered -- an implementation
# that recreated the old write-then-chmod race would still pass those.
def test_persist_token_response_requests_the_restrictive_mode_at_creation_time(
    tmp_path: Path, monkeypatch
) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    real_open = os.open
    seen_calls: list[tuple[int, int]] = []

    def spying_open(path: str, flags: int, mode: int = 0o777) -> int:
        seen_calls.append((flags, mode))
        return real_open(path, flags, mode)

    with patch("os.open", side_effect=spying_open):
        agent._persist_token_response({"access_token": "sample"})

    assert len(seen_calls) == 1, "expected exactly one os.open call for the token file"
    flags, mode = seen_calls[0]
    assert mode == 0o600
    assert flags & os.O_CREAT
    # No separate os.chmod call needed (or present) once the mode is
    # requested at creation -- the file is correctly permissioned by the
    # time os.open returns.
    assert stat.S_IMODE(agent.token_path.stat().st_mode) == 0o600


def test_persist_token_response_leaves_no_tmp_file_behind_on_success(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent._persist_token_response({"access_token": "sample"})
    leftovers = list(tmp_path.glob("*.tmp"))
    assert leftovers == []


def test_persist_token_response_refuses_to_write_without_a_secret(tmp_path: Path, monkeypatch) -> None:
    os.environ["AGENT_TEST_MODE"] = "true"
    agent = AuthTokenAgent()
    monkeypatch.delenv("UPSTOX_SECRET_KEY", raising=False)
    monkeypatch.delenv("UPSTOX_API_SECRET", raising=False)
    agent.token_path = tmp_path / "upstox_token.json"
    with pytest.raises(TokenVaultError):
        agent._persist_token_response({"access_token": "sample"})
    assert not agent.token_path.exists()


# ---------------------------------------------------------------------------
# _load_token_doc(): decrypt, migration, and failure handling
# ---------------------------------------------------------------------------


def test_load_token_doc_decrypts_a_real_encrypted_file(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent._persist_token_response({"access_token": "round-trip-value", "refresh_token": "rt-value"})
    doc = agent._load_token_doc()
    assert doc["access_token"] == "round-trip-value"
    assert doc["refresh_token"] == "rt-value"


def test_load_token_doc_returns_empty_for_a_missing_file(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    assert agent._load_token_doc() == {}


def test_load_token_doc_migrates_a_legacy_plaintext_file_without_discarding_it(tmp_path: Path, monkeypatch) -> None:
    """MFT-105 migration: a file written before this fix is still plain
    JSON. It must be usable for this cycle (a real refresh_token inside it
    must not be thrown away), not discarded just because it predates the
    encryption fix."""
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent.token_path.write_text(json.dumps({"access_token": "legacy-value", "refresh_token": "legacy-rt"}))
    doc = agent._load_token_doc()
    assert doc["access_token"] == "legacy-value"
    assert doc["refresh_token"] == "legacy-rt"


def test_load_token_doc_returns_empty_when_the_secret_is_missing(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent._persist_token_response({"access_token": "sample"})
    monkeypatch.delenv("UPSTOX_SECRET_KEY", raising=False)
    monkeypatch.delenv("UPSTOX_API_SECRET", raising=False)
    assert agent._load_token_doc() == {}


def test_load_token_doc_returns_empty_for_a_wrong_secret_rather_than_raising(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent._persist_token_response({"access_token": "sample"})
    monkeypatch.setenv("UPSTOX_SECRET_KEY", "a-different-secret-entirely")
    # A read failure must degrade to "no usable token" (forcing a fresh
    # refresh), never raise out of run_once()'s normal path.
    assert agent._load_token_doc() == {}


def test_load_token_doc_returns_empty_for_a_tampered_envelope(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent._persist_token_response({"access_token": "sample"})
    envelope = json.loads(agent.token_path.read_text())
    envelope["ciphertext"] = envelope["ciphertext"][:-4] + ("AAAA" if envelope["ciphertext"][-4:] != "AAAA" else "BBBB")
    agent.token_path.write_text(json.dumps(envelope))
    assert agent._load_token_doc() == {}


def test_load_token_doc_returns_empty_for_malformed_json(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_with_token_path(tmp_path, monkeypatch)
    agent.token_path.write_text("not json at all")
    assert agent._load_token_doc() == {}


def test_api_secret_prefers_upstox_secret_key_over_upstox_api_secret(monkeypatch) -> None:
    monkeypatch.setenv("UPSTOX_SECRET_KEY", "primary")
    monkeypatch.setenv("UPSTOX_API_SECRET", "fallback")
    assert AuthTokenAgent._api_secret() == "primary"


def test_api_secret_falls_back_to_upstox_api_secret(monkeypatch) -> None:
    monkeypatch.delenv("UPSTOX_SECRET_KEY", raising=False)
    monkeypatch.setenv("UPSTOX_API_SECRET", "fallback")
    assert AuthTokenAgent._api_secret() == "fallback"
