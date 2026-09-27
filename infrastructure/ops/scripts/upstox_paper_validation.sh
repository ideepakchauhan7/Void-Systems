#!/usr/bin/env bash
set -euo pipefail

load_dotenv() {
  local key value
  [[ -f ".env" ]] || return 0
  while IFS='=' read -r key value || [[ -n "${key}" ]]; do
    [[ "${key}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    [[ -n "${!key+x}" ]] && continue
    export "${key}=${value}"
  done < ".env"
}

load_dotenv

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
SESSIONS="${UPSTOX_PAPER_SESSIONS:-5}"
SESSION_SECONDS="${UPSTOX_PAPER_SESSION_SECONDS:-22500}"
MANIFEST="${UPSTOX_PAPER_MANIFEST:-runtime/upstox_paper_validation_sessions.jsonl}"
MARKET_TZ="${UPSTOX_MARKET_TZ:-Asia/Kolkata}"
MARKET_START="${UPSTOX_MARKET_START:-09:15:00}"
MARKET_END="${UPSTOX_MARKET_END:-15:30:00}"
WAIT_FOR_MARKET="${UPSTOX_WAIT_FOR_MARKET:-true}"
START_GRACE_SEC="${UPSTOX_SESSION_START_GRACE_SEC:-300}"
DRY_RUN="${UPSTOX_PAPER_DRY_RUN:-false}"
# Incremental mode: run one session per invocation (UPSTOX_PAPER_SESSIONS=1) on
# successive trading days, appending to one manifest. Without this the script
# truncates the manifest on every run, so day 2 would erase day 1 and five daily
# runs would leave a one-session manifest. Default false keeps the original
# single-invocation behaviour byte for byte.
APPEND="${UPSTOX_PAPER_APPEND:-false}"
# Evidence sessions should run committed code only. start_paper_validation_session.sh
# builds a clean checkout of HEAD and passes its build dir here; the tests then run in
# that checkout (fixtures and runtime/ reports from committed files). Unset = build
# and test this working tree, as before.
BIN_DIR="${VOID_SYSTEMS_BIN_DIR:-}"
TEST_DIR="${VOID_SYSTEMS_TEST_DIR:-.}"

metric_value() {
  local path="$1"
  local key="$2"
  awk -F, -v k="${key}" '$1 == k { print $2; found=1 } END { if (!found) print 0 }' "${path}"
}

is_true() {
  [[ "$1" == "1" || "$1" == "true" || "$1" == "TRUE" || "$1" == "yes" || "$1" == "YES" ]]
}

epoch_for_date_time() {
  TZ="${MARKET_TZ}" date -d "$1 $2" +%s
}

next_weekday_date_after() {
  local day="$1"
  local dow
  while true; do
    day="$(TZ="${MARKET_TZ}" date -d "${day} +1 day" +%F)"
    dow="$(TZ="${MARKET_TZ}" date -d "${day}" +%u)"
    if [[ "${dow}" -le 5 ]]; then
      printf '%s\n' "${day}"
      return 0
    fi
  done
}

next_session_start_epoch_after() {
  local now_epoch="$1"
  local day dow start_epoch
  day="$(TZ="${MARKET_TZ}" date -d "@${now_epoch}" +%F)"
  while true; do
    dow="$(TZ="${MARKET_TZ}" date -d "${day}" +%u)"
    start_epoch="$(epoch_for_date_time "${day}" "${MARKET_START}")"
    if [[ "${dow}" -le 5 && "${now_epoch}" -le $((start_epoch + START_GRACE_SEC)) ]]; then
      printf '%s\n' "${start_epoch}"
      return 0
    fi
    day="$(next_weekday_date_after "${day}")"
    now_epoch="$(epoch_for_date_time "${day}" "00:00:00")"
  done
}

wait_for_session_window() {
  if ! is_true "${WAIT_FOR_MARKET}"; then
    return 0
  fi
  local now_epoch start_epoch sleep_sec
  now_epoch="$(date +%s)"
  start_epoch="$(next_session_start_epoch_after "${now_epoch}")"
  sleep_sec="$((start_epoch - now_epoch))"
  if [[ "${sleep_sec}" -gt 0 ]]; then
    echo "waiting for market session: $(TZ="${MARKET_TZ}" date -d "@${start_epoch}" '+%Y-%m-%d %H:%M:%S %Z') (${sleep_sec}s)" >&2
    sleep "${sleep_sec}"
  fi
}

if is_true "${DRY_RUN}"; then
  simulated_now="$(date +%s)"
  for session in $(seq 1 "${SESSIONS}"); do
    planned_start="$(next_session_start_epoch_after "${simulated_now}")"
    planned_end="$((planned_start + SESSION_SECONDS))"
    echo "session=${session} start=$(TZ="${MARKET_TZ}" date -d "@${planned_start}" '+%Y-%m-%d %H:%M:%S %Z') end=$(TZ="${MARKET_TZ}" date -d "@${planned_end}" '+%Y-%m-%d %H:%M:%S %Z') duration_sec=${SESSION_SECONDS}"
    simulated_now="$((planned_end + 1))"
  done
  exit 0
fi

if [[ -z "${UPSTOX_ACCESS_TOKEN:-}" ]]; then
  echo "UPSTOX_ACCESS_TOKEN is required for Upstox live-data paper validation" >&2
  exit 2
fi

if [[ -z "${BIN_DIR}" ]]; then
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
  cmake --build build -j2
  BIN_DIR="$(pwd)/build"
  engine_commit="$(git rev-parse HEAD)"
  engine_tree_clean=false
  git diff --quiet HEAD -- && engine_tree_clean=true
else
  engine_commit="$(git -C "${TEST_DIR}" rev-parse HEAD)"
  engine_tree_clean=false
  [[ -z "$(git -C "${TEST_DIR}" status --porcelain --untracked-files=no)" ]] && engine_tree_clean=true
fi
echo "engine binaries: ${BIN_DIR} (commit ${engine_commit}, clean=${engine_tree_clean})" >&2

# MFT-045: Run core tests including the deterministic risk matrix replay,
# and verify that the risk matrix report was honestly generated.
mkdir -p runtime "${TEST_DIR}/runtime"
rm -f "${TEST_DIR}"/runtime/{risk_matrix_report,kill_switch_report}.json
risk_tests_passed=false
# Fails closed: an unmeasured kill switch is recorded far over the validator's 100 ms limit.
kill_switch_us=999999999
if (cd "${TEST_DIR}" && "${BIN_DIR}/prod_core_tests"); then
  if [[ -f "${TEST_DIR}/runtime/risk_matrix_report.json" ]] && grep -q '"all_reasons_exercised"[[:space:]]*:[[:space:]]*true' "${TEST_DIR}/runtime/risk_matrix_report.json"; then
    risk_tests_passed=true
  fi
  # MFT-102: the operator API kill path, timed by prod_core_tests (max over its runs).
  if [[ -f "${TEST_DIR}/runtime/kill_switch_report.json" ]] && grep -q '"passed"[[:space:]]*:[[:space:]]*true' "${TEST_DIR}/runtime/kill_switch_report.json"; then
    kill_switch_us="$(.venv/bin/python -c 'import json, sys; print(int(json.load(open(sys.argv[1]))["max_us"]))' "${TEST_DIR}/runtime/kill_switch_report.json")"
  fi
fi
if [[ -n "${UPSTOX_KILL_SWITCH_US:-}" ]]; then
  echo "ignoring UPSTOX_KILL_SWITCH_US=${UPSTOX_KILL_SWITCH_US}: measured by prod_core_tests" >&2
fi

mkdir -p "$(dirname "${MANIFEST}")" logs/upstox_validation
if is_true "${APPEND}"; then
  touch "${MANIFEST}"
  echo "append mode: manifest currently holds $(wc -l < "${MANIFEST}") session(s)" >&2
else
  : > "${MANIFEST}"
fi

evidence_incomplete=false
for session in $(seq 1 "${SESSIONS}"); do
  wait_for_session_window
  session_id="$(TZ=Asia/Kolkata date +%Y%m%dT%H%M%S)_${session}"
  started="$(date +%s)"
  output_path="logs/upstox_validation/${session_id}.out"
  metrics_path="logs/upstox_validation/${session_id}_metrics.csv"
  clock_path="logs/upstox_validation/${session_id}_clock_sync.json"
  build_path="logs/upstox_validation/${session_id}_build_provenance.json"
  PYTHONPATH="${PWD}/intelligence${PYTHONPATH:+:${PYTHONPATH}}" .venv/bin/python -c \
    'import json,sys; from pathlib import Path; from agents.shared.build_provenance import get_build_provenance; Path(sys.argv[2]).write_text(json.dumps(get_build_provenance(Path(sys.argv[1]).resolve())) + "\n")' \
    "${TEST_DIR}" "${build_path}" || echo "build provenance unavailable for ${session_id}" >&2
  .venv/bin/python infrastructure/ops/scripts/clock_sync_evidence.py --output "${clock_path}" >/dev/null
  set +e
  VOID_SYSTEMS_USE_LIVE_FEED=true VOID_SYSTEMS_METRICS_PATH="${metrics_path}" "${BIN_DIR}/trading_firm" \
    --mode=paper \
    --config="${CONFIG_PATH}" \
    --duration-sec="${SESSION_SECONDS}" \
    --health-port="${HEALTH_PORT}" > "${output_path}" 2>&1
  status="$?"
  set -e
  ended="$(date +%s)"
  duration="$((ended - started))"
  crashed=false
  if [[ "${status}" -ne 0 ]]; then
    crashed=true
  fi
  if [[ ! -s "${metrics_path}" ]]; then
    .venv/bin/python infrastructure/ops/scripts/session_evidence_pack.py \
      --session-id "${session_id}" --session-start "${started}" --session-end "${ended}" \
      --metrics "${metrics_path}" --clock "${clock_path}" --build-provenance "${build_path}" \
      --log "${output_path}" || true
    echo "missing metrics snapshot for ${session_id}: ${metrics_path}" >&2
    cat "${output_path}" >&2
    exit 3
  fi
  messages="$(metric_value "${metrics_path}" messages)"
  orders="$(metric_value "${metrics_path}" orders)"
  fills="$(metric_value "${metrics_path}" fills)"
  reconnects="$(metric_value "${metrics_path}" reconnects)"
  malformed="$(metric_value "${metrics_path}" malformed_messages)"
  feed_to_signal_us="$(metric_value "${metrics_path}" feed_to_signal_us)"
  signal_to_order_us="$(metric_value "${metrics_path}" oms_us)"
  # oms_us sums every gateway call (submits, amends, cancels); the validator averages over this.
  gateway_ops="$(metric_value "${metrics_path}" latency_gateway_count)"
  # MFT-135: times the engine was serviced with no tick arriving; > 0 shows a kill
  # waits at most one 25 ms idle poll rather than one inter-tick gap.
  idle_polls="$(metric_value "${metrics_path}" idle_polls)"
  # The engine acts on an API/flag kill when the next message arrives, so a live kill
  # also waits up to one tick gap; recorded beside kill_switch_us, not hidden in it.
  avg_inter_tick_gap_us=0
  if [[ "${messages}" -gt 1 ]]; then
    avg_inter_tick_gap_us="$(( $(metric_value "${metrics_path}" feed_inter_tick_gap_us) / (messages - 1) ))"
  fi
  # MFT-102 wants pnl_reconciled MEASURED, not declared: recompute this session's
  # P&L from its journal and compare with what the engine booked.
  if [[ -n "${UPSTOX_PNL_RECONCILED:-}" ]]; then
    echo "ignoring UPSTOX_PNL_RECONCILED=${UPSTOX_PNL_RECONCILED}: pnl_reconciled is measured by paper_pnl_reconcile.py" >&2
  fi
  pnl_reconciled=false
  if .venv/bin/python infrastructure/ops/scripts/paper_pnl_reconcile.py --config "${CONFIG_PATH}" >> "${output_path}" 2>&1; then
    pnl_reconciled=true
  fi
  # MFT-067: measured, fail closed -- the token's own exp is after the session end and
  # no authentication failure was logged inside the session window.
  if [[ -n "${UPSTOX_TOKEN_REFRESH_TEST_PASSED:-}" ]]; then
    echo "ignoring UPSTOX_TOKEN_REFRESH_TEST_PASSED=${UPSTOX_TOKEN_REFRESH_TEST_PASSED}: replaced by the measured token_valid_through_session (MFT-067)" >&2
  fi
  session_log_dir="$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1])).get("log_dir","logs"))' "${CONFIG_PATH}" 2>/dev/null || echo logs)"
  token_valid="$(.venv/bin/python infrastructure/ops/scripts/token_validity.py --session-start "${started}" \
                   --session-end "${ended}" --log-dir "${session_log_dir}" --also "${output_path}" \
                   2>>"${output_path}" || echo false)"
  [[ "${token_valid}" == "true" ]] || token_valid=false
  # MFT-051 / MFT-012: the session's daily reconciliation report and live-tick DQ
  # artifact, from this session's own logs, journal and ticks. Evidence only: neither
  # changes the manifest record. The token is blanked so a paper session is never
  # compared with the real account's trades.
  session_date="$(TZ=Asia/Kolkata date -d "@${started}" +%Y%m%d)"
  read -r session_journal session_ticks < <(.venv/bin/python -c 'import json,sys; c=json.load(open(sys.argv[1])); print(c.get("order_fill_journal_path") or "-", c.get("market_data_recording_dir") or "-")' "${CONFIG_PATH}" 2>/dev/null || echo "- -")
  UPSTOX_ACCESS_TOKEN= .venv/bin/python infrastructure/ops/reconciliation/full_reconcile.py --run-once --no-alert \
    --date "${session_date}" --trades-log "${session_log_dir}/trades.log" --journal "${session_journal}" \
    >> "${output_path}" 2>&1 || echo "full_reconcile returned nonzero for ${session_id}" >&2
  if [[ "${session_ticks}" != "-" ]]; then
    .venv/bin/python -m data.research.data_quality_gate --date "${session_date}" \
      --tick-root "${session_ticks}" >> "${output_path}" 2>&1 || echo "data_quality_gate failed for ${session_id}" >&2
  fi
  # MFT-143: a basket_replay session carries its MFT-142 score. Only a clean replay
  # counts toward MFT-102's five (MFT-134). BASKET_REPLAY_FLAGS: --kill-drill for
  # session 3, --liquidation for session 5.
  replay_fields=""
  if [[ "$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1])).get("active_strategy",""))' "${CONFIG_PATH}" 2>/dev/null || true)" == "basket_replay" ]]; then
    replay_clean=false
    run_dir="$(dirname "${CONFIG_PATH}")"
    # shellcheck disable=SC2086
    if .venv/bin/python infrastructure/ops/scripts/basket_replay.py report --run-dir "${run_dir}" \
         --metrics "${metrics_path}" ${BASKET_REPLAY_FLAGS:-} >> "${output_path}" 2>&1; then
      replay_clean=true
    fi
    replay_fields=",\"basket_replay\":true,\"basket_replay_clean\":${replay_clean},\"basket_replay_report\":\"${run_dir}/basket_replay_report.json\""
  fi
  # MFT-144/MFT-066: measured, fail closed. True only when a passing reconnect_drill.py
  # report was severed inside this session's window AND the session's own metrics show
  # a reconnect with no malformed messages.
  if [[ -n "${UPSTOX_RECONNECT_TEST_PASSED:-}" ]]; then
    echo "ignoring UPSTOX_RECONNECT_TEST_PASSED=${UPSTOX_RECONNECT_TEST_PASSED}: reconnect_test_passed is measured by reconnect_drill.py and metrics" >&2
  fi
  reconnect_test=false
  drill_passed="$(.venv/bin/python - "${started}" "${ended}" <<'PY' 2>/dev/null || echo false
import json, sys
from datetime import datetime
from pathlib import Path
lo, hi = int(sys.argv[1]), int(sys.argv[2])
ok = any(
    r.get("passed") is True and lo <= datetime.fromisoformat(r["severed_at"]).timestamp() <= hi
    for r in (json.loads(p.read_text()) for p in Path("intelligence/agents/reports/reconnect_drill").glob("*.json"))
)
print("true" if ok else "false")
PY
)"
  if [[ "${drill_passed}" == "true" && "${reconnects}" -gt 0 && "${malformed}" -eq 0 ]]; then
    reconnect_test=true
  fi
  # MFT-129: what the Upstox sandbox did with the shadowed orders, only when shadowing
  # ran (the engine appends broker_* rows to metrics.csv). The validator ignores these.
  broker_fields=",\"broker_shadow\":false"
  if grep -q '^broker_shadow_queued,' "${metrics_path}"; then
    broker_fields=",\"broker_shadow\":true"
    for key in broker_shadow_queued broker_shadow_dropped broker_accepted broker_rejected broker_rate_limited \
               broker_cancelled broker_cancel_failed broker_ack_samples broker_ack_p50_us broker_ack_p95_us \
               broker_ack_p99_us broker_ack_max_us; do
      broker_fields+=",\"${key}\":$(metric_value "${metrics_path}" "${key}")"
    done
  fi
  session_manifest_path="logs/upstox_validation/${session_id}_manifest.json"
  cat <<JSON | tee -a "${MANIFEST}" > "${session_manifest_path}"
{"session_id":"${session_id}","duration_seconds":${duration},"crashed":${crashed},"reconnect_test_passed":${reconnect_test},"token_valid_through_session":${token_valid},"risk_tests_passed":${risk_tests_passed},"pnl_reconciled":${pnl_reconciled},"kill_switch_us":${kill_switch_us},"avg_inter_tick_gap_us":${avg_inter_tick_gap_us},"messages":${messages},"orders":${orders},"fills":${fills},"feed_to_signal_us":${feed_to_signal_us},"signal_to_order_us":${signal_to_order_us},"gateway_ops":${gateway_ops},"idle_polls":${idle_polls},"engine_commit":"${engine_commit}","engine_tree_clean":${engine_tree_clean}${broker_fields}${replay_fields}}
JSON
  if ! .venv/bin/python infrastructure/ops/scripts/session_evidence_pack.py \
      --session-id "${session_id}" --session-start "${started}" --session-end "${ended}" \
      --session-manifest "${session_manifest_path}" --metrics "${metrics_path}" \
      --dq "research/data/analytics/research/data_quality_${session_date}.json" \
      --reconciliation "intelligence/agents/reports/reconciliation_${session_date}.json" \
      --clock "${clock_path}" --build-provenance "${build_path}" --log "${output_path}"; then
    evidence_incomplete=true
    echo "evidence pack incomplete for ${session_id}" >&2
  fi
  if [[ "${status}" -ne 0 ]]; then
    cat "${output_path}" >&2
    exit "${status}"
  fi
done

if [[ "${evidence_incomplete}" == true ]]; then
  echo "one or more session evidence packs are incomplete; paper validation is not cleared" >&2
  exit 12
fi

# Validate only once the manifest can actually satisfy the requirement.
# `validate_upstox_paper_sessions` fails with "fewer than required Upstox paper
# sessions" on a short manifest, so validating after every incremental run would
# exit 12 each day and give the operator no way to tell a real session failure
# from simply not being finished yet.
REQUIRED_SESSIONS="$(grep -o '"paper_validation_required_sessions"[[:space:]]*:[[:space:]]*[0-9]*' "${CONFIG_PATH}" | grep -o '[0-9]*$' || true)"
REQUIRED_SESSIONS="${REQUIRED_SESSIONS:-5}"
recorded="$(wc -l < "${MANIFEST}")"
if [[ "${recorded}" -lt "${REQUIRED_SESSIONS}" ]]; then
  echo "recorded ${recorded}/${REQUIRED_SESSIONS} sessions in ${MANIFEST}; run again on the next trading day." >&2
  echo "final validation is deferred until the manifest holds ${REQUIRED_SESSIONS} sessions." >&2
  exit 0
fi

"${BIN_DIR}/trading_firm" --config="${CONFIG_PATH}" --validate-upstox-paper-manifest "${MANIFEST}"
