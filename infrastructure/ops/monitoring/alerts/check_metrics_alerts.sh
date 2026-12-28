#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../../.." && pwd)"
cd "${REPO_ROOT}"

# Make `agents`, `data` and `ops` importable. The venv has no .pth for this (see
# void_systems_paths.pth, which was never installed), so without it every script
# below fails on `import agents`.
export PYTHONPATH="${REPO_ROOT}/intelligence:${REPO_ROOT}/research:${REPO_ROOT}/infrastructure${PYTHONPATH:+:${PYTHONPATH}}"

source infrastructure/ops/scripts/common.sh
load_dotenv

METRICS_URL="${VOID_SYSTEMS_METRICS_URL:-http://127.0.0.1:${VOID_SYSTEMS_HEALTH_PORT:-18081}/metrics}"
RULES_PATH="${VOID_SYSTEMS_ALERT_RULES:-infrastructure/ops/monitoring/alerts/rules.json}"
STATE_PATH="${VOID_SYSTEMS_ALERT_STATE:-runtime/metrics_alert_state.json}"

require_file "${RULES_PATH}"
mkdir -p "$(dirname "${STATE_PATH}")"

metrics_text="$(curl -fsS --max-time 5 "${METRICS_URL}")"
alerts_file="$(mktemp runtime/metrics_alerts.XXXXXX)"

set +e
python3 - "${RULES_PATH}" "${STATE_PATH}" "${metrics_text}" > "${alerts_file}" <<'PY'
import json
import math
import re
import sys
import time
from pathlib import Path

rules_path, state_path, metrics_text = sys.argv[1:4]
rules = json.loads(Path(rules_path).read_text(encoding="utf-8"))
state_file = Path(state_path)
previous = {}
if state_file.exists():
    try:
        previous = json.loads(state_file.read_text(encoding="utf-8"))
    except Exception:
        previous = {}

def metric(name, default=0.0):
    pattern = re.compile(r"^" + re.escape(name) + r"(?:\{[^}]*\})?\s+([-+0-9.eE]+)$")
    values = []
    for line in metrics_text.splitlines():
        m = pattern.match(line.strip())
        if m:
            try:
                values.append(float(m.group(1)))
            except ValueError:
                pass
    return values[-1] if values else default

def metric_labeled(name, label_name, label_value):
    pattern = re.compile(r"^" + re.escape(name) + r"\{([^}]*)\}\s+([-+0-9.eE]+)$")
    out = []
    needle = f'{label_name}="{label_value}"'
    for line in metrics_text.splitlines():
        m = pattern.match(line.strip())
        if m and needle in m.group(1):
            try:
                out.append(float(m.group(2)))
            except ValueError:
                pass
    return out[-1] if out else 0.0

def histogram_p99(stage):
    buckets = []
    pattern = re.compile(r'^void_systems_latency_us_bucket\{([^}]*)\}\s+([-+0-9.eE]+)$')
    for line in metrics_text.splitlines():
        m = pattern.match(line.strip())
        if not m or f'stage="{stage}"' not in m.group(1):
            continue
        le = re.search(r'le="([^"]+)"', m.group(1))
        if not le:
            continue
        try:
            upper = float("inf") if le.group(1) == "+Inf" else float(le.group(1))
            count = float(m.group(2))
            buckets.append((upper, count))
        except ValueError:
            continue
    if not buckets or not any(math.isinf(upper) for upper, _ in buckets):
        return math.nan
    buckets.sort(key=lambda x: x[0])
    total = buckets[-1][1]
    if total <= 0:
        return 0.0
    threshold = total * 0.99
    for upper, count in buckets:
        if count >= threshold:
            return upper
    return buckets[-1][0]

alerts = []
required_metrics = (
    "void_systems_max_drawdown_paise", "void_systems_risk_locked",
    "void_systems_reconnects_total", "void_systems_book_gaps_total",
    "void_systems_stale_feed_events_total", "void_systems_dropped_messages_total",
)
missing = [name for name in required_metrics if not math.isfinite(metric(name, math.nan))]
if missing:
    alerts.append(("CRITICAL", f"required metrics missing or invalid: {', '.join(missing)}"))
drawdown = metric("void_systems_max_drawdown_paise")
if drawdown > float(rules.get("max_drawdown_paise", 0)):
    alerts.append(("CRITICAL", f"drawdown {drawdown:.0f} paise exceeds limit"))

risk_locked = metric("void_systems_risk_locked")
if rules.get("risk_locked_must_be_zero", True) and risk_locked > 0:
    alerts.append(("CRITICAL", "risk kill switch is locked"))

for name, limit_key, label in [
    ("void_systems_reconnects_total", "max_reconnect_delta", "feed reconnects"),
    ("void_systems_book_gaps_total", "max_book_gap_delta", "book gaps"),
    ("void_systems_stale_feed_events_total", "max_stale_feed_delta", "stale feed events"),
    ("void_systems_dropped_messages_total", "max_dropped_messages_delta", "dropped messages"),
]:
    current = metric(name)
    last = float(previous.get(name, 0 if name == "void_systems_dropped_messages_total" else current))
    delta = current - last
    if delta > float(rules.get(limit_key, 0)):
        alerts.append(("WARN", f"{label} increased by {delta:.0f}"))

latency_limit = float(rules.get("max_latency_p99_us", 0))
latency_slos = rules.get("latency_slo_p99_us", {})
missing_stages = []
for stage in ("feed_to_signal", "gateway", "end_to_end", "risk"):
    p99 = histogram_p99(stage)
    if not math.isfinite(p99):
        missing_stages.append(stage)
        alerts.append(("CRITICAL", f"{stage} latency metrics missing or invalid"))
        continue
    limit = float(latency_slos.get(stage, latency_limit))
    if limit > 0 and p99 > limit:
        alerts.append(("WARN", f"{stage} p99 latency bucket {p99:.0f}us exceeds {limit:.0f}us"))

next_state = {
    "ts_ns": time.time_ns(),
    "void_systems_reconnects_total": metric("void_systems_reconnects_total"),
    "void_systems_book_gaps_total": metric("void_systems_book_gaps_total"),
    "void_systems_stale_feed_events_total": metric("void_systems_stale_feed_events_total"),
    "void_systems_dropped_messages_total": metric("void_systems_dropped_messages_total"),
}
if not missing and not missing_stages:
    state_file.write_text(json.dumps(next_state, indent=2) + "\n", encoding="utf-8")

for severity, message in alerts:
    print(json.dumps({"severity": severity, "message": message}))

sys.exit(10 if any(a[0] == "CRITICAL" for a in alerts) else 0)
PY
rc=$?
set -e

if [[ -s "${alerts_file}" ]]; then
  while IFS= read -r line; do
    severity="$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["severity"])' <<< "${line}")"
    message="$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["message"])' <<< "${line}")"
    infrastructure/ops/monitoring/alerts/send_alert.sh "${severity}" "${message}" "metrics" || true
  done < "${alerts_file}"
fi

rm -f "${alerts_file}"
exit "${rc}"
