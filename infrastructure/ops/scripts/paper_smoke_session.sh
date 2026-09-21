#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

DURATION_SEC="${VOID_SYSTEMS_PAPER_SMOKE_DURATION_SEC:-1800}"
HEALTH_PORT="${VOID_SYSTEMS_PAPER_SMOKE_HEALTH_PORT:-18140}"

require_file "config.yaml"
require_file "${PYTHON_BIN}"

log_info "generating isolated paper_smoke diagnostic config -- config.yaml is never modified"
"${PYTHON_BIN}" void-systems/infrastructure/ops/scripts/prepare_paper_smoke_config.py \
  --duration-sec "${DURATION_SEC}" \
  --health-port "${HEALTH_PORT}"

CONFIG_PATH="$("${PYTHON_BIN}" -c 'import json; print(json.load(open("void-systems/intelligence/agents/signals/paper_smoke_session.json"))["config_path"])')"
LAUNCH_COMMAND="$("${PYTHON_BIN}" -c 'import json; print(json.load(open("void-systems/intelligence/agents/signals/paper_smoke_session.json"))["launch_command"])')"

log_info "diagnostic config ready: ${CONFIG_PATH}"
log_info "this script does NOT launch the engine -- running the actual live-feed"
log_info "session is a separate, explicit step (MFT-101's scope), not this script's."
log_info "to launch manually once ready:"
log_info "  ${LAUNCH_COMMAND}"
