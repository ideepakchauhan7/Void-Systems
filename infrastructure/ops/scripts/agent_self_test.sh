#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3. The embedded
# script below already launches each agent via sys.executable rather than
# a hardcoded "python3" -- once THIS invocation runs under the venv,
# sys.executable correctly propagates it to every subprocess it spawns,
# so only this outer invocation needs the explicit path.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
REPORT_PATH="${VOID_SYSTEMS_AGENT_SELF_TEST_REPORT:-agents/logs/agent_self_test.json}"
BASE_URL="${INTERNAL_API_URL:-http://127.0.0.1:${HEALTH_PORT}}"

mkdir -p "$(dirname "${REPORT_PATH}")"

"${PYTHON_BIN}" - "${REPORT_PATH}" "${BASE_URL}" <<'PY'
import json
import os
import subprocess
import sys
import time
from pathlib import Path

report_path = Path(sys.argv[1])
base_url = sys.argv[2]
repo = Path.cwd()
agents = sorted((repo / "agents").glob("layer*_*/**/*_agent.py"))
orchestrator = repo / "void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py"

results = []
started = time.time_ns()
env = os.environ.copy()
env["AGENT_TEST_MODE"] = "true"
env["INTERNAL_API_URL"] = base_url

for path in agents:
    rel = str(path.relative_to(repo))
    t0 = time.time()
    completed = subprocess.run(
        [sys.executable, rel, "--test"],
        cwd=repo,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    results.append({
        "agent_file": rel,
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "elapsed_ms": int((time.time() - t0) * 1000),
        "stdout_tail": completed.stdout[-1000:],
        "stderr_tail": completed.stderr[-1000:],
    })

t0 = time.time()
completed = subprocess.run(
    [sys.executable, str(orchestrator.relative_to(repo)), "--mode=paper", "--test"],
    cwd=repo,
    env=env,
    text=True,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    timeout=30,
    check=False,
)
results.append({
    "agent_file": str(orchestrator.relative_to(repo)),
    "ok": completed.returncode == 0,
    "returncode": completed.returncode,
    "elapsed_ms": int((time.time() - t0) * 1000),
    "stdout_tail": completed.stdout[-1000:],
    "stderr_tail": completed.stderr[-1000:],
})

failed = [item for item in results if not item["ok"]]
report = {
    "ts_ns": time.time_ns(),
    "started_ns": started,
    "base_url": base_url,
    "total": len(results),
    "passed": len(results) - len(failed),
    "failed": len(failed),
    "results": results,
}
report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps({k: report[k] for k in ("total", "passed", "failed")}, indent=2))
if failed:
    for item in failed:
        print(f"FAILED {item['agent_file']} rc={item['returncode']}", file=sys.stderr)
    raise SystemExit(10)
PY
