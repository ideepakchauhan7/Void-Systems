#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

LOCAL_LOG="${VOID_SYSTEMS_TRADES_LOG:-logs/trades.log}"
OUT_DIR="${VOID_SYSTEMS_RECONCILE_DIR:-research/data/analytics/reconciliation}"
OUT_JSON="${OUT_DIR}/reconcile_$(date -u +%Y%m%d).json"
BROKER_JSON="${VOID_SYSTEMS_BROKER_ORDERS_JSON:-}"
REQUIRE_BROKER="${VOID_SYSTEMS_RECONCILE_REQUIRE_BROKER:-false}"
ACCOUNT_BASE_URL="${UPSTOX_ACCOUNT_BASE_URL:-https://api.upstox.com}"

mkdir -p "${OUT_DIR}" runtime

broker_tmp="$(mktemp runtime/upstox_orders.XXXXXX.json)"
broker_available=false

if [[ -n "${BROKER_JSON}" ]]; then
  require_file "${BROKER_JSON}"
  cp "${BROKER_JSON}" "${broker_tmp}"
  broker_available=true
elif [[ -n "${UPSTOX_ACCESS_TOKEN:-}" ]]; then
  if curl -fsS --max-time 15 \
      -H "Authorization: Bearer ${UPSTOX_ACCESS_TOKEN}" \
      -H "Accept: application/json" \
      "${ACCOUNT_BASE_URL%/}/v2/order/retrieve-all" > "${broker_tmp}"; then
    broker_available=true
  else
    printf '{"error":"upstox_order_retrieve_failed"}\n' > "${broker_tmp}"
  fi
else
  printf '{"error":"missing_upstox_access_token"}\n' > "${broker_tmp}"
fi

"${PYTHON_BIN}" - "${LOCAL_LOG}" "${broker_tmp}" "${OUT_JSON}" "${broker_available}" "${REQUIRE_BROKER}" <<'PY'
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

local_log, broker_path, out_path, broker_available, require_broker = sys.argv[1:6]
broker_available = broker_available == "true"
require_broker = require_broker == "true"

def paper_mode_enabled():
    cfg = {}
    cfg_path = Path("config.yaml")
    if cfg_path.exists():
        text = cfg_path.read_text(encoding="utf-8", errors="ignore")
        try:
            import yaml
            loaded = yaml.safe_load(text)
            cfg = loaded if isinstance(loaded, dict) else {}
        except Exception:
            try:
                loaded = json.loads(text)
                cfg = loaded if isinstance(loaded, dict) else {}
            except Exception:
                cfg = {}
    return (
        str(cfg.get("mode", "")).lower() == "paper"
        or cfg.get("paper_trade") is True
        or str(os.environ.get("VOID_SYSTEMS_MODE", "")).lower() == "paper"
        or str(os.environ.get("AGENT_TEST_MODE", "")).lower() == "true"
    )

def load_json_lines(path):
    rows = []
    p = Path(path)
    if not p.exists():
        return rows
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows

def side_value(row):
    side = str(row.get("side") or row.get("transaction_type") or row.get("order_side") or "").upper()
    if side in ("BUY", "B"):
        return "BUY"
    if side in ("SELL", "S"):
        return "SELL"
    return "UNKNOWN"

def symbol_value(row):
    return str(row.get("symbol") or row.get("instrument_token") or row.get("instrument_key") or row.get("trading_symbol") or "UNKNOWN")

def qty_value(row):
    for key in ("qty", "filled_quantity", "filled_qty", "quantity"):
        if key in row:
            try:
                return int(float(row[key]))
            except Exception:
                pass
    return 0

def price_paise_value(row):
    for key in ("price_paise",):
        if key in row:
            try:
                return int(float(row[key]))
            except Exception:
                pass
    for key in ("average_price", "avg_price", "price"):
        if key in row:
            try:
                return int(round(float(row[key]) * 100))
            except Exception:
                pass
    return 0

def summarize(rows):
    summary = defaultdict(lambda: {"buy_qty": 0, "sell_qty": 0, "buy_notional_paise": 0, "sell_notional_paise": 0, "fills": 0})
    for row in rows:
        symbol = symbol_value(row)
        side = side_value(row)
        qty = qty_value(row)
        price = price_paise_value(row)
        if qty <= 0:
            continue
        key = (symbol, side)
        summary[key]["fills"] += 1
        if side == "BUY":
            summary[key]["buy_qty"] += qty
            summary[key]["buy_notional_paise"] += qty * price
        elif side == "SELL":
            summary[key]["sell_qty"] += qty
            summary[key]["sell_notional_paise"] += qty * price
    return {f"{symbol}|{side}": value for (symbol, side), value in sorted(summary.items())}

local_rows = load_json_lines(local_log)
accepted_side_by_id = {}
local_fills = []
for row in local_rows:
    event = row.get("event")
    cl_id = row.get("cl_ord_id")
    if event == "order_accepted" and cl_id is not None:
        accepted_side_by_id[cl_id] = {
            "side": side_value(row),
            "symbol": symbol_value(row),
        }
    elif event == "fill":
        if cl_id in accepted_side_by_id:
            row = dict(row)
            row.setdefault("side", accepted_side_by_id[cl_id]["side"])
            row.setdefault("symbol", accepted_side_by_id[cl_id]["symbol"])
        local_fills.append(row)

broker_rows = []
broker_error = None
try:
    broker_doc = json.loads(Path(broker_path).read_text(encoding="utf-8"))
    stack = [broker_doc]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            status = str(item.get("status") or item.get("order_status") or "").lower()
            filled_qty = qty_value(item)
            if filled_qty > 0 and ("complete" in status or "filled" in status or item.get("average_price") is not None):
                broker_rows.append(item)
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
except Exception as exc:
    broker_error = str(exc)

local_summary = summarize(local_fills)
broker_summary = summarize(broker_rows)
differences = []
all_keys = sorted(set(local_summary) | set(broker_summary))
for key in all_keys:
    local = local_summary.get(key, {})
    broker = broker_summary.get(key, {})
    for field in ("buy_qty", "sell_qty", "buy_notional_paise", "sell_notional_paise"):
        if int(local.get(field, 0)) != int(broker.get(field, 0)):
            differences.append({
                "key": key,
                "field": field,
                "local": int(local.get(field, 0)),
                "broker": int(broker.get(field, 0)),
            })

paper_local_only = bool(paper_mode_enabled() and local_fills and not broker_rows)
status = "matched"
if paper_local_only:
    status = "paper_local_only"
    differences = []
    broker_error = broker_error or "paper_mode_no_broker_fills_expected"
elif not broker_available:
    status = "local_only"
elif differences:
    status = "mismatch"

report = {
    "ts_ns": time.time_ns(),
    "status": status,
    "local_log": local_log,
    "local_fill_count": len(local_fills),
    "broker_fill_count": len(broker_rows),
    "broker_available": broker_available,
    "broker_error": broker_error,
    "paper_mode": paper_mode_enabled(),
    "local_summary": local_summary,
    "broker_summary": broker_summary,
    "differences": differences,
}
Path(out_path).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

if require_broker and not broker_available:
    sys.exit(11)
if broker_available and differences and status != "paper_local_only":
    sys.exit(12)
PY
rc=$?
rm -f "${broker_tmp}"

if [[ "${rc}" -eq 0 ]]; then
  notify_event "INFO" "reconciliation complete ${OUT_JSON}"
else
  notify_event "WARN" "reconciliation produced nonzero status rc=${rc} ${OUT_JSON}"
fi

printf '%s\n' "${OUT_JSON}"
exit "${rc}"
