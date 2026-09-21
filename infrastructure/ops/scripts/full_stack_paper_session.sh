#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"
SESSION_DATE="${VOID_SYSTEMS_SESSION_DATE:-$(TZ=Asia/Kolkata date +%Y%m%d)}"
REPORT_DIR="${VOID_SYSTEMS_FULL_STACK_REPORT_DIR:-data/analytics/session_tests/${SESSION_DATE}}"
MANIFEST="${VOID_SYSTEMS_FULL_STACK_MANIFEST:-runtime/full_stack_paper_session.json}"
SUPERVISOR_LOG="${VOID_SYSTEMS_SUPERVISOR_LOG:-logs/full_stack_paper_supervisor.log}"
AGENT_LOG="${VOID_SYSTEMS_AGENT_SUPERVISOR_LOG:-logs/full_stack_agents.log}"
RUN_AGENTS="${VOID_SYSTEMS_RUN_AGENT_ORCHESTRATOR:-true}"
RUN_PYTHON_TESTS="${VOID_SYSTEMS_RUN_PYTHON_AGENT_TESTS:-true}"
PREPARE_PAPER_SCOPE="${VOID_SYSTEMS_PREPARE_PAPER_SCOPE:-true}"
PAPER_SCOPE_TOP_N="${VOID_SYSTEMS_PAPER_STRATEGY_TOP_N:-32}"
LATENCY_MONITOR_PID="runtime/full_stack_latency_monitor.pid"
HEALTHCHECK_PID="runtime/full_stack_healthcheck.pid"
AGENT_PID="runtime/full_stack_agents.pid"

mkdir -p logs runtime "${REPORT_DIR}"
require_file "${CONFIG_PATH}"
require_cmd cmake
require_cmd curl
require_cmd jq
require_file "${PYTHON_BIN}"

json_quote() {
  "${PYTHON_BIN}" -c 'import json,sys; print(json.dumps(sys.stdin.read().rstrip("\n")))' <<< "$1"
}

write_system_snapshot() {
  "${PYTHON_BIN}" - "${REPORT_DIR}/system_preflight.json" <<'PY'
import json
import subprocess
import time
from pathlib import Path

def read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="ignore").strip()
    except Exception as exc:
        return f"unavailable:{exc}"

def sysctl(key: str) -> str:
    try:
        return subprocess.check_output(["sysctl", "-n", key], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unavailable"

keys = [
    "vm.swappiness",
    "vm.dirty_ratio",
    "net.core.rmem_max",
    "net.core.busy_poll",
    "net.ipv4.tcp_timestamps",
    "net.ipv4.tcp_sack",
]
cmdline = read("/proc/cmdline")
snapshot = {
    "ts_ns": time.time_ns(),
    "cmdline": cmdline,
    "isolcpus": "isolcpus=" in cmdline,
    "nohz_full": "nohz_full=" in cmdline,
    "rcu_nocbs": "rcu_nocbs=" in cmdline,
    "smt_control": read("/sys/devices/system/cpu/smt/control"),
    "transparent_hugepage": read("/sys/kernel/mm/transparent_hugepage/enabled"),
    "cpu_online": read("/sys/devices/system/cpu/online"),
    "sysctl": {key: sysctl(key) for key in keys},
}
Path(__import__("sys").argv[1]).write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
PY
}

validate_config() {
  "${PYTHON_BIN}" - "${CONFIG_PATH}" "${REPORT_DIR}/config_preflight.json" <<'PY'
import json
import sys
import time
from pathlib import Path

cfg_path = Path(sys.argv[1])
out_path = Path(sys.argv[2])
cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
errors: list[str] = []
warnings: list[str] = []
instrument_keys = cfg.get("instrument_keys", [])
scope = cfg.get("paper_strategy_scope", {}) if isinstance(cfg.get("paper_strategy_scope"), dict) else {}
scope_keys = scope.get("instrument_keys", []) if isinstance(scope.get("instrument_keys"), list) else []
scope_policy = scope.get("policy", {}) if isinstance(scope.get("policy"), dict) else {}

checks = {
    "mode_is_paper": cfg.get("mode") == "paper",
    "paper_trade_enabled": cfg.get("paper_trade") is True,
    "live_feed_enabled": cfg.get("use_live_feed") is True,
    "live_execution_disabled": cfg.get("enable_live_execution") is False,
    "execution_reports_disabled": cfg.get("execution_reports_enabled") is False,
    "strategy_market_making": cfg.get("active_strategy") == "market_making",
    "has_instrument_keys": isinstance(instrument_keys, list) and len(instrument_keys) > 0,
    "has_generated_paper_scope": isinstance(scope_keys, list) and len(scope_keys) > 0,
    "root_keys_match_paper_scope": set(instrument_keys) == set(scope_keys),
    "paper_scope_from_approved_or_fallback": scope_policy.get("source_mode") in {
        "approved_trading_universe",
        "active_instrument_ranking_fallback",
        "stable_nse_cash_from_today_activity_ranking",
    },
    "max_open_orders_supports_quotes": int(cfg.get("max_open_orders", 0)) >= 10,
    "position_limit_conservative": int(cfg.get("max_position_qty", 999999)) <= 10,
}
for name, ok in checks.items():
    if not ok:
        errors.append(name)
if cfg.get("upstox_sandbox") is not True:
    warnings.append("upstox_sandbox is not true")
if cfg.get("observe_only") is True:
    warnings.append("observe_only is true; strategy will not exercise OMS fully")

report = {
    "ts_ns": time.time_ns(),
    "config": str(cfg_path),
    "checks": checks,
    "errors": errors,
    "warnings": warnings,
    "instrument_keys": instrument_keys,
    "paper_strategy_scope": scope,
}
out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
if errors:
    for err in errors:
        print(f"config preflight failed: {err}", file=sys.stderr)
    raise SystemExit(2)
print("full-stack config preflight passed")
PY
}

prepare_paper_strategy_scope() {
  if [[ "${PREPARE_PAPER_SCOPE}" != "true" ]]; then
    log_info "paper strategy scope preparation disabled"
    return 0
  fi
  log_info "generating approved trading universe"
  "${PYTHON_BIN}" void-systems/intelligence/agents/research/instrument_universe_agent.py --run-once --no-openclaw | tee "${REPORT_DIR}/instrument_universe_agent.out"
  log_info "applying paper-only strategy scope from approved universe"
  "${PYTHON_BIN}" void-systems/intelligence/agents/research/paper_universe_tuner.py \
    --source approved \
    --top-n "${PAPER_SCOPE_TOP_N}" \
    --apply-config | tee "${REPORT_DIR}/paper_universe_tuner.out"
}

ensure_secret_presence() {
  "${PYTHON_BIN}" - "${REPORT_DIR}/secrets_preflight.json" <<'PY'
import json
import os
import time
from pathlib import Path

required = ["UPSTOX_ACCESS_TOKEN", "UPSTOX_API_KEY", "UPSTOX_REDIRECT_URI"]
secret_aliases = ["UPSTOX_SECRET_KEY", "UPSTOX_API_SECRET"]
optional = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "VOID_SYSTEMS_SMTP_USERNAME", "VOID_SYSTEMS_SMTP_PASSWORD"]
state = {key: bool(os.getenv(key)) for key in required + secret_aliases + optional}
missing = [key for key in required if not state[key]]
if not any(state[key] for key in secret_aliases):
    missing.append("UPSTOX_SECRET_KEY or UPSTOX_API_SECRET")
Path(__import__("sys").argv[1]).write_text(json.dumps({
    "ts_ns": time.time_ns(),
    "present": state,
    "missing_required": missing,
}, indent=2) + "\n", encoding="utf-8")
if missing:
    print("missing required credentials: " + ",".join(missing), file=__import__("sys").stderr)
    raise SystemExit(2)
print("credential presence preflight passed")
PY
}

run_build_and_tests() {
  log_info "building release binaries for full-stack paper test"
  cmake -S . -B "${BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_SIMD=ON -DHFT_ENABLE_LTO=ON
  cmake --build "${BUILD_DIR}" -j2 --target trading_firm prod_core_tests latency_regression

  log_info "running C++ core tests"
  "${BUILD_DIR}/prod_core_tests" | tee "${REPORT_DIR}/prod_core_tests.out"
  "${BUILD_DIR}/latency_regression" | tee "${REPORT_DIR}/latency_regression.out"

  if [[ "${RUN_PYTHON_TESTS}" == "true" ]]; then
    log_info "running Python memory/model smoke tests"
    AGENT_TEST_MODE=true "${PYTHON_BIN}" -m unittest tests.unit.test_memory tests.unit.test_model_router | tee "${REPORT_DIR}/python_agent_tests.out"
    AGENT_TEST_MODE=true "${PYTHON_BIN}" void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --mode=paper --test | tee "${REPORT_DIR}/orchestrator_test.out"
    VOID_SYSTEMS_AGENT_SELF_TEST_REPORT="${REPORT_DIR}/agent_self_test.json" \
      INTERNAL_API_URL="http://127.0.0.1:${HEALTH_PORT}" \
      void-systems/infrastructure/ops/scripts/agent_self_test.sh | tee "${REPORT_DIR}/agent_self_test.out"
  fi

  log_info "running today remaining pre-session tests"
  VOID_SYSTEMS_FULL_STACK_REPORT_DIR="${REPORT_DIR}" \
    VOID_SYSTEMS_HEALTH_PORT="${HEALTH_PORT}" \
    VOID_SYSTEMS_CONFIG="${CONFIG_PATH}" \
    VOID_SYSTEMS_BUILD_DIR="${BUILD_DIR}" \
    void-systems/infrastructure/ops/scripts/today_remaining_tests.sh --pre-session | tee "${REPORT_DIR}/today_remaining_tests_pre_session.out"
}

start_background_monitor() {
  local name="$1"
  local pid_file="$2"
  shift 2
  if [[ -f "${pid_file}" ]] && pid_is_alive "$(cat "${pid_file}")"; then
    log_info "${name} already running pid=$(cat "${pid_file}")"
    return 0
  fi
  nohup "$@" >/dev/null 2>&1 &
  printf '%s\n' "$!" > "${pid_file}"
  log_info "${name} started pid=$(cat "${pid_file}")"
}

start_engine() {
  log_info "starting paper trading engine for full-stack session"
  VOID_SYSTEMS_CONFIG="${CONFIG_PATH}" \
  VOID_SYSTEMS_MODE=paper \
  VOID_SYSTEMS_HEALTH_PORT="${HEALTH_PORT}" \
  VOID_SYSTEMS_EXPECT_DAEMON=true \
  VOID_SYSTEMS_USE_LIVE_FEED=true \
  VOID_SYSTEMS_SUPERVISOR_LOG="${SUPERVISOR_LOG}" \
  VOID_SYSTEMS_SESSION_MANIFEST="runtime/full_stack_engine_session.json" \
  VOID_SYSTEMS_BUILD_DIR="${BUILD_DIR}" \
  VOID_SYSTEMS_MORNING_RUN_TESTS=false \
  void-systems/infrastructure/ops/scripts/morning_start.sh
}

start_monitors() {
  local base="http://127.0.0.1:${HEALTH_PORT}"
  start_background_monitor \
    "latency monitor" \
    "${LATENCY_MONITOR_PID}" \
    env VOID_SYSTEMS_HEALTH_URL="${base}/internal/latency" \
        VOID_SYSTEMS_LATENCY_REALTIME_LOG="${REPORT_DIR}/latency_realtime.jsonl" \
        VOID_SYSTEMS_LATENCY_BASELINE_US="${VOID_SYSTEMS_LATENCY_BASELINE_US:-100}" \
        VOID_SYSTEMS_LATENCY_SAMPLE_INTERVAL="${VOID_SYSTEMS_LATENCY_SAMPLE_INTERVAL:-1}" \
        void-systems/infrastructure/ops/scripts/continuous_latency_monitor.sh

  start_background_monitor \
    "service healthcheck" \
    "${HEALTHCHECK_PID}" \
    env VOID_SYSTEMS_HEALTH_PORT="${HEALTH_PORT}" \
        VOID_SYSTEMS_HEALTHCHECK_INTERVAL_SEC="${VOID_SYSTEMS_HEALTHCHECK_INTERVAL_SEC:-60}" \
        VOID_SYSTEMS_HEALTHCHECK_STATE="${REPORT_DIR}/healthcheck_state.json" \
        VOID_SYSTEMS_HEALTH_URLS="trading=${base}/healthz,metrics=${base}/metrics,internal=${base}/internal/health" \
        void-systems/infrastructure/ops/monitoring/healthcheck.sh

  if [[ "${RUN_AGENTS}" == "true" ]]; then
    start_background_monitor \
      "agent orchestrator" \
      "${AGENT_PID}" \
      env INTERNAL_API_URL="${base}" VOID_SYSTEMS_MODE=paper "${PYTHON_BIN}" void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --mode=paper
  else
    log_info "agent orchestrator disabled by VOID_SYSTEMS_RUN_AGENT_ORCHESTRATOR=false"
  fi
}

write_manifest() {
  "${PYTHON_BIN}" - "${MANIFEST}" "${SESSION_DATE}" "${CONFIG_PATH}" "${HEALTH_PORT}" "${BUILD_DIR}" "${REPORT_DIR}" <<'PY'
import json
import time
from pathlib import Path
import sys

path, session_date, config, health_port, build_dir, report_dir = sys.argv[1:7]
def read_pid(p: str):
    path = Path(p)
    if not path.exists():
        return None
    try:
        return int(path.read_text().strip())
    except Exception:
        return None

manifest = {
    "ts_ns": time.time_ns(),
    "session_date": session_date,
    "mode": "paper",
    "config": config,
    "health_port": int(health_port),
    "health_url": f"http://127.0.0.1:{health_port}/internal/health",
    "latency_url": f"http://127.0.0.1:{health_port}/internal/latency",
    "metrics_url": f"http://127.0.0.1:{health_port}/metrics",
    "build_dir": build_dir,
    "report_dir": report_dir,
    "pid_files": {
        "trading": "runtime/trading_firm.pid",
        "latency_monitor": "runtime/full_stack_latency_monitor.pid",
        "healthcheck": "runtime/full_stack_healthcheck.pid",
        "agents": "runtime/full_stack_agents.pid",
    },
    "pids": {
        "trading": read_pid("runtime/trading_firm.pid"),
        "latency_monitor": read_pid("runtime/full_stack_latency_monitor.pid"),
        "healthcheck": read_pid("runtime/full_stack_healthcheck.pid"),
        "agents": read_pid("runtime/full_stack_agents.pid"),
    },
    "layers": [
        "os_kernel",
        "network",
        "build",
        "unit_tests",
        "perf_latency",
        "market_data_feed",
        "orderbook",
        "strategy",
        "risk",
        "oms_execution",
        "position_pnl",
        "internal_api",
        "metrics_logs",
        "python_agents",
        "operations_eod",
    ],
}
Path(path).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
PY
}

if [[ -f runtime/kill_switch.flag ]]; then
  log_info "startup blocked: runtime/kill_switch.flag is present"
  exit 6
fi

write_system_snapshot
prepare_paper_strategy_scope
validate_config
ensure_secret_presence
run_build_and_tests
start_engine
start_monitors
write_manifest

log_info "full-stack paper session is running"
log_info "status: void-systems/infrastructure/ops/scripts/full_stack_paper_status.sh"
log_info "EOD:    void-systems/infrastructure/ops/scripts/full_stack_paper_eod.sh"
