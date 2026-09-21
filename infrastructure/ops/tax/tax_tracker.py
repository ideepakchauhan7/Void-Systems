#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import load_internal_fills, log_agent, price_value, qty_value, side_value, telegram_send
from data.research.india_costs import costs_for_fills


IST = ZoneInfo("Asia/Kolkata")
AGENT = "tax_tracker"


def classify(row: dict) -> str:
    instrument = str(row.get("symbol") or row.get("instrument_key") or "")
    product = str(row.get("product") or row.get("product_type") or "").upper()
    if "_FO|" in instrument or product in {"F", "FO", "FUT", "OPT"}:
        return "FNO_BUSINESS"
    if product in {"D", "DELIVERY", "CNC"}:
        return "EQUITY_DELIVERY_STCG_PENDING"
    return "INTRADAY_EQUITY_SPECULATIVE"


def run_tracker() -> dict:
    now = datetime.now(IST)
    year = now.year
    fills = load_internal_fills()
    # MFT-048: costs_for_fills is the canonical cost model (mirrors
    # void-systems/markets/strategies/costs/india_transaction_costs.h); this used to call
    # firm_management.transaction_costs(), a second, hardcoded, drifting rate
    # table. order_key groups by order id so brokerage is charged once per
    # order rather than once per fill; rows with no id are their own order,
    # matching the old function's fallback exactly.
    costs = costs_for_fills(
        (row.get("order_id") or row.get("cl_ord_id") or i, side_value(row), qty_value(row) * price_value(row))
        for i, row in enumerate(fills)
    )
    by_product = defaultdict(lambda: {"turnover": 0.0, "buy_value": 0.0, "sell_value": 0.0, "fills": 0})
    for row in fills:
        value = qty_value(row) * price_value(row)
        bucket = classify(row)
        by_product[bucket]["turnover"] += value
        by_product[bucket]["fills"] += 1
        if side_value(row) == "BUY":
            by_product[bucket]["buy_value"] += value
        elif side_value(row) == "SELL":
            by_product[bucket]["sell_value"] += value

    out_dir = Path("void-systems/research/data/tax")
    out_dir.mkdir(parents=True, exist_ok=True)
    record_path = out_dir / f"tax_records_{year}.csv"
    exists = record_path.exists()
    with record_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["date", "product", "fills", "buy_value", "sell_value", "turnover", "stt", "brokerage", "total_costs", "net_realized_pnl"],
        )
        if not exists:
            writer.writeheader()
        for product, row in sorted(by_product.items()):
            writer.writerow({
                "date": now.strftime("%Y-%m-%d"),
                "product": product,
                "fills": row["fills"],
                "buy_value": round(row["buy_value"], 2),
                "sell_value": round(row["sell_value"], 2),
                "turnover": round(row["turnover"], 2),
                "stt": round(costs["stt"], 2),
                "brokerage": round(costs["brokerage"], 2),
                "total_costs": round(costs["total"], 2),
                "net_realized_pnl": round(-costs["total"], 2),
            })
    summary = {
        "date": now.strftime("%Y-%m-%d"),
        "year": year,
        "record_path": str(record_path),
        "products": dict(by_product),
        "costs": costs,
        "itr_classification": {
            "FNO_BUSINESS": "business_income",
            "INTRADAY_EQUITY_SPECULATIVE": "speculative_business_income",
            "EQUITY_DELIVERY_STCG_PENDING": "capital_gains_by_holding_period",
        },
    }
    Path(f"void-systems/intelligence/agents/reports/tax_{now.strftime('%Y%m%d')}.json").write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    log_agent(AGENT, "INFO", "tax_tracker_complete", record_path=str(record_path), fills=len(fills))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    summary = run_tracker()
    if not args.test and datetime.now(IST).day == 1:
        import asyncio

        asyncio.run(telegram_send(f"Tax Summary {summary['date']}: records updated at {summary['record_path']}", "INFO"))
    print(json.dumps({"ok": True, "record_path": summary["record_path"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
