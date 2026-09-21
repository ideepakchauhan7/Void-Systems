#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
cd "${REPO_ROOT}"

# Make `agents`, `data` and `ops` importable. The venv has no .pth for this (see
# void_systems_paths.pth, which was never installed), so without it every script
# below fails on `import agents`.
export PYTHONPATH="${REPO_ROOT}/intelligence:${REPO_ROOT}/research:${REPO_ROOT}/infrastructure${PYTHONPATH:+:${PYTHONPATH}}"

source infrastructure/ops/scripts/common.sh
load_dotenv

INTERVAL_SEC="${VOID_SYSTEMS_HEALTHCHECK_INTERVAL_SEC:-60}"
STATE_PATH="${VOID_SYSTEMS_HEALTHCHECK_STATE:-runtime/healthcheck_state.json}"
ONCE=false
if [[ "${1:-}" == "--once" ]]; then
  ONCE=true
fi

mkdir -p "$(dirname "${STATE_PATH}")"

build_services_json() {
  python3 - "${VOID_SYSTEMS_HEALTH_PORT:-8080}" "${VOID_SYSTEMS_HEALTH_URLS:-}" <<'PY'
import json
import sys

port = sys.argv[1]
raw = sys.argv[2]
if raw:
    services = {}
    for item in raw.split(","):
        if not item:
            continue
        if "=" in item:
            name, url = item.split("=", 1)
            services[name.strip()] = url.strip()
else:
    services = {
        "trading": f"http://127.0.0.1:{port}/healthz",
        "metrics": f"http://127.0.0.1:{port}/metrics",
        "prometheus": "http://127.0.0.1:9090/-/ready",
        "grafana": "http://127.0.0.1:3000/api/health",
    }
print(json.dumps(services))
PY
}

run_once() {
  local services_json
  services_json="$(build_services_json)"
  python3 - "${services_json}" "${STATE_PATH}" <<'PY'
import json
import subprocess
import sys
import time
from pathlib import Path

services = json.loads(sys.argv[1])
state_path = Path(sys.argv[2])
previous = {}
if state_path.exists():
    try:
        previous = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        previous = {}

next_state = {"ts_ns": time.time_ns(), "services": {}}
events = []
overall_ok = True

for name, url in services.items():
    start = time.time()
    ok = False
    status = "unreachable"
    try:
        completed = subprocess.run(
            ["curl", "-fsS", "--max-time", "3", url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        ok = completed.returncode == 0
        status = "ok" if ok else f"curl_rc_{completed.returncode}"
    except FileNotFoundError:
        status = "curl_missing"
    latency_ms = int((time.time() - start) * 1000)
    previous_ok = previous.get("services", {}).get(name, {}).get("ok")
    if previous_ok is True and not ok:
        events.append(("CRITICAL", f"{name} healthcheck failed: {status} {url}"))
    elif previous_ok is False and ok:
        events.append(("INFO", f"{name} healthcheck recovered"))
    elif previous_ok is None and not ok:
        events.append(("WARN", f"{name} healthcheck unavailable: {status} {url}"))
    if not ok:
        overall_ok = False
    next_state["services"][name] = {
        "ok": ok,
        "status": status,
        "url": url,
        "latency_ms": latency_ms,
    }

state_path.write_text(json.dumps(next_state, indent=2) + "\n", encoding="utf-8")
for severity, message in events:
    print(json.dumps({"severity": severity, "message": message}))
sys.exit(0 if overall_ok else 12)
PY
}

while true; do
  alerts_file="$(mktemp runtime/healthcheck_alerts.XXXXXX)"
  set +e
  run_once > "${alerts_file}"
  rc=$?
  set -e
  if [[ -s "${alerts_file}" ]]; then
    while IFS= read -r line; do
      severity="$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["severity"])' <<< "${line}")"
      message="$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["message"])' <<< "${line}")"
      infrastructure/ops/monitoring/alerts/send_alert.sh "${severity}" "${message}" "healthcheck" || true
    done < "${alerts_file}"
  fi
  rm -f "${alerts_file}"
  if [[ "${ONCE}" == "true" ]]; then
    exit "${rc}"
  fi
  sleep "${INTERVAL_SEC}"
done
