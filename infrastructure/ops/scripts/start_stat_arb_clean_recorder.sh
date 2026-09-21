#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT}"
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${ROOT}/.venv/bin/python"

SESSION_DATE="$("${PYTHON_BIN}" - <<'PY'
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
print((datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)).strftime("%Y%m%d"))
PY
)"
WAIT_FOR_MARKET=false
RECORDER_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --date)
      SESSION_DATE="$2"
      shift 2
      ;;
    --date=*)
      SESSION_DATE="${1#*=}"
      shift
      ;;
    --wait-for-market-open)
      WAIT_FOR_MARKET=true
      shift
      ;;
    *)
      RECORDER_ARGS+=("$1")
      shift
      ;;
  esac
done

"${PYTHON_BIN}" void-systems/intelligence/agents/research/stat_arb_capture_profile.py --date "${SESSION_DATE}" --run-once >/dev/null

if [[ "${WAIT_FOR_MARKET}" == "true" ]]; then
  WAIT_SECONDS="$("${PYTHON_BIN}" - "${SESSION_DATE}" "${VOID_SYSTEMS_FULL_UNIVERSE_START_HHMM:-09:16}" <<'PY'
import sys
from datetime import datetime, time
from zoneinfo import ZoneInfo

session_date = sys.argv[1].replace("-", "")
hh, mm = [int(part) for part in sys.argv[2].split(":", 1)]
ist = ZoneInfo("Asia/Kolkata")
now = datetime.now(ist)
target = datetime(
    int(session_date[:4]),
    int(session_date[4:6]),
    int(session_date[6:8]),
    hh,
    mm,
    tzinfo=ist,
)
print(max(0, int((target - now).total_seconds())))
PY
)"
  if [[ "${WAIT_SECONDS}" -gt 0 ]]; then
    echo "waiting ${WAIT_SECONDS}s for stat-arb clean recorder session ${SESSION_DATE}"
    sleep "${WAIT_SECONDS}"
  fi
fi

exec void-systems/infrastructure/ops/scripts/start_full_universe_batch_recorder.sh \
  --scope=stat_arb_clean \
  --batch-root="void-systems/research/data/market_data/recording_batches/${SESSION_DATE}" \
  --duration-sec="${VOID_SYSTEMS_STAT_ARB_CAPTURE_DURATION_SEC:-22500}" \
  --max-batches=1 \
  --no-resume \
  "${RECORDER_ARGS[@]}"
