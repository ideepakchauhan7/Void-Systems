"""MFT-105: void-systems/infrastructure/ops/broker/upstox_health.py's own token-file reader
(_token_from_file) needed updating once void-systems/intelligence/agents/layer2_connectivity/
auth_token_agent.py started writing the file encrypted -- otherwise this
health check would silently stop preferring the file's freshness over the
UPSTOX_ACCESS_TOKEN env var (a real behavior regression, not a crash,
which is exactly the kind of thing that goes unnoticed without a test)."""

from __future__ import annotations

import json
from pathlib import Path

from agents.shared.upstox_token_vault import encrypt_token_envelope
from ops.broker.upstox_health import _access_token_from_doc, _token_from_file

SECRET = "test-health-secret"


def test_reads_a_real_encrypted_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UPSTOX_SECRET_KEY", SECRET)
    path = tmp_path / "upstox_token.json"
    path.write_text(encrypt_token_envelope(json.dumps({"access_token": "enc-value"}), SECRET))
    assert _token_from_file(path) == "enc-value"


def test_returns_none_without_a_secret_for_an_encrypted_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("UPSTOX_SECRET_KEY", raising=False)
    monkeypatch.delenv("UPSTOX_API_SECRET", raising=False)
    path = tmp_path / "upstox_token.json"
    path.write_text(encrypt_token_envelope(json.dumps({"access_token": "enc-value"}), SECRET))
    assert _token_from_file(path) is None


def test_returns_none_for_the_wrong_secret(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UPSTOX_SECRET_KEY", "not-the-real-secret")
    path = tmp_path / "upstox_token.json"
    path.write_text(encrypt_token_envelope(json.dumps({"access_token": "enc-value"}), SECRET))
    assert _token_from_file(path) is None


def test_still_reads_a_legacy_plaintext_file_during_migration(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "upstox_token.json"
    path.write_text(json.dumps({"access_token": "legacy-value"}))
    assert _token_from_file(path) == "legacy-value"


def test_returns_none_for_a_missing_file() -> None:
    assert _token_from_file(Path("/nonexistent/path/definitely-not-here.json")) is None


def test_returns_none_for_malformed_content(tmp_path: Path) -> None:
    path = tmp_path / "upstox_token.json"
    path.write_text("not json")
    assert _token_from_file(path) is None


def test_reads_the_file_as_utf8_explicitly(tmp_path: Path) -> None:
    """Copilot review, PR #3: an explicit encoding rather than the
    platform default, since this file may be read on a host whose default
    text encoding is not UTF-8."""
    path = tmp_path / "upstox_token.json"
    path.write_bytes(json.dumps({"access_token": "café-token-☃"}).encode("utf-8"))
    assert _token_from_file(path) == "café-token-☃"


# ---------------------------------------------------------------------------
# _access_token_from_doc(): Copilot review, PR #3 -- validate the extracted
# value is a real, non-empty string rather than returning whatever type the
# document happens to carry under "access_token".
# ---------------------------------------------------------------------------


def test_access_token_from_doc_accepts_a_real_string() -> None:
    assert _access_token_from_doc({"access_token": "abc"}) == "abc"


def test_access_token_from_doc_rejects_a_non_string_value() -> None:
    assert _access_token_from_doc({"access_token": 12345}) is None
    assert _access_token_from_doc({"access_token": None}) is None
    assert _access_token_from_doc({"access_token": ["a", "list"]}) is None
    assert _access_token_from_doc({"access_token": {"nested": "dict"}}) is None


def test_access_token_from_doc_rejects_an_empty_string() -> None:
    assert _access_token_from_doc({"access_token": ""}) is None


def test_access_token_from_doc_rejects_a_missing_key() -> None:
    assert _access_token_from_doc({"refresh_token": "rt"}) is None
    assert _access_token_from_doc({}) is None


def test_access_token_from_doc_rejects_a_non_dict_document() -> None:
    assert _access_token_from_doc(["not", "a", "dict"]) is None
    assert _access_token_from_doc("just a string") is None
    assert _access_token_from_doc(None) is None


def test_token_from_file_returns_none_for_a_non_string_access_token_legacy(tmp_path: Path) -> None:
    path = tmp_path / "upstox_token.json"
    path.write_text(json.dumps({"access_token": 12345}))
    assert _token_from_file(path) is None


def test_token_from_file_returns_none_for_an_empty_access_token_legacy(tmp_path: Path) -> None:
    path = tmp_path / "upstox_token.json"
    path.write_text(json.dumps({"access_token": ""}))
    assert _token_from_file(path) is None


def test_token_from_file_returns_none_for_a_non_string_access_token_encrypted(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UPSTOX_SECRET_KEY", SECRET)
    path = tmp_path / "upstox_token.json"
    path.write_text(encrypt_token_envelope(json.dumps({"access_token": 12345}), SECRET))
    assert _token_from_file(path) is None
