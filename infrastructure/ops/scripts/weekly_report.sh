#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

TRADES_LOG="${VOID_SYSTEMS_TRADES_LOG:-logs/trades.log}"
REPORT_DIR="${VOID_SYSTEMS_WEEKLY_REPORT_DIR:-research/data/analytics/weekly}"
STAMP="$(date -u +%G-W%V)"
PDF_PATH="${REPORT_DIR}/weekly_report_${STAMP}.pdf"
JSON_PATH="${REPORT_DIR}/weekly_report_${STAMP}.json"

mkdir -p "${REPORT_DIR}"

"${PYTHON_BIN}" - "${TRADES_LOG}" "${PDF_PATH}" "${JSON_PATH}" "${STAMP}" <<'PY'
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

trades_log, pdf_path, json_path, stamp = sys.argv[1:5]

def read_json_lines(path):
    rows = []
    p = Path(path)
    if not p.exists():
        return rows
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    return rows

rows = read_json_lines(trades_log)
orders = [r for r in rows if r.get("event") == "order_accepted"]
fills = [r for r in rows if r.get("event") == "fill"]
pnl_updates = [r for r in rows if r.get("event") == "pnl_update"]

by_symbol = defaultdict(lambda: {"fills": 0, "qty": 0, "notional_paise": 0})
for fill in fills:
    symbol = fill.get("symbol", "UNKNOWN")
    qty = int(fill.get("qty", 0) or 0)
    price = int(fill.get("price_paise", 0) or 0)
    by_symbol[symbol]["fills"] += 1
    by_symbol[symbol]["qty"] += qty
    by_symbol[symbol]["notional_paise"] += qty * price

realized = [int(r.get("realized_paise", 0) or 0) for r in pnl_updates]
unrealized = [int(r.get("unrealized_paise", 0) or 0) for r in pnl_updates]
daily_like_pnl = realized[-1] + unrealized[-1] if realized or unrealized else 0
drawdown = 0
peak = -10**30
for value in realized:
    peak = max(peak, value)
    drawdown = max(drawdown, peak - value)

fill_rate = (len(fills) / len(orders)) if orders else 0.0
gross_notional = sum(v["notional_paise"] for v in by_symbol.values())
summary = {
    "ts_ns": time.time_ns(),
    "week": stamp,
    "orders": len(orders),
    "fills": len(fills),
    "fill_rate": fill_rate,
    "gross_notional_paise": gross_notional,
    "ending_realized_paise": realized[-1] if realized else 0,
    "ending_unrealized_paise": unrealized[-1] if unrealized else 0,
    "ending_total_pnl_paise": daily_like_pnl,
    "max_drawdown_paise": drawdown,
    "symbols": dict(sorted(by_symbol.items())),
}
Path(json_path).write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

lines = [
    "VOID SYSTEMS Weekly Performance Report",
    f"Week: {stamp}",
    f"Generated UTC ns: {summary['ts_ns']}",
    "",
    f"Orders: {summary['orders']}",
    f"Fills: {summary['fills']}",
    f"Fill rate: {summary['fill_rate']:.2%}",
    f"Gross notional: INR {summary['gross_notional_paise'] / 100:.2f}",
    f"Ending realized PnL: INR {summary['ending_realized_paise'] / 100:.2f}",
    f"Ending unrealized PnL: INR {summary['ending_unrealized_paise'] / 100:.2f}",
    f"Ending total PnL: INR {summary['ending_total_pnl_paise'] / 100:.2f}",
    f"Max drawdown: INR {summary['max_drawdown_paise'] / 100:.2f}",
    "",
    "Symbol attribution:",
]
for symbol, item in summary["symbols"].items():
    lines.append(f"  {symbol}: fills={item['fills']} qty={item['qty']} notional=INR {item['notional_paise'] / 100:.2f}")
if not summary["symbols"]:
    lines.append("  No fills recorded.")

def pdf_escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

content_lines = ["BT", "/F1 11 Tf", "50 780 Td", "14 TL"]
for line in lines:
    content_lines.append(f"({pdf_escape(line)}) Tj")
    content_lines.append("T*")
content_lines.append("ET")
content = "\n".join(content_lines).encode("latin-1", errors="replace")

objects = []
objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>")
objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")

pdf = bytearray(b"%PDF-1.4\n")
offsets = [0]
for i, obj in enumerate(objects, start=1):
    offsets.append(len(pdf))
    pdf.extend(f"{i} 0 obj\n".encode())
    pdf.extend(obj)
    pdf.extend(b"\nendobj\n")
xref = len(pdf)
pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode())
pdf.extend(b"0000000000 65535 f \n")
for offset in offsets[1:]:
    pdf.extend(f"{offset:010d} 00000 n \n".encode())
pdf.extend(f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())

Path(pdf_path).write_bytes(bytes(pdf))
PY

if [[ -n "${WEEKLY_REPORT_EMAIL_TO:-}" ]]; then
  if command -v mail >/dev/null 2>&1; then
    printf 'Weekly VOID SYSTEMS report attached: %s\n' "${PDF_PATH}" | \
      mail -s "VOID SYSTEMS weekly report ${STAMP}" -A "${PDF_PATH}" "${WEEKLY_REPORT_EMAIL_TO}"
  elif command -v mutt >/dev/null 2>&1; then
    printf 'Weekly VOID SYSTEMS report attached: %s\n' "${PDF_PATH}" | \
      mutt -s "VOID SYSTEMS weekly report ${STAMP}" -a "${PDF_PATH}" -- "${WEEKLY_REPORT_EMAIL_TO}"
  fi
fi

notify_event "INFO" "weekly report generated ${PDF_PATH}"
printf '%s\n' "${PDF_PATH}"
