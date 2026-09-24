#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
if [[ "${VOID_SYSTEMS_IGNORE_DOTENV:-false}" != "true" ]]; then
  load_dotenv
fi
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

SESSION_DATE="${VOID_SYSTEMS_SESSION_DATE:-$(TZ=Asia/Kolkata date +%Y%m%d)}"
REPORT_DIR="${VOID_SYSTEMS_FULL_STACK_REPORT_DIR:-research/data/analytics/session_tests/${SESSION_DATE}}"
RESULTS_JSONL="${VOID_SYSTEMS_TODAY_TEST_RESULTS:-${REPORT_DIR}/today_remaining_tests.jsonl}"
ARTIFACT="${VOID_SYSTEMS_UPSTOX_ORDER_LATENCY_ARTIFACT:-${REPORT_DIR}/upstox_order_latency_probe.json}"

mkdir -p "${REPORT_DIR}" runtime
require_file "${PYTHON_BIN}"

"${PYTHON_BIN}" - "${ARTIFACT}" "${RESULTS_JSONL}" <<'PY'
from __future__ import annotations

import http.client
import json
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


ARTIFACT = Path(sys.argv[1])
RESULTS_JSONL = Path(sys.argv[2])
ALLOWLIST_BASE = "https://api-sandbox.upstox.com/v3"


def env_text(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


def env_int(key: str, default: int) -> int:
    try:
        return int(env_text(key, str(default)))
    except Exception:
        return default


def env_float(key: str, default: float) -> float:
    try:
        return float(env_text(key, str(default)))
    except Exception:
        return default


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = round((pct / 100.0) * (len(ordered) - 1))
    return ordered[max(0, min(len(ordered) - 1, index))]


def stats(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {"count": 0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "min": 0.0, "max": 0.0, "avg": 0.0}
    return {
        "count": len(values),
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
        "p99": percentile(values, 99),
        "min": min(values),
        "max": max(values),
        "avg": statistics.fmean(values),
    }


def compact_error(status: int, body: bytes) -> str:
    text = body.decode("utf-8", errors="replace")
    if not text:
        return f"http_status_{status}"
    try:
        doc = json.loads(text)
        if isinstance(doc, dict):
            for key in ("message", "error", "errors"):
                if key in doc:
                    return str(doc[key])[:240]
            if "status" in doc:
                return str(doc["status"])[:240]
    except Exception:
        pass
    return text.replace("\n", " ")[:240]


def extract_order_id(body: bytes) -> str:
    try:
        doc = json.loads(body.decode("utf-8", errors="replace"))
        data = doc.get("data", {}) if isinstance(doc, dict) else {}
        ids = data.get("order_ids")
        if isinstance(ids, list) and ids:
            return str(ids[0])
        if data.get("order_id"):
            return str(data["order_id"])
    except Exception:
        return ""
    return ""


def extract_platform_latency_ms(body: bytes) -> float:
    try:
        doc = json.loads(body.decode("utf-8", errors="replace"))
        metadata = doc.get("metadata", {}) if isinstance(doc, dict) else {}
        value = metadata.get("latency", 0)
        return float(value or 0)
    except Exception:
        return 0.0


def write_result(status: str, detail: str, report: dict[str, Any], exit_code: int) -> None:
    ARTIFACT.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    RESULTS_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS_JSONL.open("a", encoding="utf-8") as out:
        out.write(json.dumps({
            "ts_ns": time.time_ns(),
            "name": "upstox_sandbox_order_latency_probe",
            "status": status,
            "phase": "sandbox_latency",
            "detail": detail,
            "artifact": str(ARTIFACT),
        }, separators=(",", ":")) + "\n")
    print(json.dumps({
        "status": status,
        "detail": detail,
        "artifact": str(ARTIFACT),
        "summary": report.get("summary", {}),
    }, indent=2, sort_keys=True))
    raise SystemExit(exit_code)


def current_internal_latency() -> dict[str, Any]:
    port = env_text("VOID_SYSTEMS_HEALTH_PORT", "18081")
    url = env_text("VOID_SYSTEMS_INTERNAL_LATENCY_URL", f"http://127.0.0.1:{port}/internal/latency")
    health_url = env_text("VOID_SYSTEMS_INTERNAL_HEALTH_URL", f"http://127.0.0.1:{port}/internal/health")
    result: dict[str, Any] = {"latency_url": url, "health_url": health_url, "available": False}
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            latency = json.loads(resp.read().decode("utf-8", errors="replace"))
        result["latency"] = latency
        result["available"] = True
        result["end_to_end_p99_us"] = float(latency.get("end_to_end", {}).get("p99_us", 0) or 0)
    except Exception as exc:
        result["latency_error"] = str(exc)[:200]
        result["end_to_end_p99_us"] = 0.0
    try:
        with urllib.request.urlopen(health_url, timeout=2) as resp:
            health = json.loads(resp.read().decode("utf-8", errors="replace"))
        result["engine"] = {
            "ok": bool(health.get("ok")),
            "mode": health.get("mode"),
            "paper_trade": health.get("paper_trade"),
            "paused": health.get("paused"),
            "messages": health.get("messages"),
            "orders": health.get("orders"),
            "fills": health.get("fills"),
        }
    except Exception as exc:
        result["health_error"] = str(exc)[:200]
    return result


class SandboxClient:
    def __init__(self, base: str, token: str) -> None:
        parsed = urllib.parse.urlparse(base)
        self.host = parsed.netloc
        self.prefix = parsed.path.rstrip("/")
        self.token = token
        self.conn = http.client.HTTPSConnection(self.host, timeout=15)
        # Upstox answers back-to-back calls with 429 "Too Many Request Sent" (first
        # run, 2026-09-24: ~13 calls inside a second), so space them out.
        self.min_gap_s = max(0, env_int("VOID_SYSTEMS_UPSTOX_SANDBOX_MIN_GAP_MS", 150)) / 1000.0
        self.last_request = 0.0

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = b""
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
            "Connection": "keep-alive",
            "User-Agent": "VOID SYSTEMS/3.0",
        }
        if payload is not None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        wait = self.last_request + self.min_gap_s - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last_request = time.monotonic()
        start = time.perf_counter_ns()
        try:
            self.conn.request(method, self.prefix + path, body=body, headers=headers)
            resp = self.conn.getresponse()
            resp_body = resp.read()
        except Exception:
            self.close()
            self.conn = http.client.HTTPSConnection(self.host, timeout=15)
            start = time.perf_counter_ns()
            self.conn.request(method, self.prefix + path, body=body, headers=headers)
            resp = self.conn.getresponse()
            resp_body = resp.read()
        elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000.0
        ok = 200 <= int(resp.status) < 300
        return {
            "ok": ok,
            "status": int(resp.status),
            "latency_ms": elapsed_ms,
            "order_id": extract_order_id(resp_body),
            "platform_latency_ms": extract_platform_latency_ms(resp_body),
            "error": "" if ok else compact_error(int(resp.status), resp_body),
        }


def main() -> None:
    base = env_text("VOID_SYSTEMS_UPSTOX_SANDBOX_BASE_URL", ALLOWLIST_BASE).rstrip("/")
    token = env_text("UPSTOX_SANDBOX_ACCESS_TOKEN")
    iterations = max(1, min(env_int("VOID_SYSTEMS_UPSTOX_SANDBOX_PROBE_ITERATIONS", 5), 25))
    instrument = env_text("VOID_SYSTEMS_SANDBOX_INSTRUMENT", "NSE_EQ|INE002A01018")
    qty = max(1, env_int("VOID_SYSTEMS_SANDBOX_QTY", 1))
    price = env_float("VOID_SYSTEMS_SANDBOX_LIMIT_PRICE", 1.00)

    report: dict[str, Any] = {
        "ts_ns": time.time_ns(),
        "base_url": base,
        "instrument": instrument,
        "quantity": qty,
        "price": price,
        "iterations_requested": iterations,
        "internal_engine": current_internal_latency(),
        "details_supported": True,
        "events": [],
    }

    if base != ALLOWLIST_BASE:
        write_result("BLOCKED", f"base url is not allowlisted: {base}", report, 0)
    if not token:
        write_result("BLOCKED", "missing UPSTOX_SANDBOX_ACCESS_TOKEN", report, 0)

    place_payload = {
        "quantity": qty,
        "product": "I",
        "validity": "DAY",
        "price": price,
        "tag": "void_systems_latency_probe",
        "instrument_token": instrument,
        "order_type": "LIMIT",
        "transaction_type": "BUY",
        "disclosed_quantity": 0,
        "trigger_price": 0,
        "is_amo": False,
    }
    modify_payload = {
        "quantity": qty,
        "validity": "DAY",
        "price": price,
        "order_id": "",
        "order_type": "LIMIT",
        "disclosed_quantity": 0,
        "trigger_price": 0,
    }

    client = SandboxClient(base, token)
    status = "PASS"
    detail = "completed"
    try:
        for index in range(iterations):
            row: dict[str, Any] = {"iteration": index + 1}
            lifecycle_start = time.perf_counter_ns()

            payload = dict(place_payload)
            payload["tag"] = f"void_systems_latency_{int(time.time())}_{index + 1}"
            place = client.request("POST", "/order/place", payload)
            row["place"] = place
            order_id = place.get("order_id", "")
            row["order_id"] = order_id
            if not place["ok"] or not order_id:
                status = "BLOCKED" if place["status"] in (401, 403) else "FAIL"
                detail = f"place failed status={place['status']} reason={place.get('error', 'no_order_id')}"
                row["lifecycle_total_ms"] = (time.perf_counter_ns() - lifecycle_start) / 1_000_000.0
                report["events"].append(row)
                break

            details = client.request("GET", "/order/details?" + urllib.parse.urlencode({"order_id": str(order_id)}))
            if not details["ok"] and details["status"] == 404:
                details["unsupported"] = True
                report["details_supported"] = False
            row["details"] = details
            payload = dict(modify_payload)
            payload["order_id"] = str(order_id)
            modify = client.request("PUT", "/order/modify", payload)
            row["modify"] = modify
            cancel = client.request("DELETE", "/order/cancel?" + urllib.parse.urlencode({"order_id": str(order_id)}))
            row["cancel"] = cancel
            row["lifecycle_total_ms"] = (time.perf_counter_ns() - lifecycle_start) / 1_000_000.0
            report["events"].append(row)

            if not cancel["ok"]:
                status = "FAIL"
                detail = f"cancel failed order_id={order_id} status={cancel['status']} reason={cancel.get('error', '')}"
                break
            if not modify["ok"]:
                status = "FAIL"
                detail = f"modify failed order_id={order_id} status={modify['status']} reason={modify.get('error', '')}"
                break
    finally:
        client.close()

    events = report["events"]
    completed = [event for event in events if event.get("cancel", {}).get("ok")]
    summary = {
        "iterations_completed": len(completed),
        "details_supported": bool(report.get("details_supported", True)),
        "place_ack_ms": stats([float(event["place"]["latency_ms"]) for event in completed if "place" in event]),
        "details_ms": stats([float(event["details"]["latency_ms"]) for event in completed if "details" in event]),
        "modify_ack_ms": stats([float(event["modify"]["latency_ms"]) for event in completed if "modify" in event]),
        "cancel_ack_ms": stats([float(event["cancel"]["latency_ms"]) for event in completed if "cancel" in event]),
        "lifecycle_total_ms": stats([float(event["lifecycle_total_ms"]) for event in completed]),
        "upstox_platform_place_latency_ms": stats([
            float(event["place"].get("platform_latency_ms", 0) or 0) for event in completed if "place" in event
        ]),
        "upstox_platform_cancel_latency_ms": stats([
            float(event["cancel"].get("platform_latency_ms", 0) or 0) for event in completed if "cancel" in event
        ]),
    }
    internal_p99_us = float(report.get("internal_engine", {}).get("end_to_end_p99_us", 0) or 0)
    place_p99_ms = float(summary["place_ack_ms"]["p99"])
    summary["combined_internal_plus_place_ack_p99_ms"] = place_p99_ms + (internal_p99_us / 1000.0)
    summary["internal_end_to_end_p99_ms"] = internal_p99_us / 1000.0
    report["summary"] = summary
    report["status"] = status
    report["detail"] = detail

    if status == "PASS" and len(completed) != iterations:
        status = "FAIL"
        detail = f"completed {len(completed)} of {iterations} iterations"
        report["status"] = status
        report["detail"] = detail

    write_result(status, detail, report, 0 if status in {"PASS", "BLOCKED"} else 1)


if __name__ == "__main__":
    main()
PY
