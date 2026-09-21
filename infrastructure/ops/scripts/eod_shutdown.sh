#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
TEST_MODE=false
if [[ "${1:-}" == "--test" ]]; then
  TEST_MODE=true
  export AGENT_TEST_MODE=true
fi
BASE_URL="${INTERNAL_API_URL:-http://127.0.0.1:${HEALTH_PORT}}"
PID_FILE="$(trading_pid_file)"
EOD_DIR="${VOID_SYSTEMS_EOD_DIR:-data/eod}"
ANALYTICS_EOD_DIR="${VOID_SYSTEMS_ANALYTICS_EOD_DIR:-data/analytics/eod}"
DATE_IST="$(TZ=Asia/Kolkata date +%Y%m%d)"
LOG="logs/eod_${DATE_IST}.log"
MANIFEST="${ANALYTICS_EOD_DIR}/eod_${DATE_IST}.json"
PRE_SHUTDOWN_HEALTH="${EOD_DIR}/pre_shutdown_health_${DATE_IST}.json"
POST_SHUTDOWN_HEALTH="${EOD_DIR}/post_shutdown_health_${DATE_IST}.json"
RECONCILE_REQUIRED="${VOID_SYSTEMS_EOD_REQUIRE_RECONCILE:-false}"
CLEAR_EOD_KILL_FLAG="${VOID_SYSTEMS_EOD_CLEAR_KILL_SWITCH:-true}"

mkdir -p "${EOD_DIR}" "${ANALYTICS_EOD_DIR}" runtime logs

elog() {
  printf '[%s] %s\n' "$(TZ=Asia/Kolkata date '+%F %T %Z')" "$*" | tee -a "${LOG}"
}

endpoint_json() {
  local path="$1"
  local out="$2"
  if curl -fsS --max-time 2 "${BASE_URL}${path}" > "${out}.tmp" 2>/dev/null; then
    mv "${out}.tmp" "${out}"
    return 0
  fi
  rm -f "${out}.tmp"
  printf '{}\n' > "${out}"
  return 1
}

wait_for_flat_book() {
  for _ in $(seq 1 60); do
    local tmp="runtime/eod_orders.json"
    endpoint_json "/internal/orders" "${tmp}" >/dev/null || return 0
    local count
    count="$("${PYTHON_BIN}" - "${tmp}" <<'PY'
import json,sys
try:
    d=json.load(open(sys.argv[1]))
    rows=d.get("open_orders", d.get("orders", d if isinstance(d, list) else []))
    print(len(rows) if isinstance(rows, list) else 0)
except Exception:
    print(0)
PY
)"
    [[ "${count}" -eq 0 ]] && return 0
    sleep 2
  done
  return 1
}

capture_health() {
  local out="$1"
  local phase="$2"
  local health_tmp="runtime/${phase}_health.json"
  local positions_tmp="runtime/${phase}_positions.json"
  local pnl_tmp="runtime/${phase}_pnl.json"
  local orders_tmp="runtime/${phase}_orders.json"
  local health_ok=false
  endpoint_json "/internal/health" "${health_tmp}" >/dev/null && health_ok=true || true
  endpoint_json "/internal/positions" "${positions_tmp}" >/dev/null || true
  endpoint_json "/internal/pnl" "${pnl_tmp}" >/dev/null || true
  endpoint_json "/internal/orders" "${orders_tmp}" >/dev/null || true
  "${PYTHON_BIN}" - "${out}" "${phase}" "${health_ok}" "${PID_FILE}" "${health_tmp}" "${positions_tmp}" "${pnl_tmp}" "${orders_tmp}" <<'PY'
import json, os, sys, time
from pathlib import Path
out, phase, health_ok, pid_file, health_path, positions_path, pnl_path, orders_path = sys.argv[1:9]
def read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
pid = ""
pid_alive = False
try:
    pid = Path(pid_file).read_text(encoding="utf-8").strip()
    if pid:
        os.kill(int(pid), 0)
        pid_alive = True
except Exception:
    pid_alive = False
payload = {
    "ts_ns": time.time_ns(),
    "phase": phase,
    "internal_health_ok": health_ok == "true",
    "trading_pid": pid,
    "trading_pid_alive": pid_alive,
    "health": read(health_path),
    "positions": read(positions_path),
    "pnl": read(pnl_path),
    "orders": read(orders_path),
}
Path(out).parent.mkdir(parents=True, exist_ok=True)
Path(out).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
}

capture_post_shutdown() {
  local out="$1"
  local health_tmp="runtime/post_shutdown_health_check.json"
  local health_ok=false
  if [[ "${TEST_MODE}" != "true" ]]; then
    endpoint_json "/internal/health" "${health_tmp}" >/dev/null && health_ok=true || true
  else
    printf '{}\n' > "${health_tmp}"
  fi
  "${PYTHON_BIN}" - "${out}" "${health_ok}" "${PID_FILE}" "${health_tmp}" <<'PY'
import json, os, sys, time
from pathlib import Path
out, health_ok, pid_file, health_path = sys.argv[1:5]
pid = ""
pid_alive = False
try:
    pid = Path(pid_file).read_text(encoding="utf-8").strip()
    if pid:
        os.kill(int(pid), 0)
        pid_alive = True
except Exception:
    pid_alive = False
payload = {
    "ts_ns": time.time_ns(),
    "phase": "post_shutdown",
    "expected_engine_offline": True,
    "internal_health_ok": health_ok == "true",
    "trading_pid": pid,
    "trading_pid_alive": pid_alive,
    "engine_offline_observed": (health_ok != "true") and not pid_alive,
    "health": json.loads(Path(health_path).read_text(encoding="utf-8")) if Path(health_path).exists() else {},
}
Path(out).parent.mkdir(parents=True, exist_ok=True)
Path(out).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
}

elog "EOD sequence starting test_mode=${TEST_MODE}"
if [[ "${TEST_MODE}" != "true" ]]; then
  capture_health "${PRE_SHUTDOWN_HEALTH}" "pre_shutdown"
else
  printf '{"phase":"pre_shutdown","test_mode":true,"internal_health_ok":true}\n' > "${PRE_SHUTDOWN_HEALTH}"
fi
if [[ "${TEST_MODE}" != "true" ]]; then
  # MFT-085: found while implementing that item -- this raw POST bypassed
  # both Python clients entirely and would have silently started failing
  # (401, swallowed by the existing || fallback below) the moment the
  # server required a secret. -H sends nothing extra when
  # INTERNAL_API_SECRET is unset, matching the server's own fail-closed
  # default rather than papering over it with a fake value.
  curl -fsS --max-time 2 -X POST "${BASE_URL}/internal/pause" \
    ${INTERNAL_API_SECRET:+-H "X-Internal-Api-Secret: ${INTERNAL_API_SECRET}"} \
    -d '{"reason":"eod_shutdown"}' >/dev/null 2>&1 || elog "pause endpoint unavailable; continuing"
  wait_for_flat_book || elog "open-order wait timed out; continuing with snapshots"
  endpoint_json "/internal/positions" "${EOD_DIR}/positions_${DATE_IST}.json" >/dev/null || true
  endpoint_json "/internal/pnl" "${EOD_DIR}/pnl_${DATE_IST}.json" >/dev/null || true
else
  printf '{}\n' > "${EOD_DIR}/positions_${DATE_IST}.json"
  printf '{}\n' > "${EOD_DIR}/pnl_${DATE_IST}.json"
fi

set +e
"${PYTHON_BIN}" void-systems/infrastructure/ops/reconciliation/full_reconcile.py --run-once
reconcile_status=$?
set -e
if [[ "${reconcile_status}" -ne 0 ]]; then
  elog "full reconciliation returned rc=${reconcile_status}"
  notify_event "WARN" "EOD reconciliation returned rc=${reconcile_status}"
  if [[ "${RECONCILE_REQUIRED}" == "true" ]]; then
    exit "${reconcile_status}"
  fi
fi

set +e
"${PYTHON_BIN}" void-systems/intelligence/agents/layer9_operations/reporting_agent.py --test >/dev/null 2>&1
reporting_status=$?
set -e

if [[ "${TEST_MODE}" == "true" ]]; then
  backup_status=0
else
  set +e
  void-systems/infrastructure/ops/scripts/backup_logs.sh
  backup_status=$?
  set -e
fi
if [[ "${backup_status}" -ne 0 ]]; then
  notify_event "CRITICAL" "EOD log backup failed rc=${backup_status}"
  exit "${backup_status}"
fi

set +e
"${PYTHON_BIN}" void-systems/intelligence/agents/layer1_infrastructure/log_management_agent.py --test >/dev/null 2>&1
log_mgmt_status=$?
set -e

if [[ "${TEST_MODE}" != "true" && -f "${PID_FILE}" ]] && pid_is_alive "$(cat "${PID_FILE}")"; then
  pid="$(cat "${PID_FILE}")"
  elog "sending TERM to trading process pid=${pid}"
  kill -TERM "${pid}" >/dev/null 2>&1 || true
  for _ in $(seq 1 20); do
    pid_is_alive "${pid}" || break
    sleep 1
  done
  pid_is_alive "${pid}" && kill -KILL "${pid}" >/dev/null 2>&1 || true
  rm -f "${PID_FILE}"
fi

if [[ "${TEST_MODE}" != "true" ]] && pgrep -f "void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py" >/dev/null 2>&1; then
  pkill -TERM -f "void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py" >/dev/null 2>&1 || true
fi

capture_post_shutdown "${POST_SHUTDOWN_HEALTH}"

"${PYTHON_BIN}" - "${MANIFEST}" "${reconcile_status}" "${reporting_status}" "${backup_status}" "${log_mgmt_status}" "${PRE_SHUTDOWN_HEALTH}" "${POST_SHUTDOWN_HEALTH}" <<'PY'
import json, sys, time
from pathlib import Path
path, reconcile, reporting, backup, log_mgmt, pre_health, post_health = sys.argv[1:8]
def read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
post = read(post_health)
payload = {
    "ts_ns": time.time_ns(),
    "reconcile_status": int(reconcile),
    "reporting_status": int(reporting),
    "backup_status": int(backup),
    "log_management_status": int(log_mgmt),
    "shutdown_complete": True,
    "positions_snapshot": f"void-systems/research/data/eod/positions_{time.strftime('%Y%m%d')}.json",
    "pnl_snapshot": f"void-systems/research/data/eod/pnl_{time.strftime('%Y%m%d')}.json",
    "pre_shutdown_health": pre_health,
    "post_shutdown_health": post_health,
    "engine_offline_expected": True,
    "engine_offline_observed": bool(post.get("engine_offline_observed")),
}
Path(path).parent.mkdir(parents=True, exist_ok=True)
Path(path).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
PY

if [[ "${TEST_MODE}" != "true" && "${CLEAR_EOD_KILL_FLAG}" == "true" ]]; then
  rm -f runtime/kill_switch.flag
fi

if [[ "${TEST_MODE}" != "true" ]]; then
  notify_event "INFO" "EOD shutdown complete"
fi
elog "EOD complete"
