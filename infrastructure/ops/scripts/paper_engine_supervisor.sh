#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
MODE="${VOID_SYSTEMS_MODE:-paper}"
BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
END_AT="${VOID_SYSTEMS_PAPER_SUPERVISOR_END_AT:-15:45}"
PID_FILE="$(trading_pid_file)"
SUPERVISOR_PID_FILE="${VOID_SYSTEMS_TRADING_SUPERVISOR_PID:-runtime/trading_firm_supervisor.pid}"
SUPERVISOR_LOG="${VOID_SYSTEMS_SUPERVISOR_LOG:-logs/full_stack_paper_supervisor.log}"
MANIFEST_PATH="${VOID_SYSTEMS_SESSION_MANIFEST:-runtime/full_stack_engine_session.json}"
RESTART_DELAY_SEC="${VOID_SYSTEMS_PAPER_RESTART_DELAY_SEC:-5}"

mkdir -p logs runtime "$(dirname "${MANIFEST_PATH}")"
require_file "${CONFIG_PATH}"
require_file "${BUILD_DIR}/trading_firm"

printf '%s\n' "$$" > "${SUPERVISOR_PID_FILE}"

today_ist="$(TZ=Asia/Kolkata date +%F)"
end_epoch="$(TZ=Asia/Kolkata date -d "${today_ist} ${END_AT}:00" +%s)"

child_pid=""
shutdown_requested=false
request_shutdown() {
  shutdown_requested=true
  if [[ -n "${child_pid}" ]] && pid_is_alive "${child_pid}"; then
    kill -TERM "${child_pid}" >/dev/null 2>&1 || true
  fi
}
cleanup() {
  rm -f "${SUPERVISOR_PID_FILE}"
}
trap request_shutdown INT TERM
trap cleanup EXIT

write_manifest() {
  local pid="$1"
  "${PYTHON_BIN}" - "${MANIFEST_PATH}" "${pid}" "${MODE}" "${CONFIG_PATH}" "${HEALTH_PORT}" "${BUILD_DIR}" <<'PY'
import json
import sys
import time
from pathlib import Path

path, pid, mode, config, health_port, build_dir = sys.argv[1:7]
Path(path).write_text(json.dumps({
    "ts_ns": time.time_ns(),
    "pid": int(pid),
    "mode": mode,
    "config": config,
    "health_url": f"http://127.0.0.1:{health_port}/healthz",
    "metrics_url": f"http://127.0.0.1:{health_port}/metrics",
    "build_dir": build_dir,
    "supervised": True,
}, indent=2) + "\n", encoding="utf-8")
PY
}

log_supervisor() {
  printf '%s %s\n' "$(TZ=Asia/Kolkata date +%FT%T%z)" "$*" >> "${SUPERVISOR_LOG}"
}

log_supervisor "supervisor_start end_at=${END_AT} end_epoch=${end_epoch} health_port=${HEALTH_PORT}"

while true; do
  now_epoch="$(date +%s)"
  if [[ "${shutdown_requested}" == "true" ]]; then
    log_supervisor "supervisor_end reason=shutdown_requested"
    break
  fi
  if (( now_epoch >= end_epoch )); then
    log_supervisor "supervisor_end reason=session_window_complete"
    break
  fi

  if [[ -f "runtime/kill_switch.flag" ]]; then
    log_supervisor "supervisor_end reason=kill_switch_flag_present"
    break
  fi

  if [[ -f "${PID_FILE}" ]] && pid_is_alive "$(cat "${PID_FILE}")"; then
    child_pid="$(cat "${PID_FILE}")"
    log_supervisor "adopting_existing_trading_firm pid=${child_pid}"
  else
    log_supervisor "starting_trading_firm remaining_sec=$((end_epoch - now_epoch))"
    VOID_SYSTEMS_MODE="${MODE}" VOID_SYSTEMS_USE_LIVE_FEED=true \
      "${BUILD_DIR}/trading_firm" \
        --mode="${MODE}" \
        --config="${CONFIG_PATH}" \
        --health-port="${HEALTH_PORT}" >> "${SUPERVISOR_LOG}" 2>&1 &
    child_pid="$!"
    printf '%s\n' "${child_pid}" > "${PID_FILE}"
    write_manifest "${child_pid}"
  fi

  health_url="http://127.0.0.1:${HEALTH_PORT}/healthz"
  for _ in $(seq 1 20); do
    if ! pid_is_alive "${child_pid}"; then
      break
    fi
    if curl -fsS --max-time 1 "${health_url}" >/dev/null 2>&1; then
      log_supervisor "trading_firm_healthy pid=${child_pid}"
      break
    fi
    sleep 1
  done

  while pid_is_alive "${child_pid}"; do
    now_epoch="$(date +%s)"
    if [[ "${shutdown_requested}" == "true" ]]; then
      kill -TERM "${child_pid}" >/dev/null 2>&1 || true
      break
    fi
    if (( now_epoch >= end_epoch )); then
      log_supervisor "stopping_trading_firm reason=session_window_complete pid=${child_pid}"
      kill -TERM "${child_pid}" >/dev/null 2>&1 || true
      break
    fi
    if [[ -f "runtime/kill_switch.flag" ]]; then
      log_supervisor "stopping_trading_firm reason=kill_switch_flag_present pid=${child_pid}"
      kill -TERM "${child_pid}" >/dev/null 2>&1 || true
      break
    fi
    sleep 1
  done

  set +e
  wait "${child_pid}" 2>/dev/null
  rc="$?"
  set -e
  rm -f "${PID_FILE}"
  log_supervisor "trading_firm_exit pid=${child_pid} rc=${rc}"
  child_pid=""

  if [[ "${shutdown_requested}" == "true" ]]; then
    log_supervisor "supervisor_end reason=shutdown_requested"
    break
  fi

  now_epoch="$(date +%s)"
  if (( now_epoch >= end_epoch )); then
    continue
  fi
  sleep "${RESTART_DELAY_SEC}"
done
