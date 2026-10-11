#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

SESSION_DATE="${VOID_SYSTEMS_SESSION_DATE:-$(TZ=Asia/Kolkata date +%Y%m%d)}"
REPORT_DIR="${VOID_SYSTEMS_FULL_STACK_REPORT_DIR:-research/data/analytics/session_tests/${SESSION_DATE}}"
MANIFEST="${VOID_SYSTEMS_FULL_STACK_MANIFEST:-runtime/full_stack_paper_session.json}"
EOD_REPORT="${REPORT_DIR}/full_stack_eod_${SESSION_DATE}.md"

detect_eod_pid_file() {
  "${PYTHON_BIN}" - "$1" <<'PY'
import json
import sys
from pathlib import Path

manifest_path = Path(sys.argv[1])
try:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
except Exception:
    manifest = {}

if (
    manifest.get("supervisor_pid")
    or manifest.get("active_strategy") == "stat_arb_all"
    or str(manifest_path).endswith("stat_arb_paper_session.json")
):
    print("runtime/stat_arb_paper_session.pid")
else:
    print("runtime/trading_firm.pid")
PY
}

EOD_PID_FILE="${VOID_SYSTEMS_PID_FILE:-$(detect_eod_pid_file "${MANIFEST}")}"

mkdir -p "${REPORT_DIR}"

stop_pid_file() {
  local label="$1"
  local pid_file="$2"
  if [[ ! -f "${pid_file}" ]]; then
    return 0
  fi
  local pid
  pid="$(cat "${pid_file}")"
  if pid_is_alive "${pid}"; then
    log_info "stopping ${label} pid=${pid}"
    kill -TERM "${pid}" >/dev/null 2>&1 || true
    for _ in $(seq 1 10); do
      pid_is_alive "${pid}" || break
      sleep 1
    done
    if pid_is_alive "${pid}"; then
      kill -KILL "${pid}" >/dev/null 2>&1 || true
    fi
  fi
  rm -f "${pid_file}"
}

log_info "capturing final full-stack status before EOD shutdown"
set +e
infrastructure/ops/scripts/full_stack_paper_status.sh
status_rc=$?
set -e

stop_pid_file "agent orchestrator" "runtime/full_stack_agents.pid"

log_info "running canonical EOD shutdown"
set +e
VOID_SYSTEMS_EOD_DIR="${REPORT_DIR}" VOID_SYSTEMS_PID_FILE="${EOD_PID_FILE}" infrastructure/ops/scripts/eod_shutdown.sh
eod_rc=$?
set -e

stop_pid_file "paper engine" "${EOD_PID_FILE}"
SESSION_ENDED_EPOCH="$(date +%s)"

PAPER_CONFIG="$("${PYTHON_BIN}" - "${MANIFEST}" <<'PY'
import json
import sys
from pathlib import Path
try:
    print(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["config"])
except (OSError, ValueError, KeyError):
    pass
PY
)"
pnl_attribution_rc=2
if [[ -n "${PAPER_CONFIG}" && -f "${PAPER_CONFIG}" ]]; then
  set +e
  "${PYTHON_BIN}" infrastructure/ops/scripts/paper_pnl_reconcile.py \
    --config "${PAPER_CONFIG}" --eod-dir "${REPORT_DIR}" \
    > "${REPORT_DIR}/independent_daily_pnl.out" 2>&1
  pnl_attribution_rc=$?
  set -e
else
  printf '{"status":"incomplete","error":"paper_session_config_missing"}\n' > "${REPORT_DIR}/independent_daily_pnl.out"
fi
log_info "independent daily P&L attribution rc=${pnl_attribution_rc}"

ANALYTICS_EOD="research/data/analytics/eod/eod_${SESSION_DATE}.json"
SESSION_EOD="${REPORT_DIR}/eod_${SESSION_DATE}.json"
if [[ -s "${ANALYTICS_EOD}" ]]; then
  cp "${ANALYTICS_EOD}" "${SESSION_EOD}"
fi

stop_pid_file "latency monitor" "runtime/full_stack_latency_monitor.pid"
stop_pid_file "service healthcheck" "runtime/full_stack_healthcheck.pid"

status_effective_rc="$(
"${PYTHON_BIN}" - "${REPORT_DIR}" "${SESSION_DATE}" "${status_rc}" <<'PY'
import json
import sys
from pathlib import Path

report_dir = Path(sys.argv[1])
session_date = sys.argv[2]
status_rc = int(sys.argv[3])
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

def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

post = read_json(report_dir / f"post_shutdown_health_{session_date}.json")
statuses = sorted(report_dir.glob("status_*.json"))
status = read_json(statuses[-1]) if statuses else {}
failed = {key for key, ok in status.get("checks", {}).items() if not ok}

if (
    status_rc != 0
    and post.get("expected_engine_offline") is True
    and post.get("engine_offline_observed") is True
    and failed
    and failed.issubset(expected_offline_failures)
):
    print(0)
else:
    print(status_rc)
PY
)"

"${PYTHON_BIN}" - "${EOD_REPORT}" "${REPORT_DIR}" "${MANIFEST}" "${status_rc}" "${status_effective_rc}" "${eod_rc}" "${pnl_attribution_rc}" <<'PY'
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

report_path = Path(sys.argv[1])
report_dir = Path(sys.argv[2])
manifest_path = Path(sys.argv[3])
status_rc = int(sys.argv[4])
status_effective_rc = int(sys.argv[5])
eod_rc = int(sys.argv[6])
pnl_attribution_rc = int(sys.argv[7])

def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

def latest_status() -> dict:
    files = sorted(report_dir.glob("status_*.json"))
    return read_json(files[-1]) if files else {}

def text(path: Path, limit: int = 4000) -> str:
    try:
        data = path.read_text(encoding="utf-8", errors="ignore")
        return data[-limit:]
    except Exception:
        return ""

manifest = read_json(manifest_path)
status = latest_status()
checks = status.get("checks", {})
summary = status.get("summary", {})
failed = [k for k, ok in checks.items() if not ok]
latency_regression = text(report_dir / "latency_regression.out", 2000)
prod_tests = text(report_dir / "prod_core_tests.out", 1000)
python_tests = text(report_dir / "python_agent_tests.out", 1000)

lines = [
    f"# Full-Stack Paper Session EOD - {manifest.get('session_date', 'unknown')}",
    "",
    f"Generated: {datetime.now(timezone.utc).isoformat()}",
    "",
    "## Verdict",
    "",
    f"- Status check exit code: {status_rc}",
    f"- Status effective exit code: {status_effective_rc}",
    f"- EOD shutdown exit code: {eod_rc}",
    f"- Independent daily P&L exit code: {pnl_attribution_rc}",
    f"- Failed checks: {', '.join(failed) if failed else 'none'}",
    f"- Status normalization: {'expected post-shutdown offline state' if status_effective_rc != status_rc else 'none'}",
    "",
    "## Layer Summary",
    "",
]
for key, value in checks.items():
    lines.append(f"- {'PASS' if value else 'FAIL'} {key}")
lines.extend([
    "",
    "## Trading Metrics",
    "",
])
for key, value in summary.items():
    lines.append(f"- {key}: {value}")
lines.extend([
    "",
    "## Build And Test Evidence",
    "",
    "```text",
    prod_tests.strip(),
    latency_regression.strip(),
    python_tests.strip(),
    "```",
    "",
    "## Files",
    "",
    f"- Manifest: {manifest_path}",
    f"- Report directory: {report_dir}",
    f"- Independent daily P&L output: {report_dir / 'independent_daily_pnl.out'}",
    f"- Latest status snapshot: {sorted(report_dir.glob('status_*.json'))[-1] if list(report_dir.glob('status_*.json')) else 'none'}",
])
report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(report_path)
PY

mapfile -t pack_inputs < <("${PYTHON_BIN}" - "${MANIFEST}" <<'PY'
import json
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
config = json.loads(Path(manifest["config"]).read_text(encoding="utf-8"))
print(manifest.get("session_started_epoch") or manifest["ts_ns"] // 1_000_000_000)
print(config.get("log_dir") or "logs")
print(config.get("metrics_path") or "logs/metrics.csv")
print(config.get("market_data_recording_dir") or "-")
print(manifest["session_date"])
PY
)
session_started="${pack_inputs[0]:-0}"
session_log_dir="${pack_inputs[1]:-logs}"
session_metrics="${pack_inputs[2]:-logs/metrics.csv}"
session_ticks="${pack_inputs[3]:--}"
pack_date="${pack_inputs[4]:-}"
pack_rc=0
if [[ -z "${pack_date}" || "${pack_date}" != "${SESSION_DATE}" ]]; then
  log_info "evidence pack blocked: session manifest date '${pack_date:-unreadable}' differs from EOD date '${SESSION_DATE}'"
  pack_rc=12
else
  if [[ "${session_ticks}" != "-" ]]; then
    set +e
    "${PYTHON_BIN}" -m data.research.data_quality_gate --date "${pack_date}" --tick-root "${session_ticks}" \
      > "${REPORT_DIR}/data_quality.out" 2>&1
    set -e
  fi
  "${PYTHON_BIN}" infrastructure/ops/scripts/session_evidence_pack.py \
    --session-id "full_stack_${pack_date}_${session_started}" \
    --session-start "${session_started}" --session-end "${SESSION_ENDED_EPOCH}" \
    --session-manifest "${MANIFEST}" --metrics "${session_metrics}" \
    --dq "research/data/analytics/research/data_quality_${pack_date}.json" \
    --reconciliation "intelligence/agents/reports/reconciliation_${pack_date}.json" \
    --clock "${REPORT_DIR}/clock_sync.json" --build-provenance "${REPORT_DIR}/build_provenance.json" \
    --log "${session_log_dir}/system.log" --log "${session_log_dir}/trades.log" --scope-jsonl-logs \
    > "${REPORT_DIR}/evidence_pack.out" 2>&1 || pack_rc=$?
fi

set +e
VOID_SYSTEMS_FULL_STACK_REPORT_DIR="${REPORT_DIR}" \
  VOID_SYSTEMS_TODAY_TEST_RESULTS="${REPORT_DIR}/today_remaining_tests.jsonl" \
  VOID_SYSTEMS_TODAY_TEST_SUMMARY="${REPORT_DIR}/today_remaining_tests_summary.json" \
  infrastructure/ops/scripts/today_remaining_tests.sh --eod | tee "${REPORT_DIR}/today_remaining_tests_eod.out"
today_tests_rc=$?
set -e

set +e
"${PYTHON_BIN}" infrastructure/ops/scripts/openclaw_bridge.py hermes-report | tee "${REPORT_DIR}/hermes_openclaw_eod_report.out"
hermes_report_rc=$?
set -e

set +e
"${PYTHON_BIN}" infrastructure/ops/scripts/openclaw_bridge.py review \
  --title "Full-stack paper EOD ${SESSION_DATE}" \
  --body "Scheduled full-stack paper EOD completed. Trading report: ${EOD_REPORT}. Today tests: ${REPORT_DIR}/today_remaining_tests_summary.json. Hermes/OpenClaw report output: ${REPORT_DIR}/hermes_openclaw_eod_report.out." \
  --source "full_stack_paper_eod" \
  --decision "OBSERVATION" \
  --tags paper eod reconciliation hermes openclaw | tee "${REPORT_DIR}/openclaw_eod_review_note.out"
openclaw_review_rc=$?
set -e

if [[ "${status_effective_rc}" -ne 0 || "${eod_rc}" -ne 0 || "${pnl_attribution_rc}" -ne 0 || "${pack_rc}" -ne 0 || "${today_tests_rc}" -ne 0 || "${hermes_report_rc}" -ne 0 || "${openclaw_review_rc}" -ne 0 ]]; then
  log_info "full-stack EOD completed with warnings status_rc=${status_rc} status_effective_rc=${status_effective_rc} eod_rc=${eod_rc} pnl_attribution_rc=${pnl_attribution_rc} pack_rc=${pack_rc} today_tests_rc=${today_tests_rc} hermes_report_rc=${hermes_report_rc} openclaw_review_rc=${openclaw_review_rc}"
  exit 12
fi

log_info "full-stack EOD complete report=${EOD_REPORT}"
