"""MFT-105: a byte-compatible Python implementation of the same encrypted
token-vault scheme void-systems/markets/connectivity/upstox/UpstoxAuth.cpp already uses for its
own token store (runtime/upstox_token.enc) -- AES-256-GCM with a
PBKDF2-HMAC-SHA256 (200,000-iteration) key derived from the Upstox API
secret. Built so void-systems/intelligence/agents/layer2_connectivity/auth_token_agent.py's own
token file stops being plaintext, matching the C++ vault's scheme exactly
(same envelope shape, same algorithm, same parameters) rather than
inventing a second, divergent one -- operator-approved addition of the
`cryptography` dependency this needs (Python's stdlib has PBKDF2 but no
AEAD cipher).

Envelope shape, identical to UpstoxAuth.cpp::encrypt_token_json()'s output:

    {
        "version": 1,
        "cipher": "AES-256-GCM",
        "kdf": "PBKDF2-HMAC-SHA256",
        "iterations": 200000,
        "salt": "<base64>",
        "iv": "<base64>",
        "tag": "<base64>",
        "ciphertext": "<base64>"
    }

`tag` is stored separately from `ciphertext` (matching OpenSSL's raw GCM
API, which is what the C++ side calls directly via
EVP_CIPHER_CTX_ctrl(..., EVP_CTRL_GCM_GET_TAG, ...)) rather than appended
to it, even though `cryptography`'s own AESGCM wrapper returns them
concatenated -- this module splits/rejoins them so the two languages
produce and consume field-for-field identical envelopes. Verified for real
cross-language interoperability, not merely asserted: see
void-systems/tests/unit/test_upstox_token_vault.py's two golden-fixture tests, one
encrypted by the real C++ UpstoxAuth and decrypted here, one encrypted here
and decrypted by the real C++ UpstoxAuth (fixtures captured once from each
side's real implementation, not hand-constructed).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# UpstoxAuth.cpp: kPbkdfIterations. Do not change without updating the C++
# side to match -- the two must derive the identical key from the identical
# secret for either language to ever read the other's file.
PBKDF2_ITERATIONS = 200_000
KEY_LENGTH_BYTES = 32  # AES-256
SALT_LENGTH_BYTES = 16
IV_LENGTH_BYTES = 12  # GCM standard nonce length; UpstoxAuth.cpp: iv(12)
TAG_LENGTH_BYTES = 16  # GCM standard tag length; UpstoxAuth.cpp: tag(16)


class TokenVaultError(Exception):
    """Raised on a malformed envelope, a wrong secret, or a tampered
    ciphertext -- callers must treat this as "no usable token", never
    silently fall back to returning corrupt or partial plaintext."""


def _derive_key(secret: str, salt: bytes) -> bytes:
    """PBKDF2-HMAC-SHA256, 200,000 iterations, 32-byte key -- identical
    parameters to UpstoxAuth.cpp's derive_key(). `secret` is the Upstox API
    secret (UPSTOX_SECRET_KEY), the same value UpstoxCredentials::api_secret
    resolves to on the C++ side."""
    return hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, PBKDF2_ITERATIONS, dklen=KEY_LENGTH_BYTES)


def encrypt_token_envelope(plaintext_json: str, secret: str) -> str:
    """Encrypts `plaintext_json` (the same {"access_token": ..., ...}
    document the file used to hold in plaintext) into the envelope shape
    documented at module level. Returns the envelope serialized as JSON
    text with a trailing newline, ready to write to disk."""
    if not secret:
        raise TokenVaultError("cannot encrypt: no Upstox API secret available to derive a key from")
    salt = os.urandom(SALT_LENGTH_BYTES)
    iv = os.urandom(IV_LENGTH_BYTES)
    key = _derive_key(secret, salt)
    combined = AESGCM(key).encrypt(iv, plaintext_json.encode("utf-8"), None)
    # AESGCM.encrypt() returns ciphertext with the tag appended; split it
    # into the two separate fields UpstoxAuth.cpp's envelope carries.
    ciphertext, tag = combined[:-TAG_LENGTH_BYTES], combined[-TAG_LENGTH_BYTES:]
    envelope = {
        "version": 1,
        "cipher": "AES-256-GCM",
        "kdf": "PBKDF2-HMAC-SHA256",
        "iterations": PBKDF2_ITERATIONS,
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }
    return json.dumps(envelope, indent=2, sort_keys=True) + "\n"


def decrypt_token_envelope(envelope_json: str, secret: str) -> str:
    """Inverse of encrypt_token_envelope(). Raises TokenVaultError (never
    returns corrupt plaintext) on a malformed envelope, a wrong secret, or
    a tampered ciphertext -- GCM authentication failure is exactly the
    signal that distinguishes those, and it is not safe to ignore."""
    try:
        envelope: dict[str, Any] = json.loads(envelope_json)
        salt = base64.b64decode(envelope["salt"])
        iv = base64.b64decode(envelope["iv"])
        tag = base64.b64decode(envelope["tag"])
        ciphertext = base64.b64decode(envelope["ciphertext"])
    except Exception as exc:
        raise TokenVaultError(f"malformed token envelope: {exc}") from exc
    if not secret:
        raise TokenVaultError("cannot decrypt: no Upstox API secret available to derive a key from")
    key = _derive_key(secret, salt)
    try:
        plaintext = AESGCM(key).decrypt(iv, ciphertext + tag, None)
    except Exception as exc:
        # cryptography raises cryptography.exceptions.InvalidTag on GCM
        # authentication failure (wrong secret, or a tampered/corrupt
        # envelope) -- caught broadly and re-raised as this module's own
        # exception type so callers do not need to import a hazmat symbol
        # just to catch it.
        raise TokenVaultError("token envelope authentication failed (wrong secret, or tampered/corrupt file)") from exc
    return plaintext.decode("utf-8")


def is_encrypted_envelope(raw_text: str) -> bool:
    """Cheap format check for a caller migrating an old plaintext file: a
    real envelope is a JSON object carrying "ciphertext"; a legacy
    plaintext token document has "access_token" instead and no such key."""
    try:
        doc = json.loads(raw_text)
    except Exception:
        return False
    return isinstance(doc, dict) and "ciphertext" in doc
