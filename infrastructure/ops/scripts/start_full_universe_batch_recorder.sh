#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

PID_FILE="${VOID_SYSTEMS_FULL_UNIVERSE_RECORDER_PID:-runtime/full_universe_batch_recorder.pid}"
LOG_FILE="${VOID_SYSTEMS_FULL_UNIVERSE_RECORDER_LOG:-logs/full_universe_batch_recorder_daemon.log}"
LAUNCH_FILE="${VOID_SYSTEMS_FULL_UNIVERSE_RECORDER_LAUNCH:-runtime/full_universe_batch_recorder_launch.json}"
WAIT_FOR_MARKET=false
ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --wait-for-market-open)
      WAIT_FOR_MARKET=true
      shift
      ;;
    *)
      ARGS+=("$1")
      shift
      ;;
  esac
done

if [[ ${#ARGS[@]} -eq 0 ]]; then
  ARGS=(--scope=all --duration-sec="${VOID_SYSTEMS_FULL_UNIVERSE_BATCH_DURATION_SEC:-45}")
fi

mkdir -p runtime logs

if [[ -f "${PID_FILE}" ]]; then
  existing_pid="$(cat "${PID_FILE}" 2>/dev/null || true)"
  if pid_is_alive "${existing_pid}"; then
    echo "full_universe_batch_recorder already running pid=${existing_pid}"
    exit 0
  fi
fi

WAIT_SECONDS=0
if [[ "${WAIT_FOR_MARKET}" == "true" ]]; then
  WAIT_SECONDS="$("${PYTHON_BIN}" - "${VOID_SYSTEMS_FULL_UNIVERSE_START_HHMM:-09:16}" <<'PY'
import sys
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
ist = ZoneInfo("Asia/Kolkata")
now = datetime.now(ist)
hh, mm = [int(part) for part in sys.argv[1].split(":", 1)]
target = datetime.combine(now.date(), time(hh, mm), tzinfo=ist)
if now >= target:
    print(0)
else:
    print(max(0, int((target - now).total_seconds())))
PY
)"
fi

"${PYTHON_BIN}" - "${LAUNCH_FILE}" "${LOG_FILE}" "${PID_FILE}" "${WAIT_SECONDS}" "${ARGS[@]}" <<'PY'
import json
import os
import subprocess
import sys
import time
from pathlib import Path

launch_path = Path(sys.argv[1])
log_file = sys.argv[2]
pid_file = sys.argv[3]
wait_seconds = int(sys.argv[4])
args = sys.argv[5:]
launch_path.parent.mkdir(parents=True, exist_ok=True)
Path(log_file).parent.mkdir(parents=True, exist_ok=True)
launch_path.write_text(json.dumps({
    "ts_ns": time.time_ns(),
    "log_file": log_file,
    "pid_file": pid_file,
    "wait_seconds": wait_seconds,
    "args": args,
}, indent=2) + "\n", encoding="utf-8")

script = r'''
set -euo pipefail
WAIT_SECONDS="$1"
shift
  if [[ "${WAIT_SECONDS}" -gt 0 ]]; then
    echo "waiting ${WAIT_SECONDS}s for market open before full-universe recorder start"
    sleep "${WAIT_SECONDS}"
  fi
  exec void-systems/infrastructure/ops/scripts/full_universe_batch_recorder.sh "$@"
'''
log = open(log_file, "a", encoding="utf-8")
process = subprocess.Popen(
    ["bash", "-c", script, "_", str(wait_seconds), *args],
    cwd=os.getcwd(),
    stdout=log,
    stderr=subprocess.STDOUT,
    start_new_session=True,
    close_fds=True,
)
Path(pid_file).write_text(str(process.pid) + "\n", encoding="utf-8")
print(f"full_universe_batch_recorder_started pid={process.pid} wait_seconds={wait_seconds} log={log_file}")
PY
