"""MFT-105: void-systems/intelligence/agents/shared/upstox_token_vault.py, the byte-compatible
Python implementation of void-systems/markets/connectivity/upstox/UpstoxAuth.cpp's own
AES-256-GCM/PBKDF2-HMAC-SHA256 token-vault scheme.

The cross-language interop test below decrypts a REAL envelope produced by
the real C++ UpstoxAuth (captured once via a permanent C++ test,
void-systems/tests/unit/prod_core_tests.cpp::test_upstox_auth_encrypted_token_vault,
using the same secret and known token fields) -- not a hand-constructed
fixture, so this would fail if either side's PBKDF2/AES-GCM parameters,
field names, or salt/iv/tag layout ever drifted from the other's. The C++
test carries the mirror direction (decrypting a real Python-produced
envelope), so both directions are proven, each from the language whose
implementation is actually being exercised.
"""

from __future__ import annotations

import json

import pytest

from agents.shared.upstox_token_vault import (
    TokenVaultError,
    decrypt_token_envelope,
    encrypt_token_envelope,
    is_encrypted_envelope,
)

SECRET = "mft-105-interop-secret"


# ---------------------------------------------------------------------------
# Self-consistency: round trip, tamper detection, wrong-key rejection
# ---------------------------------------------------------------------------


def test_round_trip_recovers_the_exact_plaintext() -> None:
    plaintext = json.dumps({"access_token": "tok-abc", "refresh_token": "ref-xyz"})
    envelope = encrypt_token_envelope(plaintext, SECRET)
    assert decrypt_token_envelope(envelope, SECRET) == plaintext


def test_envelope_never_contains_the_plaintext_token_value() -> None:
    plaintext = json.dumps({"access_token": "a-very-distinctive-marker-token"})
    envelope = encrypt_token_envelope(plaintext, SECRET)
    assert "a-very-distinctive-marker-token" not in envelope


def test_envelope_carries_the_fields_the_cpp_vault_expects() -> None:
    envelope = json.loads(encrypt_token_envelope(json.dumps({"access_token": "t"}), SECRET))
    assert envelope["version"] == 1
    assert envelope["cipher"] == "AES-256-GCM"
    assert envelope["kdf"] == "PBKDF2-HMAC-SHA256"
    assert envelope["iterations"] == 200_000
    for field in ("salt", "iv", "tag", "ciphertext"):
        assert isinstance(envelope[field], str) and envelope[field]


def test_two_encryptions_of_the_same_plaintext_use_different_salt_and_iv() -> None:
    # Each call draws a fresh random salt/iv -- a repeated salt+iv pair
    # with the same key would break GCM's security guarantee entirely.
    plaintext = json.dumps({"access_token": "same-value-both-times"})
    env_a = json.loads(encrypt_token_envelope(plaintext, SECRET))
    env_b = json.loads(encrypt_token_envelope(plaintext, SECRET))
    assert env_a["salt"] != env_b["salt"]
    assert env_a["iv"] != env_b["iv"]
    assert env_a["ciphertext"] != env_b["ciphertext"]


def test_decrypting_with_the_wrong_secret_raises_rather_than_returning_garbage() -> None:
    envelope = encrypt_token_envelope(json.dumps({"access_token": "t"}), SECRET)
    with pytest.raises(TokenVaultError):
        decrypt_token_envelope(envelope, "wrong-secret")


def test_a_tampered_ciphertext_is_detected_not_silently_decrypted() -> None:
    envelope = json.loads(encrypt_token_envelope(json.dumps({"access_token": "t"}), SECRET))
    tampered = dict(envelope)
    # Flip the last few base64 characters -- GCM's tag must reject this.
    tampered["ciphertext"] = tampered["ciphertext"][:-4] + ("AAAA" if tampered["ciphertext"][-4:] != "AAAA" else "BBBB")
    with pytest.raises(TokenVaultError):
        decrypt_token_envelope(json.dumps(tampered), SECRET)


def test_a_malformed_envelope_raises_the_dedicated_error_type() -> None:
    with pytest.raises(TokenVaultError):
        decrypt_token_envelope("not even json", SECRET)
    with pytest.raises(TokenVaultError):
        decrypt_token_envelope(json.dumps({"missing": "every expected field"}), SECRET)


def test_encrypting_with_no_secret_raises_rather_than_deriving_a_null_key() -> None:
    with pytest.raises(TokenVaultError):
        encrypt_token_envelope(json.dumps({"access_token": "t"}), "")


# ---------------------------------------------------------------------------
# is_encrypted_envelope() -- the migration-detection helper
# ---------------------------------------------------------------------------


def test_is_encrypted_envelope_recognizes_a_real_envelope() -> None:
    envelope = encrypt_token_envelope(json.dumps({"access_token": "t"}), SECRET)
    assert is_encrypted_envelope(envelope) is True


def test_is_encrypted_envelope_rejects_a_legacy_plaintext_document() -> None:
    legacy = json.dumps({"access_token": "plaintext-token", "refresh_token": "plaintext-refresh"})
    assert is_encrypted_envelope(legacy) is False


def test_is_encrypted_envelope_rejects_non_json_and_non_dict_input() -> None:
    assert is_encrypted_envelope("not json at all") is False
    assert is_encrypted_envelope(json.dumps(["a", "list", "not", "a", "dict"])) is False


# ---------------------------------------------------------------------------
# Cross-language interop: a REAL envelope from the REAL C++ UpstoxAuth
# ---------------------------------------------------------------------------

# Captured once via void-systems/tests/unit/prod_core_tests.cpp's own
# test_upstox_auth_encrypted_token_vault(): UpstoxAuth::store_token() with
# UpstoxCredentials.api_secret = "mft-105-interop-secret" and a UpstoxToken
# of {access_token: "golden-access-token-value", refresh_token:
# "golden-refresh-token-value", issued_at_ms: 1700000000000, expires_at_ms:
# 1700086400000}, then the raw bytes UpstoxAuth actually wrote to disk.
CPP_GOLDEN_ENVELOPE = """{
  "cipher": "AES-256-GCM",
  "ciphertext": "4+H9KMhxtvU/YcmItP/hJCx2rsIKX2tec3gNRu9J72hBFoBYZNIhyuZptf9fbjoWo07whAjKsMh17kdvLCApCW4TNrI4pt0e9J1c9pGhpemdDZO9BAwNH7cg1nQygY20k7rnaw01CKMfEtv32eG4asKUtXqRX6OiL6+NHllBtjDHxbfhdzUSMur8AvW7llkly8XvMvXZnRXcCAHqm0o92zHJpNRk/TRr",
  "iterations": 200000,
  "iv": "TBEBN2bNsy+GfrEr",
  "kdf": "PBKDF2-HMAC-SHA256",
  "salt": "gnN1NlAH3UjSt0bdUTsPTQ==",
  "tag": "8ybWbVSfoq55Y+oBe82TSQ==",
  "version": 1
}
"""


def test_decrypts_a_real_envelope_produced_by_the_actual_cpp_upstox_auth() -> None:
    plaintext = decrypt_token_envelope(CPP_GOLDEN_ENVELOPE, "mft-105-interop-secret")
    doc = json.loads(plaintext)
    assert doc["access_token"] == "golden-access-token-value"
    assert doc["refresh_token"] == "golden-refresh-token-value"
    assert doc["issued_at_ms"] == 1700000000000
    assert doc["expires_at_ms"] == 1700086400000


def test_the_cpp_golden_envelope_is_rejected_with_the_wrong_secret() -> None:
    # Same real C++-produced ciphertext; proves the interop test above is
    # actually checking authentication, not merely that the JSON parses.
    with pytest.raises(TokenVaultError):
        decrypt_token_envelope(CPP_GOLDEN_ENVELOPE, "not-the-real-secret")
