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

SEVERITY="${1:-INFO}"
MESSAGE="${2:-}"
COMPONENT="${3:-void-systems}"
ALERT_LOG="${VOID_SYSTEMS_ALERT_LOG:-logs/alerts.log}"

mkdir -p "$(dirname "${ALERT_LOG}")" runtime

python3 - "${ALERT_LOG}" "${SEVERITY}" "${COMPONENT}" "${MESSAGE}" <<'PY'
import json
import sys
import time

path, severity, component, message = sys.argv[1:5]
record = {
    "ts_ns": time.time_ns(),
    "level": severity,
    "component": component,
    "message": message,
}
with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps(record, separators=(",", ":")) + "\n")
PY

delivery_failed=0
alert_text="[${SEVERITY}] ${COMPONENT}: ${MESSAGE}"

if [[ -n "${TELEGRAM_BOT_TOKEN:-}" && -n "${TELEGRAM_CHAT_ID:-}" ]]; then
  if ! curl -fsS --max-time 5 \
      --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
      --data-urlencode "text=${alert_text}" \
      "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" >/dev/null; then
    delivery_failed=1
  fi
fi

email_to="${ALERT_EMAIL_TO:-${VOID_SYSTEMS_ALERT_EMAIL_TO:-}}"
email_from="${ALERT_EMAIL_FROM:-void-systems@localhost}"
smtp_url="${VOID_SYSTEMS_SMTP_URL:-${SMTP_URL:-}}"
smtp_user="${VOID_SYSTEMS_SMTP_USERNAME:-${SMTP_USERNAME:-}}"
smtp_password_env="${VOID_SYSTEMS_SMTP_PASSWORD_ENV:-VOID_SYSTEMS_SMTP_PASSWORD}"
smtp_password="${!smtp_password_env:-}"

if [[ -n "${email_to}" ]]; then
  if [[ -n "${smtp_url}" && -n "${smtp_password}" ]]; then
    payload="runtime/alert_email_$(date -u +%s%N).eml"
    {
      printf 'To: %s\r\n' "${email_to}"
      printf 'From: %s\r\n' "${email_from}"
      printf 'Subject: VOID SYSTEMS %s alert\r\n\r\n' "${SEVERITY}"
      printf '%s\r\n' "${alert_text}"
    } > "${payload}"
    if ! curl -fsS --max-time 10 \
        --url "${smtp_url}" \
        --user "${smtp_user}:${smtp_password}" \
        --mail-from "${email_from}" \
        --mail-rcpt "${email_to}" \
        --upload-file "${payload}" >/dev/null; then
      delivery_failed=1
    fi
    rm -f "${payload}"
  elif command -v sendmail >/dev/null 2>&1; then
    if ! {
      printf 'To: %s\n' "${email_to}"
      printf 'From: %s\n' "${email_from}"
      printf 'Subject: VOID SYSTEMS %s alert\n\n' "${SEVERITY}"
      printf '%s\n' "${alert_text}"
    } | sendmail -t; then
      delivery_failed=1
    fi
  else
    delivery_failed=1
  fi
fi

if [[ "${delivery_failed}" -ne 0 && "${ALERT_REQUIRE_DELIVERY:-false}" == "true" ]]; then
  exit 20
fi

exit 0
