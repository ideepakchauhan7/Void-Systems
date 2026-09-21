#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"

# Make `agents`, `data` and `ops` importable. The venv has no .pth for this (see
# void_systems_paths.pth, which was never installed), so without it every script
# below fails on `import agents`.
export PYTHONPATH="${ROOT_DIR}/intelligence:${ROOT_DIR}/research:${ROOT_DIR}/infrastructure${PYTHONPATH:+:${PYTHONPATH}}"
cd "$ROOT_DIR"
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"

"${PYTHON_BIN}" -m data.research.historical_data_quality_gate "$@"
