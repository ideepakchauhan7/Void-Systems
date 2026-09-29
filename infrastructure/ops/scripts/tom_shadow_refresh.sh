#!/usr/bin/env bash
# A17 turn-of-month shadow ledger (MFT-149): refresh NIFTY 50 daily candles, then
# record forward windows. Research only, no orders. Run by
# void-tom-shadow-ledger.timer (weekdays 16:30 IST).
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PYTHONPATH=research:intelligence
PY=.venv/bin/python
"$PY" research/data/research/intraday_backfill.py --instrument-keys "NSE_INDEX|Nifty 50" \
  --unit days --interval 1 --start "$(date -d '-14 days' +%F)" --end "$(date +%F)"
"$PY" research/data/research/tom_shadow_ledger.py
