#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
SESSION_DATE="${VOID_SYSTEMS_SESSION_DATE:-$(TZ=Asia/Kolkata date +%Y%m%d)}"
REPORT_DIR="${VOID_SYSTEMS_FULL_STACK_REPORT_DIR:-data/analytics/session_tests/${SESSION_DATE}}"
MANIFEST="${VOID_SYSTEMS_FULL_STACK_MANIFEST:-runtime/full_stack_paper_session.json}"
BASE="http://127.0.0.1:${HEALTH_PORT}"
SNAPSHOT="${REPORT_DIR}/status_$(date -u +%Y%m%dT%H%M%SZ).json"

mkdir -p "${REPORT_DIR}"
require_cmd curl
require_cmd jq
require_file "${PYTHON_BIN}"

fetch_json() {
  local endpoint="$1"
  curl -fsS --max-time 2 "${BASE}${endpoint}" 2>/dev/null || printf '{}\n'
}

health_json="$(fetch_json /internal/health)"
latency_json="$(fetch_json /internal/latency)"
risk_json="$(fetch_json /internal/risk_metrics)"
orders_json="$(fetch_json /internal/orders)"
positions_json="$(fetch_json /internal/positions)"
pnl_json="$(fetch_json /internal/pnl)"
metrics_text="$(curl -fsS --max-time 2 "${BASE}/metrics" 2>/dev/null || true)"

"${PYTHON_BIN}" - "${SNAPSHOT}" "${MANIFEST}" "${health_json}" "${latency_json}" "${risk_json}" \
  "${orders_json}" "${positions_json}" "${pnl_json}" "${metrics_text}" <<'PY'
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

snapshot_path = Path(sys.argv[1])
manifest_path = Path(sys.argv[2])
health = json.loads(sys.argv[3] or "{}")
latency = json.loads(sys.argv[4] or "{}")
risk = json.loads(sys.argv[5] or "{}")
orders = json.loads(sys.argv[6] or "{}")
positions = json.loads(sys.argv[7] or "{}")
pnl = json.loads(sys.argv[8] or "{}")
metrics_text = sys.argv[9] if len(sys.argv) > 9 else ""

def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

def pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False

def file_state(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {"exists": False}
    return {"exists": True, "size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns}

def stage_p99(stage: str) -> float:
    value = latency.get(stage, {}).get("p99_us", 0)
    try:
        return float(value)
    except Exception:
        return 0.0

manifest = read_json(manifest_path)
pids = manifest.get("pids", {})
now_ns = time.time_ns()
last_tick = int(health.get("last_tick_timestamp", now_ns) or now_ns)
stale_s = max(0.0, (now_ns - last_tick) / 1_000_000_000)
instrument_count = len(health.get("instruments", {}) or {})
open_order_count = int(orders.get("count", 0) or 0) if isinstance(orders, dict) else 0
position_count = int(positions.get("count", 0) or 0) if isinstance(positions, dict) else 0
ist_now = datetime.now(ZoneInfo("Asia/Kolkata"))
ist_seconds = ist_now.hour * 3600 + ist_now.minute * 60 + ist_now.second
pre_close_or_later = ist_seconds >= 15 * 3600 + 15 * 60
run_dir = manifest.get("run_dir")
log_base = Path(run_dir) / "logs" if isinstance(run_dir, str) and run_dir else Path("logs")
if not log_base.exists():
    log_base = Path("logs")

checks = {
    "trading_process_alive": pid_alive(pids.get("trading")) or bool(health.get("ok")),
    "engine_health_ok": bool(health.get("ok")),
    "paper_mode": health.get("mode") == "paper",
    "paper_trade": health.get("paper_trade") is True,
    "not_paused": health.get("paused") is False or (pre_close_or_later and position_count == 0),
    "risk_not_locked": risk.get("risk_locked") is False,
    "live_feed_active": int(health.get("messages", 0) or 0) > 0,
    "feed_not_stale_under_15s": stale_s <= 15,
    "five_or_more_instruments": instrument_count >= 5,
    "latency_feed_to_signal_p99_under_500us": stage_p99("feed_to_signal") <= 500,
    "latency_end_to_end_p99_under_1000us": stage_p99("end_to_end") <= 1000,
    "metrics_endpoint_nonempty": bool(metrics_text.strip()),
    "logs_exist": all(file_state(str(path))["exists"] for path in [
        log_base / "system.log",
        log_base / "risk.log",
        log_base / "trades.log",
        log_base / "latency.log",
    ]),
}
if open_order_count == 0 and int(health.get("orders", 0) or 0) == 0 and int(health.get("messages", 0) or 0) > 50:
    checks["orders_expected_after_warmup"] = False

snapshot = {
    "ts_ns": now_ns,
    "manifest": manifest,
    "checks": checks,
    "summary": {
        "messages": health.get("messages", 0),
        "orders": health.get("orders", 0),
        "fills": health.get("fills", 0),
        "open_orders": open_order_count,
        "positions": position_count,
        "instrument_count": instrument_count,
        "stale_seconds": round(stale_s, 3),
        "daily_pnl_paise": pnl.get("daily_pnl_paise", 0),
        "gross_exposure_paise": pnl.get("gross_exposure_paise", 0),
        "feed_to_signal_p99_us": stage_p99("feed_to_signal"),
        "signal_p99_us": stage_p99("signal"),
        "risk_p99_us": stage_p99("risk"),
        "gateway_p99_us": stage_p99("gateway"),
        "fill_p99_us": stage_p99("fill"),
        "end_to_end_p99_us": stage_p99("end_to_end"),
        "pre_close_or_later": pre_close_or_later,
    },
    "health": health,
    "latency": latency,
    "risk": risk,
    "orders": orders,
    "positions": positions,
    "pnl": pnl,
    "files": {
        "system_log": file_state(str(log_base / "system.log")),
        "risk_log": file_state(str(log_base / "risk.log")),
        "trades_log": file_state(str(log_base / "trades.log")),
        "latency_log": file_state(str(log_base / "latency.log")),
        "errors_log": file_state(str(log_base / "errors.log")),
        "agent_master_log": file_state("void-systems/intelligence/agents/logs/agents.jsonl"),
        "latency_realtime": file_state(str(Path(manifest.get("report_dir", "") or ".") / "latency_realtime.jsonl")),
        "healthcheck_state": file_state(str(Path(manifest.get("report_dir", "") or ".") / "healthcheck_state.json")),
    },
    "processes": {name: pid_alive(pid) for name, pid in pids.items()},
}
snapshot_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")

print("Full-stack paper status")
for key, ok in checks.items():
    print(f"{'PASS' if ok else 'FAIL'} {key}")
print(json.dumps(snapshot["summary"], indent=2))
failed = [key for key, ok in checks.items() if not ok]
if failed:
    print("failed_checks=" + ",".join(failed))
    raise SystemExit(10)
PY
