#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

PID_FILE="${VOID_SYSTEMS_AGENT_ORCHESTRATOR_PID:-runtime/full_stack_agents.pid}"
LOG_FILE="${VOID_SYSTEMS_AGENT_SUPERVISOR_LOG:-logs/full_stack_agents.log}"
LAUNCH_FILE="${VOID_SYSTEMS_AGENT_ORCHESTRATOR_LAUNCH:-runtime/agent_orchestrator_launch.json}"
MODE="${VOID_SYSTEMS_MODE:-paper}"
ARGS=("$@")

mkdir -p runtime logs

if [[ -f "${PID_FILE}" ]]; then
  existing_pid="$(cat "${PID_FILE}" 2>/dev/null || true)"
  if pid_is_alive "${existing_pid}"; then
    echo "agent_orchestrator already running pid=${existing_pid}"
    exit 0
  fi
fi

"${PYTHON_BIN}" - "${LAUNCH_FILE}" "${LOG_FILE}" "${PID_FILE}" "${MODE}" "${ARGS[@]}" <<'PY'
import json
import os
import subprocess
import sys
import time
from pathlib import Path

launch_path = Path(sys.argv[1])
log_file = sys.argv[2]
pid_file = sys.argv[3]
mode = sys.argv[4]
args = sys.argv[5:]
launch_path.parent.mkdir(parents=True, exist_ok=True)
Path(log_file).parent.mkdir(parents=True, exist_ok=True)
launch_path.write_text(json.dumps({
    "ts_ns": time.time_ns(),
    "log_file": log_file,
    "pid_file": pid_file,
    "mode": mode,
    "args": args,
}, indent=2) + "\n", encoding="utf-8")

env = os.environ.copy()
env.setdefault("INTERNAL_API_URL", "http://127.0.0.1:18081")
env.setdefault("VOID_SYSTEMS_MODE", mode)
process = subprocess.Popen(
    [sys.executable, "void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py", f"--mode={mode}", *args],
    cwd=os.getcwd(),
    env=env,
    stdout=open(log_file, "a", encoding="utf-8"),
    stderr=subprocess.STDOUT,
    start_new_session=True,
    close_fds=True,
)
Path(pid_file).write_text(str(process.pid) + "\n", encoding="utf-8")
print(f"agent_orchestrator_started pid={process.pid} log={log_file}")
PY
