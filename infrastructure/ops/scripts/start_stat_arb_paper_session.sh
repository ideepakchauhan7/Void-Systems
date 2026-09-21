#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"
HEALTH_PORT="${VOID_SYSTEMS_STAT_ARB_HEALTH_PORT:-18120}"
DURATION_SEC="${VOID_SYSTEMS_STAT_ARB_DURATION_SEC:-7200}"
PID_FILE="${VOID_SYSTEMS_STAT_ARB_PID_FILE:-runtime/stat_arb_paper_session.pid}"
SUPERVISOR_LOG="${VOID_SYSTEMS_STAT_ARB_SUPERVISOR_LOG:-logs/stat_arb_paper_supervisor.log}"
API_URL="${VOID_SYSTEMS_STAT_ARB_SOURCE_API_URL:-http://127.0.0.1:18081}"
STRATEGY="${VOID_SYSTEMS_STAT_ARB_STRATEGY:-stat_arb_all}"

mkdir -p runtime logs

if [[ -f "runtime/kill_switch.flag" ]]; then
  log_info "stat-arb paper startup blocked: runtime/kill_switch.flag is present"
  exit 6
fi

if [[ -f "${PID_FILE}" ]]; then
  existing_pid="$(cat "${PID_FILE}" 2>/dev/null || true)"
  if pid_is_alive "${existing_pid}"; then
    echo "stat_arb_paper_session already running pid=${existing_pid}"
    exit 0
  fi
fi

if [[ ! -x "${BUILD_DIR}/trading_firm" ]]; then
  log_info "stat-arb paper startup blocked: ${BUILD_DIR}/trading_firm missing"
  exit 2
fi

manifest_json="$("${PYTHON_BIN}" void-systems/infrastructure/ops/scripts/prepare_stat_arb_paper_config.py \
  --api-url "${API_URL}" \
  --duration-sec "${DURATION_SEC}" \
  --health-port "${HEALTH_PORT}" \
  --strategy "${STRATEGY}")"

config_path="$("${PYTHON_BIN}" -c 'import json,sys; print(json.loads(sys.argv[1])["config_path"])' "${manifest_json}")"
run_dir="$("${PYTHON_BIN}" -c 'import json,sys; print(json.loads(sys.argv[1])["run_dir"])' "${manifest_json}")"

manifest_path="${run_dir}/manifest.json"

log_info "starting stat-arb paper validation health_port=${HEALTH_PORT} config=${config_path}"
pid="$("${PYTHON_BIN}" - "${SUPERVISOR_LOG}" "${BUILD_DIR}/trading_firm" "${config_path}" "${DURATION_SEC}" "${HEALTH_PORT}" "${manifest_path}" <<'PY'
import subprocess
import sys
from pathlib import Path

log_path, binary, config_path, duration_sec, health_port, manifest_path = sys.argv[1:7]
Path(log_path).parent.mkdir(parents=True, exist_ok=True)
log = open(log_path, "a", encoding="utf-8")
process = subprocess.Popen(
    [
        sys.executable,
        "void-systems/infrastructure/ops/scripts/stat_arb_paper_supervisor.py",
        "--binary",
        binary,
        "--config",
        config_path,
        "--duration-sec",
        duration_sec,
        "--health-port",
        health_port,
        "--manifest",
        manifest_path,
        "--log",
        log_path,
    ],
    stdout=log,
    stderr=subprocess.STDOUT,
    start_new_session=True,
    close_fds=True,
)
print(process.pid)
PY
)"
printf '%s\n' "${pid}" > "${PID_FILE}"

health_url="http://127.0.0.1:${HEALTH_PORT}/healthz"
ready=false
for _ in $(seq 1 30); do
  if ! pid_is_alive "${pid}"; then
    log_info "stat-arb paper process exited during startup"
    tail -n 80 "${SUPERVISOR_LOG}" >&2 || true
    exit 7
  fi
  if curl -fsS --max-time 2 "${health_url}" >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done

if [[ "${ready}" != "true" ]]; then
  log_info "stat-arb paper health endpoint did not become ready: ${health_url}"
  kill -TERM "${pid}" >/dev/null 2>&1 || true
  exit 8
fi

"${PYTHON_BIN}" - "${manifest_path}" "${pid}" "${HEALTH_PORT}" <<'PY'
import json
import sys
import time
from pathlib import Path

path = Path(sys.argv[1])
pid = int(sys.argv[2])
health_port = int(sys.argv[3])
data = json.loads(path.read_text(encoding="utf-8"))
data.update({
    "pid": pid,
    "supervisor_pid": pid,
    "health_url": f"http://127.0.0.1:{health_port}/internal/health",
    "healthz_url": f"http://127.0.0.1:{health_port}/healthz",
    "started_ns": time.time_ns(),
    "status": "RUNNING",
})
path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
Path("void-systems/intelligence/agents/signals/stat_arb_paper_session.json").write_text(
    json.dumps(data, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
PY

echo "stat_arb_paper_session_started pid=${pid} health=http://127.0.0.1:${HEALTH_PORT}/internal/health run_dir=${run_dir}"
