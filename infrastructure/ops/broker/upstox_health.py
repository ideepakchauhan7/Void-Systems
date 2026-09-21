#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import load_dotenv  # noqa: E402
from agents.shared.config_manager import ConfigManager  # noqa: E402
from agents.shared.firm_management import log_agent, read_jsonl, safe_float, telegram_send, write_report  # noqa: E402
from agents.shared.upstox_token_vault import TokenVaultError, decrypt_token_envelope, is_encrypted_envelope  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
AGENT = "upstox_health"


def _access_token_from_doc(doc: object) -> str | None:
    """Validates the extracted value is a real, non-empty string before
    handing it back -- a malformed or legacy-shaped document could carry
    "access_token" as null, a number, or an empty string, and this is an
    ops health path: propagating any of those onward (into a JWT split()
    a few lines below) should fail closed (None) rather than surface a
    confusing downstream error."""
    if not isinstance(doc, dict):
        return None
    token = doc.get("access_token")
    return token if isinstance(token, str) and token else None


def _token_from_file(token_path: Path) -> str | None:
    """MFT-105: void-systems/intelligence/agents/layer2_connectivity/auth_token_agent.py now writes
    this file encrypted (matching void-systems/markets/connectivity/upstox/UpstoxAuth.cpp's own
    vault scheme). Decrypt when the file is in that format; a file still in
    the pre-fix plaintext shape (mid-migration -- see
    auth_token_agent.py::_load_token_doc's own migration note) is read
    as-is so this health check does not go blind during the transition.
    Returns None (not the empty string) on any failure, so the caller can
    distinguish "no usable value from this file" from "an empty token"."""
    try:
        raw = token_path.read_text(encoding="utf-8")
    except Exception:
        return None
    if is_encrypted_envelope(raw):
        secret = os.getenv("UPSTOX_SECRET_KEY") or os.getenv("UPSTOX_API_SECRET", "")
        if not secret:
            return None
        try:
            plaintext = decrypt_token_envelope(raw, secret)
        except TokenVaultError:
            return None
        try:
            return _access_token_from_doc(json.loads(plaintext))
        except Exception:
            return None
    try:
        return _access_token_from_doc(json.loads(raw))
    except Exception:
        return None


def _token_minutes_left() -> float:
    token_paths = [Path("runtime/upstox_token.json"), Path("runtime/upstox/token.json")]
    token = os.getenv("UPSTOX_ACCESS_TOKEN", "")
    for token_path in token_paths:
        if not token_path.exists():
            continue
        from_file = _token_from_file(token_path)
        if from_file:
            token = from_file
            break
    try:
        import base64

        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
        return (float(data.get("exp", 0)) - time.time()) / 60.0
    except Exception:
        return 0.0


async def run_health() -> dict:
    start = time.perf_counter()
    status_code = 0
    rate_remaining = None
    error = ""
    if os.getenv("AGENT_TEST_MODE") == "true":
        status_code = 200
        elapsed_ms = 1.0
    else:
        token = os.getenv("UPSTOX_ACCESS_TOKEN", "")
        base = os.getenv("UPSTOX_API_BASE_URL") or "https://api.upstox.com"
        try:
            import requests

            response = requests.get(
                f"{base.rstrip('/')}/v2/user/profile",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                timeout=10,
            )
            if response.status_code == 404:
                response = requests.get(
                    f"{base.rstrip('/')}/v3/user/get-funds-and-margin",
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                    timeout=10,
                )
            status_code = response.status_code
            for key in ("X-RateLimit-Remaining", "x-ratelimit-remaining"):
                if key in response.headers:
                    rate_remaining = safe_float(response.headers.get(key))
        except Exception as exc:
            error = str(exc)[:200]
        elapsed_ms = (time.perf_counter() - start) * 1000.0

    rejections = [r for r in read_jsonl("logs/risk.log", limit=5000) if r.get("event") == "order_rejected"]
    rejection_rate = len(rejections) / max(1, len(read_jsonl("logs/trades.log", limit=5000)))
    minutes_left = _token_minutes_left()
    action = "NONE"
    level = "GREEN"
    if rate_remaining is not None and rate_remaining < 20:
        action = "REDUCE_POLLING"
        level = "YELLOW"
        if rate_remaining < 5:
            action = "WEBSOCKET_ONLY_RECOMMENDED"
            level = "RED"
    if status_code in {401, 403}:
        action = "REFRESH_TOKEN_REQUIRED"
        level = "RED"
    elif status_code >= 500 or error:
        level = "RED"
    report = {
        "generated_at": datetime.now(IST).isoformat(),
        "status_code": status_code,
        "api_response_ms": elapsed_ms,
        "rate_limit_remaining": rate_remaining,
        "token_minutes_left": minutes_left,
        "recent_order_rejections": len(rejections),
        "rejection_rate_indicator": rejection_rate,
        "recommended_action": action,
        "health": level,
        "error": error,
    }
    path = write_report("void-systems/intelligence/agents/signals/broker_health.json", report)
    log_agent(AGENT, "INFO", "upstox_health_complete", health=level, report=str(path))
    if level == "RED" and not os.getenv("AGENT_TEST_MODE"):
        await telegram_send(f"Broker health RED: {error or status_code} action={action}", "CRITICAL")
    if action == "REDUCE_POLLING" and not os.getenv("AGENT_TEST_MODE"):
        ConfigManager().write_param("agents", "api_polling_reduced", True)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    load_dotenv()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    report = asyncio.run(run_health())
    print(json.dumps({"ok": True, "health": report["health"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
