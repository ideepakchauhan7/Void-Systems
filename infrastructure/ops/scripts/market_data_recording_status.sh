#!/usr/bin/env bash
set -euo pipefail

# MFT-073 single-interpreter policy: never bare python3. This script has no
# existing repo-root resolution (it relies on being invoked from repo root,
# same as CONFIG_PATH's own relative default below) and "ROOT" already
# names the market-data recording directory, not the repo -- REPO_ROOT is
# a deliberately distinct name to avoid colliding with it. Resolved via
# the script's own location, not the caller's cwd, so PYTHON_BIN is
# correct regardless of where this is invoked from.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"

# Make `agents`, `data` and `ops` importable. The venv has no .pth for this (see
# void_systems_paths.pth, which was never installed), so without it every script
# below fails on `import agents`.
export PYTHONPATH="${REPO_ROOT}/intelligence:${REPO_ROOT}/research:${REPO_ROOT}/infrastructure${PYTHONPATH:+:${PYTHONPATH}}"
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

CONFIG_PATH="${VOID_SYSTEMS_CONFIG_PATH:-config.yaml}"
DATE="${VOID_SYSTEMS_SESSION_DATE:-$(TZ=Asia/Kolkata date +%Y%m%d)}"
ROOT="${VOID_SYSTEMS_MARKET_DATA_RECORDING_DIR:-}"

if [[ -z "${ROOT}" ]]; then
  ROOT="$("${PYTHON_BIN}" - "${CONFIG_PATH}" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
default = "research/data/market_data/live_ticks"
if not path.exists():
    print(default)
    raise SystemExit(0)

text = path.read_text(encoding="utf-8")
try:
    try:
        import yaml
        cfg = yaml.safe_load(text)
    except Exception:
        cfg = json.loads(text)
except Exception:
    cfg = {}

if not isinstance(cfg, dict):
    cfg = {}
print(cfg.get("market_data_recording_dir") or default)
PY
)"
fi

FILE="${VOID_SYSTEMS_MARKET_DATA_RECORDING_FILE:-${ROOT}/${DATE}/ticks.jsonl}"

if [[ ! -f "${FILE}" && -f "${ROOT}/ticks.jsonl" ]]; then
  FILE="${ROOT}/ticks.jsonl"
fi

if [[ ! -f "${FILE}" ]]; then
  echo "market_data_recording_status=missing root=${ROOT} date=${DATE} file=${FILE}"
  exit 1
fi

"${PYTHON_BIN}" - "${FILE}" <<'PY'
import json
import sys
from collections import Counter
from pathlib import Path

path = Path(sys.argv[1])
types = Counter()
segments = Counter()
symbols = set()
first_ts = None
last_ts = None
malformed = 0

with path.open("r", encoding="utf-8", errors="ignore") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            malformed += 1
            continue
        typ = row.get("type", "unknown")
        types[typ] += 1
        symbol = row.get("symbol", "")
        if symbol:
            symbols.add(symbol)
            segments[symbol.split("|", 1)[0]] += 1
        ts = row.get("ts_ns")
        if isinstance(ts, int):
            first_ts = ts if first_ts is None else min(first_ts, ts)
            last_ts = ts if last_ts is None else max(last_ts, ts)

print(json.dumps({
    "file": str(path),
    "size_bytes": path.stat().st_size,
    "records": sum(types.values()),
    "malformed_lines": malformed,
    "instrument_count": len(symbols),
    "segments": dict(segments),
    "types": dict(types),
    "first_ts_ns": first_ts,
    "last_ts_ns": last_ts,
}, indent=2))
PY
