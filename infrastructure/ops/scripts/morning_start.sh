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
PID_FILE="$(trading_pid_file)"
SUPERVISOR_LOG="${VOID_SYSTEMS_SUPERVISOR_LOG:-logs/supervisor.log}"
MANIFEST_PATH="${VOID_SYSTEMS_SESSION_MANIFEST:-runtime/session_manifest.json}"
RUN_TESTS="${VOID_SYSTEMS_MORNING_RUN_TESTS:-true}"
EXPECT_DAEMON="${VOID_SYSTEMS_EXPECT_DAEMON:-}"
if [[ -z "${EXPECT_DAEMON}" ]]; then
  if [[ "${MODE}" == "live" || "${VOID_SYSTEMS_USE_LIVE_FEED:-false}" == "true" ]]; then
    EXPECT_DAEMON=true
  else
    EXPECT_DAEMON=false
  fi
fi

read -r -a EXTRA_ARGS <<< "${VOID_SYSTEMS_START_ARGS:-}"

mkdir -p logs runtime "$(dirname "${MANIFEST_PATH}")"
require_file "${CONFIG_PATH}"

if [[ -f "runtime/kill_switch.flag" ]]; then
  log_info "startup blocked: runtime/kill_switch.flag is present"
  notify_event "CRITICAL" "morning startup blocked by kill switch flag"
  exit 6
fi

if [[ -f "${PID_FILE}" ]] && pid_is_alive "$(cat "${PID_FILE}")"; then
  log_info "trading process already running with pid $(cat "${PID_FILE}")"
  exit 0
fi

log_info "building trading binaries"
cmake -S . -B "${BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
cmake --build "${BUILD_DIR}" -j2

if [[ "${RUN_TESTS}" == "true" && -x "${BUILD_DIR}/prod_core_tests" ]]; then
  log_info "running morning smoke tests"
  "${BUILD_DIR}/prod_core_tests"
fi

if [[ "${MODE}" == "live" ]]; then
  log_info "running live startup validator"
  VOID_SYSTEMS_BUILD_DIR="${BUILD_DIR}" VOID_SYSTEMS_CONFIG="${CONFIG_PATH}" void-systems/infrastructure/ops/scripts/pre_live_check.sh
fi

log_info "starting trading_firm mode=${MODE} health_port=${HEALTH_PORT}"
nohup "${BUILD_DIR}/trading_firm" \
  --mode="${MODE}" \
  --config="${CONFIG_PATH}" \
  --health-port="${HEALTH_PORT}" \
  "${EXTRA_ARGS[@]}" >> "${SUPERVISOR_LOG}" 2>&1 &
pid=$!
printf '%s\n' "${pid}" > "${PID_FILE}"

if [[ "${EXPECT_DAEMON}" != "true" ]]; then
  set +e
  wait "${pid}"
  rc=$?
  set -e
  rm -f "${PID_FILE}"
  "${PYTHON_BIN}" - "${MANIFEST_PATH}" "${pid}" "${MODE}" "${CONFIG_PATH}" "${HEALTH_PORT}" "${BUILD_DIR}" "${rc}" <<'PY'
import json
import sys
import time
from pathlib import Path

path, pid, mode, config, health_port, build_dir, rc = sys.argv[1:8]
manifest = {
    "ts_ns": time.time_ns(),
    "pid": int(pid),
    "mode": mode,
    "config": config,
    "health_url": f"http://127.0.0.1:{health_port}/healthz",
    "metrics_url": f"http://127.0.0.1:{health_port}/metrics",
    "build_dir": build_dir,
    "status": "completed",
    "exit_code": int(rc),
}
Path(path).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
PY
  if [[ "${rc}" -eq 0 ]]; then
    notify_event "INFO" "morning one-shot paper run complete"
    log_info "one-shot paper startup run complete"
  else
    notify_event "CRITICAL" "morning one-shot paper run failed rc=${rc}"
  fi
  exit "${rc}"
fi

health_url="http://127.0.0.1:${HEALTH_PORT}/healthz"
ready=false
for _ in $(seq 1 60); do
  if ! pid_is_alive "${pid}"; then
    log_info "trading process exited during startup"
    tail -n 80 "${SUPERVISOR_LOG}" >&2 || true
    notify_event "CRITICAL" "trading process exited during morning startup"
    exit 7
  fi
  if curl -fsS --max-time 2 "${health_url}" >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done

if [[ "${ready}" != "true" ]]; then
  log_info "health endpoint did not become ready: ${health_url}"
  kill -TERM "${pid}" >/dev/null 2>&1 || true
  notify_event "CRITICAL" "morning startup failed health readiness"
  exit 8
fi

"${PYTHON_BIN}" - "${MANIFEST_PATH}" "${pid}" "${MODE}" "${CONFIG_PATH}" "${HEALTH_PORT}" "${BUILD_DIR}" <<'PY'
import json
import sys
import time
from pathlib import Path

path, pid, mode, config, health_port, build_dir = sys.argv[1:7]
manifest = {
    "ts_ns": time.time_ns(),
    "pid": int(pid),
    "mode": mode,
    "config": config,
    "health_url": f"http://127.0.0.1:{health_port}/healthz",
    "metrics_url": f"http://127.0.0.1:{health_port}/metrics",
    "build_dir": build_dir,
}
Path(path).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
PY

notify_event "INFO" "morning startup complete mode=${MODE} pid=${pid}"
log_info "startup complete pid=${pid} health=${health_url}"
