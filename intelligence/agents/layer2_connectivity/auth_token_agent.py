from __future__ import annotations

import base64
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, IST, run_agent_cli
from agents.shared.upstox_token_vault import TokenVaultError, decrypt_token_envelope, encrypt_token_envelope, is_encrypted_envelope


class AuthTokenAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.reload_config() after a real token refresh

    def __init__(self) -> None:
        super().__init__("auth_token_agent", 300, market_hours_only=False)
        self.token_path = Path(os.getenv("UPSTOX_TOKEN_JSON", "runtime/upstox_token.json"))

    async def run_once(self) -> None:
        token_doc = self._load_token_doc()
        token = token_doc.get("access_token") or os.getenv("UPSTOX_ACCESS_TOKEN") or os.getenv("UPSTOX_SANDBOX_ACCESS_TOKEN", "")
        minutes = self._minutes_until_expiry(token)
        now = datetime.now(IST)
        force_daily = now.hour == 3 and 20 <= now.minute <= 30
        refreshed = False
        if force_daily or minutes < 60:
            if os.getenv("AGENT_TEST_MODE") == "true":
                self.log("INFO", "auth_token_refresh_skipped_in_test_mode", minutes_until_expiry=minutes)
                return
            refreshed = await self._refresh_token(token_doc)
            if refreshed:
                await self.api.reload_config()
            else:
                await self.alert(f"Upstox token refresh failed; minutes_until_expiry={minutes:.1f}", "CRITICAL")
        self.log("INFO", "auth_token_check", minutes_until_expiry=minutes, force_daily=force_daily, refreshed=refreshed)

    def _load_token_doc(self) -> dict:
        if not self.token_path.exists():
            return {}
        try:
            raw = self.token_path.read_text(encoding="utf-8")
        except Exception:
            return {}
        if is_encrypted_envelope(raw):
            secret = self._api_secret()
            if not secret:
                self.log("WARNING", "auth_token_decrypt_skipped_no_secret")
                return {}
            try:
                plaintext = decrypt_token_envelope(raw, secret)
            except TokenVaultError as exc:
                self.log("ERROR", "auth_token_decrypt_failed", error=str(exc))
                return {}
            try:
                doc = json.loads(plaintext)
            except Exception:
                return {}
            return doc if isinstance(doc, dict) else {}
        # MFT-105 migration path: a file written before this fix is still
        # plain JSON. Read it as-is for this cycle -- a real refresh_token
        # sitting in a legacy file must not be discarded, or the very next
        # refresh attempt would fail with no refresh_token available at
        # all. _persist_token_response() below always writes the encrypted
        # format now, so the next successful refresh upgrades this file in
        # place with no separate migration step or operator action needed.
        try:
            doc = json.loads(raw)
        except Exception:
            return {}
        if isinstance(doc, dict) and doc:
            self.log("WARNING", "auth_token_file_still_plaintext_will_migrate_on_next_refresh")
        return doc if isinstance(doc, dict) else {}

    @staticmethod
    def _api_secret() -> str:
        return os.getenv("UPSTOX_SECRET_KEY") or os.getenv("UPSTOX_API_SECRET", "")

    @staticmethod
    def _minutes_until_expiry(token: str) -> float:
        try:
            payload = token.split(".")[1]
            padded = payload + "=" * (-len(payload) % 4)
            data = json.loads(base64.urlsafe_b64decode(padded.encode()))
            exp = float(data.get("exp", 0))
            return (exp - time.time()) / 60.0
        except Exception:
            return 0.0

    async def _refresh_token(self, token_doc: dict) -> bool:
        refresh_token = token_doc.get("refresh_token") or os.getenv("UPSTOX_REFRESH_TOKEN", "")
        api_key = os.getenv("UPSTOX_API_KEY", "")
        api_secret = self._api_secret()
        redirect_uri = os.getenv("UPSTOX_REDIRECT_URI", "")
        if not refresh_token or not api_key or not api_secret:
            return False
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    "https://api.upstox.com/v3/login/authorization/token",
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                        "client_id": api_key,
                        "client_secret": api_secret,
                        "redirect_uri": redirect_uri,
                    },
                )
                if response.status_code >= 400:
                    return False
                data = response.json()
                if "access_token" not in data:
                    return False
                self._persist_token_response(data)
                return True
        except Exception:
            return False

    def _persist_token_response(self, data: dict) -> None:
        """Encrypts the OAuth token bundle and writes it with restricted
        permissions.

        MFT-088 found this file held a live OAuth token bundle
        (access_token, refresh_token) in plaintext -- unlike the C++
        engine's own token vault (void-systems/markets/connectivity/upstox/UpstoxAuth.cpp,
        runtime/upstox_token.enc), which is AES-256-GCM encrypted AND
        restricted to 0600 -- and matched the permission restriction here
        as the smallest immediately-safe mitigation, tracking the larger
        encryption fix separately. MFT-105 (this fix, operator-approved
        addition of the `cryptography` dependency): encrypts using the
        exact same scheme as the C++ vault
        (void-systems/intelligence/agents/shared/upstox_token_vault.py, AES-256-GCM +
        PBKDF2-HMAC-SHA256, verified byte-compatible against the real C++
        implementation both directions -- see
        void-systems/tests/unit/test_upstox_token_vault.py and
        void-systems/tests/unit/prod_core_tests.cpp::test_upstox_auth_encrypted_token_vault)
        rather than inventing a second, divergent scheme. Refuses to
        persist (raises) rather than silently falling back to plaintext
        when no secret is available to derive a key from -- the caller
        (_refresh_token) already checks api_secret is non-empty before
        ever reaching this method, so that should be unreachable in
        practice; the check exists so a future caller cannot accidentally
        reintroduce a plaintext write path by skipping it.

        Factored out from _refresh_token so it is testable without mocking
        the network call.

        Deliberately does NOT use the shared `write_json` helper here: that
        helper writes its temp file with the process's default (umask-only)
        permissions and only this caller chmod'd it to 0600 afterward --
        under a permissive umask (e.g. the common 022), the token bundle was
        briefly world/group-readable between the atomic rename and the
        chmod call. `os.open(..., 0o600)` requests the restrictive mode at
        CREATION time instead: umask can only clear bits from a requested
        mode, never add them, so the temp file is never more permissive
        than 0600 at any point, including the instant it is created.
        """
        secret = self._api_secret()
        if not secret:
            raise TokenVaultError("refusing to persist an Upstox token without an encryption secret")
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.token_path.with_suffix(self.token_path.suffix + ".tmp")
        plaintext_payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
        envelope = encrypt_token_envelope(plaintext_payload, secret)
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(envelope)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        os.replace(tmp_path, self.token_path)


if __name__ == "__main__":
    run_agent_cli(AuthTokenAgent())
