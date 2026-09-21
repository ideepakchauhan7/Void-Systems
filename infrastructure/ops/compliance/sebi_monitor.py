#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.config_manager import ConfigManager  # noqa: E402
from agents.shared.firm_management import api_snapshot, log_agent, price_value, qty_value, safe_float, side_value, telegram_send, load_internal_fills, write_report  # noqa: E402
from data.research.india_costs import costs_for_fills  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
AGENT = "sebi_monitor"


async def fetch_ban_list() -> tuple[list[str], str]:
    if os.getenv("AGENT_TEST_MODE") == "true":
        return [], "test_mode"
    try:
        import requests

        url = "https://www.nseindia.com/api/fo-underlyings-scrips-in-ban-period"
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=15)
        if response.status_code >= 400:
            return [], f"http_{response.status_code}"
        doc = response.json()
        rows = doc.get("data") if isinstance(doc, dict) else doc
        banned = []
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    banned.append(str(row.get("symbol") or row.get("underlying") or row.get("name") or "").upper())
                else:
                    banned.append(str(row).upper())
        return [x for x in banned if x], ""
    except Exception as exc:
        return [], str(exc)[:200]


async def run_monitor() -> dict:
    snapshot = await api_snapshot()
    positions_doc = snapshot.get("positions", {})
    positions = positions_doc.get("positions", positions_doc if isinstance(positions_doc, list) else [])
    if not isinstance(positions, list):
        positions = []
    banned, ban_error = await fetch_ban_list()
    # MFT-048: costs_for_fills is the canonical cost model, replacing
    # firm_management.transaction_costs()'s hardcoded, drifting rate table.
    # Only turnover is consumed below, but the full breakdown is computed
    # consistently with every other cost-aware report on this desk.
    fills = load_internal_fills()
    costs = costs_for_fills(
        (row.get("order_id") or row.get("cl_ord_id") or i, side_value(row), qty_value(row) * price_value(row))
        for i, row in enumerate(fills)
    )
    cfg = ConfigManager().read()
    annual_turnover = safe_float(cfg.get("annual_turnover", 0.0)) + costs["turnover"]
    issues = []
    for pos in positions:
        inst = str(pos.get("instrument_key") or pos.get("symbol") or "").upper()
        value = abs(safe_float(pos.get("value") or pos.get("notional") or pos.get("market_value")))
        if "NIFTY" in inst and value > 0.8 * 1800e7:
            issues.append({"severity": "WARNING", "type": "index_limit", "instrument": inst, "value": value})
        if "BANKNIFTY" in inst and value > 0.8 * 900e7:
            issues.append({"severity": "WARNING", "type": "banknifty_limit", "instrument": inst, "value": value})
        if any(b in inst for b in banned):
            issues.append({"severity": "CRITICAL", "type": "fo_ban_position", "instrument": inst})
    if annual_turnover > 10e7:
        issues.append({"severity": "INFO", "type": "tax_audit_threshold_watch", "annual_turnover": annual_turnover})
    report = {
        "date": datetime.now(IST).strftime("%Y-%m-%d"),
        "generated_at": datetime.now(IST).isoformat(),
        "positions_checked": len(positions),
        "ban_list_count": len(banned),
        "ban_list_error": ban_error,
        "annual_turnover_estimate": annual_turnover,
        "issues": issues,
        "status": "CRITICAL" if any(i["severity"] == "CRITICAL" for i in issues) else ("WARNING" if issues else "CLEAN"),
    }
    path = write_report(f"void-systems/intelligence/agents/reports/compliance_{datetime.now(IST).strftime('%Y%m%d')}.json", report)
    log_agent(AGENT, "INFO", "sebi_monitor_complete", status=report["status"], issues=len(issues), report=str(path))
    if not os.getenv("AGENT_TEST_MODE"):
        await telegram_send(f"Compliance {report['status']}: issues={len(issues)} ban_list={len(banned)}", "CRITICAL" if report["status"] == "CRITICAL" else "INFO")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    report = asyncio.run(run_monitor())
    print(json.dumps({"ok": True, "status": report["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
