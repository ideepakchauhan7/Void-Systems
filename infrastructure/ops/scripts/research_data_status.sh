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

"${PYTHON_BIN}" - <<'PY'
import json
import sqlite3
from pathlib import Path

status_path = Path("intelligence/agents/signals/research_data_status.json")
universe_path = Path("research/data/universe/research_universe_latest.json")
catalog_path = Path("research/data/lake/catalog/catalog.sqlite")
coverage_path = Path("research/data/analytics/research/data_coverage_latest.json")

out = {
    "status_path": str(status_path),
    "universe_path": str(universe_path),
    "catalog_path": str(catalog_path),
    "coverage_path": str(coverage_path),
}

if status_path.exists():
    status = json.loads(status_path.read_text())
    out["last_run"] = {
        "ts_ist": status.get("ts_ist"),
        "offline": status.get("offline"),
        "duration_ms": status.get("duration_ms"),
        "collectors": status.get("collectors", []),
    }
if universe_path.exists():
    universe = json.loads(universe_path.read_text())
    out["universe"] = {
        "total_instruments": universe.get("total_instruments"),
        "category_counts": universe.get("category_counts"),
        "tier_counts": universe.get("tier_counts"),
        "option_chains": universe.get("option_chain_summary", {}).get("chains"),
        "option_underlyings": universe.get("option_chain_summary", {}).get("underlyings"),
    }
if catalog_path.exists():
    with sqlite3.connect(catalog_path) as conn:
        rows = conn.execute(
            "SELECT dataset,last_path,last_rows,updated_ns FROM dataset_watermarks ORDER BY dataset"
        ).fetchall()
    out["watermarks"] = [
        {"dataset": r[0], "path": r[1], "rows": r[2], "updated_ns": r[3]} for r in rows
    ]
if coverage_path.exists():
    coverage = json.loads(coverage_path.read_text())
    out["coverage"] = {
        "dataset_count": coverage.get("dataset_count"),
        "status_counts": coverage.get("status_counts"),
        "category_status": coverage.get("category_status"),
    }

print(json.dumps(out, indent=2, sort_keys=True))
PY
