#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"

"${PYTHON_BIN}" -m data.research.historical_data_quality_gate "$@"
