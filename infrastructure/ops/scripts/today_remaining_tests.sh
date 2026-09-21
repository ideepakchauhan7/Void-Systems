#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

MODE="all"
if [[ "${1:-}" == "--pre-session" || "${1:-}" == "--eod" || "${1:-}" == "--all" ]]; then
  MODE="${1#--}"
fi

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
SESSION_DATE="${VOID_SYSTEMS_SESSION_DATE:-$(TZ=Asia/Kolkata date +%Y%m%d)}"
REPORT_DIR="${VOID_SYSTEMS_FULL_STACK_REPORT_DIR:-data/analytics/session_tests/${SESSION_DATE}}"
RESULTS_JSONL="${VOID_SYSTEMS_TODAY_TEST_RESULTS:-${REPORT_DIR}/today_remaining_tests.jsonl}"
SUMMARY_JSON="${VOID_SYSTEMS_TODAY_TEST_SUMMARY:-${REPORT_DIR}/today_remaining_tests_summary.json}"
SOAK_LEDGER="${VOID_SYSTEMS_SOAK_LEDGER:-data/analytics/session_tests/paper_soak_ledger.jsonl}"

mkdir -p "${REPORT_DIR}" "$(dirname "${SOAK_LEDGER}")" runtime
require_file "${PYTHON_BIN}"

append_result() {
  local name="$1"
  local status="$2"
  local phase="$3"
  local detail="$4"
  local artifact="${5:-}"
  "${PYTHON_BIN}" - "${RESULTS_JSONL}" "${name}" "${status}" "${phase}" "${detail}" "${artifact}" <<'PY'
import json
import sys
import time
from pathlib import Path

path, name, status, phase, detail, artifact = sys.argv[1:7]
record = {
    "ts_ns": time.time_ns(),
    "name": name,
    "status": status,
    "phase": phase,
    "detail": detail,
    "artifact": artifact,
}
with Path(path).open("a", encoding="utf-8") as f:
    f.write(json.dumps(record, separators=(",", ":")) + "\n")
PY
}

run_expect_rc() {
  local name="$1"
  local expected="$2"
  shift 2
  local artifact="${REPORT_DIR}/${name}.out"
  local timeout_sec="${VOID_SYSTEMS_TEST_COMMAND_TIMEOUT_SEC:-180}"
  set +e
  timeout "${timeout_sec}s" "$@" > "${artifact}" 2>&1
  local rc=$?
  set -e
  if [[ "${rc}" -eq "${expected}" ]]; then
    append_result "${name}" "PASS" "pre_session" "rc=${rc}" "${artifact}"
  else
    append_result "${name}" "FAIL" "pre_session" "expected_rc=${expected} actual_rc=${rc}" "${artifact}"
    return 1
  fi
}

run_clean_replay() {
  local metrics="${REPORT_DIR}/clean_replay_metrics.csv"
  run_expect_rc "clean_replay_acceptance" 0 \
    env VOID_SYSTEMS_USE_LIVE_FEED=false VOID_SYSTEMS_METRICS_PATH="${metrics}" \
    "${BUILD_DIR}/trading_firm" --mode=paper --config="${CONFIG_PATH}" \
      --replay void-systems/research/data/market_data/prod_replay.jsonl --duration-sec=1 --health-port=0
  "${PYTHON_BIN}" - "${metrics}" "${RESULTS_JSONL}" <<'PY'
import csv
import json
import sys
import time
from pathlib import Path

metrics_path = Path(sys.argv[1])
results_path = Path(sys.argv[2])
values = {}
with metrics_path.open(newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        values[row["metric"]] = row["value"]
ok = int(float(values.get("messages", 0))) > 0
record = {
    "ts_ns": time.time_ns(),
    "name": "clean_replay_metrics_nonzero",
    "status": "PASS" if ok else "FAIL",
    "phase": "pre_session",
    "detail": json.dumps({"messages": values.get("messages"), "orders": values.get("orders"), "fills": values.get("fills")}),
    "artifact": str(metrics_path),
}
with results_path.open("a", encoding="utf-8") as f:
    f.write(json.dumps(record, separators=(",", ":")) + "\n")
raise SystemExit(0 if ok else 1)
PY
}

run_failure_injection_replays() {
  local malformed="runtime/today_malformed_replay.jsonl"
  printf 'not-json\n' > "${malformed}"
  run_expect_rc "malformed_replay_rejected" 8 \
    env VOID_SYSTEMS_USE_LIVE_FEED=false VOID_SYSTEMS_METRICS_PATH="${REPORT_DIR}/malformed_replay_metrics.csv" \
    "${BUILD_DIR}/trading_firm" --mode=paper --config="${CONFIG_PATH}" --replay "${malformed}" --duration-sec=1 --health-port=0

  local disconnect="runtime/today_disconnect_replay.jsonl"
  cat > "${disconnect}" <<'EOF'
{"type":"snapshot","symbol":"SIM_DISC","seq":1,"bids":[[100.00,1200],[99.95,1150],[99.90,1100],[99.85,1050],[99.80,1000]],"asks":[[100.10,800],[100.15,760],[100.20,720],[100.25,680],[100.30,640]]}
{"type":"disconnect","symbol":"SIM_DISC","seq":2}
{"type":"heartbeat","symbol":"SIM_DISC","seq":3}
{"type":"snapshot","symbol":"SIM_DISC","seq":4,"bids":[[100.00,1200],[99.95,1150],[99.90,1100],[99.85,1050],[99.80,1000]],"asks":[[100.10,800],[100.15,760],[100.20,720],[100.25,680],[100.30,640]]}
EOF
  local metrics="${REPORT_DIR}/disconnect_replay_metrics.csv"
  run_expect_rc "disconnect_replay_safe" 0 \
    env VOID_SYSTEMS_USE_LIVE_FEED=false VOID_SYSTEMS_METRICS_PATH="${metrics}" \
    "${BUILD_DIR}/trading_firm" --mode=paper --config="${CONFIG_PATH}" --replay "${disconnect}" --duration-sec=1 --health-port=0
  "${PYTHON_BIN}" - "${metrics}" "${RESULTS_JSONL}" <<'PY'
import csv
import json
import sys
import time
from pathlib import Path

metrics_path = Path(sys.argv[1])
results_path = Path(sys.argv[2])
values = {}
with metrics_path.open(newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        values[row["metric"]] = row["value"]
ok = int(float(values.get("reconnects", 0))) >= 1 and int(float(values.get("heartbeats", 0))) >= 1
record = {
    "ts_ns": time.time_ns(),
    "name": "disconnect_and_heartbeat_counted",
    "status": "PASS" if ok else "FAIL",
    "phase": "pre_session",
    "detail": json.dumps({"reconnects": values.get("reconnects"), "heartbeats": values.get("heartbeats")}),
    "artifact": str(metrics_path),
}
with results_path.open("a", encoding="utf-8") as f:
    f.write(json.dumps(record, separators=(",", ":")) + "\n")
raise SystemExit(0 if ok else 1)
PY
}

run_upstox_sandbox_order_lifecycle() {
  if [[ "${VOID_SYSTEMS_RUN_UPSTOX_SANDBOX_ORDER_LIFECYCLE:-false}" != "true" ]]; then
    append_result "upstox_sandbox_order_lifecycle" "SKIP" "pre_session" "set VOID_SYSTEMS_RUN_UPSTOX_SANDBOX_ORDER_LIFECYCLE=true to run the sandbox-only latency probe" ""
    return 0
  fi
  VOID_SYSTEMS_TODAY_TEST_RESULTS="${RESULTS_JSONL}" \
    VOID_SYSTEMS_UPSTOX_ORDER_LATENCY_ARTIFACT="${REPORT_DIR}/upstox_order_latency_probe.json" \
    void-systems/infrastructure/ops/scripts/upstox_sandbox_order_latency_probe.sh
}

run_pre_session() {
  : > "${RESULTS_JSONL}"
  require_file "${CONFIG_PATH}"
  require_file "${BUILD_DIR}/trading_firm"
  require_file "${BUILD_DIR}/prod_core_tests"
  require_file "${BUILD_DIR}/latency_regression"

  run_expect_rc "live_negative_startup_locked" 5 \
    "${BUILD_DIR}/trading_firm" --mode=live --config="${CONFIG_PATH}" --pre-live-check
  run_expect_rc "prod_core_destructive_risk_suite" 0 "${BUILD_DIR}/prod_core_tests"
  run_expect_rc "latency_regression_suite" 0 "${BUILD_DIR}/latency_regression"
  VOID_SYSTEMS_AGENT_SELF_TEST_REPORT="${REPORT_DIR}/agent_self_test_remaining.json" \
    run_expect_rc "agent_self_test_all_44" 0 void-systems/infrastructure/ops/scripts/agent_self_test.sh
  run_clean_replay
  run_failure_injection_replays
  run_upstox_sandbox_order_lifecycle
}

run_eod() {
  local latest_status
  latest_status="$(ls -1 "${REPORT_DIR}"/status_*.json 2>/dev/null | sort | tail -n 1 || true)"
  "${PYTHON_BIN}" - "${RESULTS_JSONL}" "${latest_status}" "${REPORT_DIR}" "${SOAK_LEDGER}" "${SESSION_DATE}" <<'PY'
import json
import sys
import time
from pathlib import Path

results_path = Path(sys.argv[1])
status_path = Path(sys.argv[2]) if sys.argv[2] else None
report_dir = Path(sys.argv[3])
ledger_path = Path(sys.argv[4])
session_date = sys.argv[5]

def append(name, status, detail, artifact=""):
    with results_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "ts_ns": time.time_ns(),
            "name": name,
            "status": status,
            "phase": "eod",
            "detail": detail,
            "artifact": artifact,
        }, separators=(",", ":")) + "\n")

status_doc = {}
status_clean = False
expected_offline_failures = {
    "trading_process_alive",
    "engine_health_ok",
    "paper_mode",
    "paper_trade",
    "not_paused",
    "risk_not_locked",
    "live_feed_active",
    "five_or_more_instruments",
    "metrics_endpoint_nonempty",
}
post_shutdown_path = report_dir / f"post_shutdown_health_{session_date}.json"
post_shutdown = {}
if post_shutdown_path.exists():
    try:
        post_shutdown = json.loads(post_shutdown_path.read_text(encoding="utf-8"))
    except Exception:
        post_shutdown = {}
if status_path is not None and status_path.exists():
    status_doc = json.loads(status_path.read_text(encoding="utf-8"))
    failed = [k for k, ok in status_doc.get("checks", {}).items() if not ok]
    if not failed:
        status_clean = True
        append("full_stack_status_final", "PASS", "all checks passed", str(status_path))
    elif (
        post_shutdown.get("expected_engine_offline") is True
        and post_shutdown.get("engine_offline_observed") is True
        and set(failed).issubset(expected_offline_failures)
    ):
        append(
            "full_stack_status_final",
            "SKIP",
            "engine was already offline before EOD status capture; post_shutdown confirms expected offline state",
            str(status_path),
        )
    else:
        append("full_stack_status_final", "FAIL", ",".join(failed), str(status_path))
else:
    append("full_stack_status_final", "FAIL", "missing status snapshot", "")

post_ok = post_shutdown.get("expected_engine_offline") is True and post_shutdown.get("engine_offline_observed") is True
append(
    "post_shutdown_engine_offline",
    "PASS" if post_ok else "FAIL",
    json.dumps({
        "expected_engine_offline": post_shutdown.get("expected_engine_offline"),
        "engine_offline_observed": post_shutdown.get("engine_offline_observed"),
    }),
    str(post_shutdown_path) if post_shutdown_path.exists() else "",
)

expected_nonempty_files = [
    report_dir / f"full_stack_eod_{session_date}.md",
    report_dir / f"eod_{session_date}.json",
    Path("logs/system.log"),
    Path("logs/latency.log"),
]
expected_present_files = [
    Path("logs/risk.log"),
    Path("logs/trades.log"),
]
missing = [str(p) for p in expected_nonempty_files if not p.exists() or p.stat().st_size == 0]
missing.extend(str(p) for p in expected_present_files if not p.exists())
append("eod_artifacts_present", "PASS" if not missing else "FAIL", json.dumps({"missing": missing}))

summary = status_doc.get("summary", {})
clean = status_clean
ledger_row = {
    "ts_ns": time.time_ns(),
    "session_date": session_date,
    "clean": clean,
    "messages": summary.get("messages", 0),
    "orders": summary.get("orders", 0),
    "fills": summary.get("fills", 0),
    "feed_to_signal_p99_us": summary.get("feed_to_signal_p99_us", 0),
    "end_to_end_p99_us": summary.get("end_to_end_p99_us", 0),
}
with ledger_path.open("a", encoding="utf-8") as f:
    f.write(json.dumps(ledger_row, separators=(",", ":")) + "\n")

rows = []
for line in ledger_path.read_text(encoding="utf-8", errors="ignore").splitlines():
    if not line.strip():
        continue
    try:
        row = json.loads(line)
    except Exception:
        continue
    if row.get("clean"):
        rows.append(row)
clean_dates = sorted({row["session_date"] for row in rows if row.get("session_date")})
remaining = max(0, 5 - len(clean_dates))
append("multi_day_paper_soak_progress", "PASS" if remaining == 0 else "PENDING", json.dumps({
    "clean_sessions": len(clean_dates),
    "remaining_to_5": remaining,
    "clean_dates": clean_dates[-10:],
}), str(ledger_path))
PY
}

summarize() {
  "${PYTHON_BIN}" - "${RESULTS_JSONL}" "${SUMMARY_JSON}" <<'PY'
import json
import sys
from collections import Counter
from pathlib import Path

results_path = Path(sys.argv[1])
summary_path = Path(sys.argv[2])
rows = []
if results_path.exists():
    for line in results_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.strip():
            rows.append(json.loads(line))
counts = Counter(row["status"] for row in rows)
blocking = [row for row in rows if row["status"] == "FAIL"]
summary = {
    "total": len(rows),
    "pass": counts["PASS"],
    "fail": counts["FAIL"],
    "skip": counts["SKIP"],
    "pending": counts["PENDING"],
    "blocking_failures": blocking,
}
summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print(json.dumps(summary, indent=2))
raise SystemExit(0 if not blocking else 20)
PY
}

case "${MODE}" in
  pre-session)
    run_pre_session
    summarize
    ;;
  eod)
    run_eod
    summarize
    ;;
  all)
    run_pre_session
    run_eod
    summarize
    ;;
  *)
    echo "usage: $0 [--pre-session|--eod|--all]" >&2
    exit 2
    ;;
esac
