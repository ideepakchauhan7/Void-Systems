#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"

CONFIG="${VOID_SYSTEMS_CONFIG:-config.yaml}"
OFFLINE="${VOID_SYSTEMS_RESEARCH_OFFLINE:-false}"

args=(--config "$CONFIG")
if [[ "$OFFLINE" == "true" || "${1:-}" == "--offline" ]]; then
  args+=(--offline)
fi

"${PYTHON_BIN}" -m data.research.alpha_data_pipeline "${args[@]}"

