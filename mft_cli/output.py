from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")
SENSITIVE_PARTS = ("token", "secret", "password", "credential", "oauth", "authorization", "account", "api_key", "private_key", "order_payload")
SAFE_POLICY_KEYS = {"redact_secrets"}
SECRET_VALUE = re.compile(r"(?i)(?:\bbearer\s+\S+|(?:access[_-]?token|api[_-]?key|secret|password|oauth[_-]?code)\s*[=:]\s*\S+|https?://[^/\s]+@)")


def sensitive_key(key: object) -> bool:
    name = str(key).lower()
    return name not in SAFE_POLICY_KEYS and any(part in name for part in SENSITIVE_PARTS)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if sensitive_key(key) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str) and SECRET_VALUE.search(value):
        return "[REDACTED]"
    return value


def envelope(command: tuple[str, ...], mode: str | None, run_id: str, result: dict) -> dict:
    checks = result.get("checks", {})
    warnings = result.get("warnings")
    if warnings is None:
        warnings = [name for name, item in checks.items() if isinstance(item, dict) and item.get("status") in {"WARN", "UNAVAILABLE", "BLOCKED"}]
    return redact({
        "schema_version": 1,
        "command": " ".join(command),
        "mode": mode or "unknown",
        "status": result.get("status", "FAILED"),
        "run_id": run_id,
        "timestamp_ist": datetime.now(IST).isoformat(),
        "checks": checks,
        "data": result.get("data", {}),
        "warnings": warnings,
        "artifacts": result.get("artifacts", []),
    })


def render(payload: dict, fmt: str) -> str:
    payload = redact(payload)
    if fmt == "json":
        return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
    if fmt == "yaml":
        import yaml

        return yaml.safe_dump(payload, sort_keys=True, allow_unicode=True).rstrip()
    lines = [f"{payload['command']}: {payload['status']}  mode={payload['mode']}  run={payload['run_id']}"]
    for name, check in payload.get("checks", {}).items():
        detail = check.get("detail", "") if isinstance(check, dict) else ""
        status = check.get("status", "") if isinstance(check, dict) else str(check)
        lines.append(f"  {name:28} {status:11} {detail}")
    for key, value in payload.get("data", {}).items():
        shown = json.dumps(value, sort_keys=True, ensure_ascii=False) if isinstance(value, (dict, list)) else value
        lines.append(f"  {key}: {shown}")
    for warning in payload.get("warnings", []):
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)
