#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"
SUPERVISOR_LOG="${VOID_SYSTEMS_SUPERVISOR_LOG:-logs/multisymbol_paper_supervisor.log}"
SESSION_MANIFEST="${VOID_SYSTEMS_SESSION_MANIFEST:-runtime/multisymbol_paper_session.json}"
PREPARE_PAPER_SCOPE="${VOID_SYSTEMS_PREPARE_PAPER_SCOPE:-true}"
PAPER_SCOPE_TOP_N="${VOID_SYSTEMS_PAPER_STRATEGY_TOP_N:-32}"

mkdir -p logs runtime

require_file "${CONFIG_PATH}"

if [[ "${PREPARE_PAPER_SCOPE}" == "true" ]]; then
  log_info "preparing paper strategy scope from approved universe"
  "${PYTHON_BIN}" void-systems/intelligence/agents/research/instrument_universe_agent.py --run-once --no-openclaw
  "${PYTHON_BIN}" void-systems/intelligence/agents/research/paper_universe_tuner.py --source approved --top-n "${PAPER_SCOPE_TOP_N}" --apply-config
fi

"${PYTHON_BIN}" - "${CONFIG_PATH}" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
cfg = json.loads(path.read_text(encoding="utf-8"))
errors = []
instrument_keys = cfg.get("instrument_keys", [])
scope = cfg.get("paper_strategy_scope", {}) if isinstance(cfg.get("paper_strategy_scope"), dict) else {}
scope_keys = scope.get("instrument_keys", []) if isinstance(scope.get("instrument_keys"), list) else []
scope_policy = scope.get("policy", {}) if isinstance(scope.get("policy"), dict) else {}
if cfg.get("mode") != "paper":
    errors.append("mode must be paper")
if cfg.get("paper_trade") is not True:
    errors.append("paper_trade must be true")
if cfg.get("enable_live_execution") is not False:
    errors.append("enable_live_execution must be false")
if cfg.get("execution_reports_enabled") is not False:
    errors.append("execution_reports_enabled must be false")
if cfg.get("use_live_feed") is not True:
    errors.append("use_live_feed must be true for live Upstox paper observation")
if cfg.get("active_strategy") != "market_making":
    errors.append("active_strategy must be market_making")
if not isinstance(instrument_keys, list) or not instrument_keys:
    errors.append("instrument_keys must be non-empty")
if set(instrument_keys) != set(scope_keys):
    errors.append("root instrument_keys must match paper_strategy_scope.instrument_keys")
if scope_policy.get("source_mode") not in {"approved_trading_universe", "active_instrument_ranking_fallback"}:
    errors.append("paper strategy scope must be generated before session start")
if int(cfg.get("max_open_orders", 0)) < 10:
    errors.append("max_open_orders must be >= 10 for two quotes across five symbols")
if errors:
    for err in errors:
        print("config check failed:", err, file=sys.stderr)
    raise SystemExit(2)
print("multi-symbol paper config check passed")
PY

if [[ -f runtime/kill_switch.flag ]]; then
  log_info "startup blocked: runtime/kill_switch.flag is present"
  exit 6
fi

log_info "building optimized binaries"
cmake -S . -B "${BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_SIMD=ON -DHFT_ENABLE_LTO=ON
cmake --build "${BUILD_DIR}" -j2 --target trading_firm prod_core_tests latency_regression

log_info "running acceptance tests"
"${BUILD_DIR}/prod_core_tests"
"${BUILD_DIR}/latency_regression"

VOID_SYSTEMS_CONFIG="${CONFIG_PATH}" \
VOID_SYSTEMS_MODE=paper \
VOID_SYSTEMS_HEALTH_PORT="${HEALTH_PORT}" \
VOID_SYSTEMS_EXPECT_DAEMON=true \
VOID_SYSTEMS_USE_LIVE_FEED=true \
VOID_SYSTEMS_SUPERVISOR_LOG="${SUPERVISOR_LOG}" \
VOID_SYSTEMS_SESSION_MANIFEST="${SESSION_MANIFEST}" \
VOID_SYSTEMS_BUILD_DIR="${BUILD_DIR}" \
void-systems/infrastructure/ops/scripts/morning_start.sh

log_info "multi-symbol paper session started health=http://127.0.0.1:${HEALTH_PORT}/internal/health"
log_info "monitor with: void-systems/infrastructure/ops/scripts/multisymbol_paper_status.sh"
