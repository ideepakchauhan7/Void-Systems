#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

PID_FILE="${VOID_SYSTEMS_FULL_UNIVERSE_RECORDER_PID:-runtime/full_universe_batch_recorder.pid}"
LOG_FILE="${VOID_SYSTEMS_FULL_UNIVERSE_RECORDER_LOG:-logs/full_universe_batch_recorder_daemon.log}"
SIGNAL_FILE="${VOID_SYSTEMS_FULL_UNIVERSE_RECORDER_SIGNAL:-intelligence/agents/signals/full_universe_batch_recorder.json}"
SYSTEMD_UNIT="${VOID_SYSTEMS_FULL_UNIVERSE_RECORDER_UNIT:-void-systems-full-universe-recorder.service}"

PID=""
if [[ -f "${PID_FILE}" ]]; then
  PID="$(cat "${PID_FILE}" 2>/dev/null || true)"
fi

UNIT_STATE=""
if command -v systemctl >/dev/null 2>&1; then
  UNIT_STATE="$(systemctl --user is-active "${SYSTEMD_UNIT}" 2>/dev/null || true)"
  if [[ -n "${UNIT_STATE}" ]]; then
    echo "systemd_unit=${SYSTEMD_UNIT} state=${UNIT_STATE}"
  fi
fi

if pid_is_alive "${PID}"; then
  echo "pid_file_process=running pid=${PID}"
elif [[ "${UNIT_STATE}" != "active" ]]; then
  echo "pid_file_process=stopped pid=${PID:-missing}"
fi

if [[ -f "${SIGNAL_FILE}" ]]; then
  "${PYTHON_BIN}" - "${SIGNAL_FILE}" <<'PY'
import json
import sys
from pathlib import Path
p = Path(sys.argv[1])
j = json.loads(p.read_text(encoding="utf-8"))
summary = j.get("summary", {})
print("signal_file=" + str(p))
print("scope=" + str(j.get("scope", "")))
print("dry_run=" + str(j.get("dry_run", "")))
print("batches_processed=" + str(summary.get("batches_processed", 0)))
print("status_counts=" + json.dumps(summary.get("status_counts", {}), sort_keys=True))
print("total_lines=" + str(summary.get("total_lines", 0)))
print("total_unique_symbol_observations=" + str(summary.get("total_unique_symbol_observations", 0)))
results = j.get("results", [])
if results:
    last = results[-1]
    print("last_batch=" + str(last.get("batch_index", "")))
    print("last_status=" + str(last.get("status", "")))
    print("last_reason=" + str(last.get("reason", "")))
    print("last_ticks_path=" + str(last.get("ticks_path", "")))
PY
else
  echo "signal_file=missing path=${SIGNAL_FILE}"
fi

"${PYTHON_BIN}" - <<'PY'
import json
from pathlib import Path

root = Path("runtime/full_universe_batch_recorder")
manifests = sorted(root.glob("*/manifest.jsonl"), key=lambda p: p.stat().st_mtime if p.exists() else 0)
if not manifests:
    print("live_manifest=missing")
    raise SystemExit(0)

path = manifests[-1]
rows = []
for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
    line = line.strip()
    if not line:
        continue
    try:
        rows.append(json.loads(line))
    except json.JSONDecodeError:
        continue

print("live_manifest=" + str(path))
print("live_batches_processed=" + str(len(rows)))
status_counts = {}
total_lines = 0
total_unique = 0
for row in rows:
    status = str(row.get("status", "UNKNOWN"))
    status_counts[status] = status_counts.get(status, 0) + 1
    total_lines += int(row.get("lines") or 0)
    total_unique += int(row.get("unique_symbols") or 0)
print("live_status_counts=" + json.dumps(status_counts, sort_keys=True))
print("live_total_lines=" + str(total_lines))
print("live_total_unique_symbol_observations=" + str(total_unique))
if rows:
    last = rows[-1]
    print("live_last_batch=" + str(last.get("batch_index", "")))
    print("live_last_status=" + str(last.get("status", "")))
    print("live_last_reason=" + str(last.get("reason", "")))
    print("live_last_ticks_path=" + str(last.get("ticks_path", "")))
PY

if [[ -f "${LOG_FILE}" ]]; then
  echo "log_file=${LOG_FILE}"
  tail -n 20 "${LOG_FILE}" || true
else
  echo "log_file=missing path=${LOG_FILE}"
fi
