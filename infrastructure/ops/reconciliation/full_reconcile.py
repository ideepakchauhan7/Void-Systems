#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import (  # noqa: E402
    load_internal_fills,
    log_agent,
    price_value,
    qty_value,
    read_json,
    side_value,
    summarize_fills,
    symbol_value,
    telegram_send,
    write_report,
)
from agents.shared.config_manager import ConfigManager  # noqa: E402
from data.research.india_costs import InstrumentClass, costs_for_fills  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
AGENT = "full_reconcile"


def _broker_fills_from_doc(doc: Any) -> list[dict[str, Any]]:
    fills: list[dict[str, Any]] = []
    stack = [doc]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            status = str(item.get("status") or item.get("order_status") or item.get("trade_status") or "").lower()
            qty = qty_value(item)
            has_price = price_value(item) > 0
            if qty > 0 and (has_price or "fill" in status or "complete" in status or item.get("trade_id")):
                fills.append(item)
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return fills


def fetch_broker_fills() -> tuple[bool, list[dict[str, Any]], str]:
    if os.getenv("AGENT_TEST_MODE") == "true":
        return True, [], "test_mode"
    token = os.getenv("UPSTOX_ACCESS_TOKEN", "")
    if not token:
        return False, [], "missing_upstox_access_token"
    base = os.getenv("UPSTOX_API_BASE_URL") or os.getenv("UPSTOX_ACCOUNT_BASE_URL") or "https://api.upstox.com"
    url = f"{base.rstrip('/')}/v3/order/trades/get-trades-for-day"
    try:
        import requests

        response = requests.get(
            url,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=15,
        )
        if response.status_code >= 400:
            return False, [], f"http_{response.status_code}"
        return True, _broker_fills_from_doc(response.json()), ""
    except Exception as exc:
        return False, [], str(exc)[:200]


def gross_pnl_from_fills(fills: list[dict[str, Any]]) -> float:
    """Realized PnL from round-trip fills, FIFO-matched per symbol.

    Only closed round trips are realized (matching an opposite-side fill
    against the oldest open lot for that symbol); any leftover open
    quantity contributes 0 until it is later closed by an offsetting fill.
    """
    open_lots: dict[str, list[list[Any]]] = defaultdict(list)
    realized = 0.0
    for row in fills:
        qty = qty_value(row)
        price = price_value(row)
        side = side_value(row)
        symbol = symbol_value(row)
        if qty <= 0 or price <= 0 or side not in {"BUY", "SELL"}:
            continue
        lots = open_lots[symbol]
        remaining = qty
        while remaining > 0 and lots and lots[0][0] != side:
            lot_side, lot_qty, lot_price = lots[0]
            matched = min(remaining, lot_qty)
            if lot_side == "BUY":
                realized += matched * (price - lot_price)
            else:
                realized += matched * (lot_price - price)
            remaining -= matched
            if matched == lot_qty:
                lots.pop(0)
            else:
                lots[0][1] = lot_qty - matched
        if remaining > 0:
            lots.append([side, remaining, price])
    return realized


def _match_key(row: dict[str, Any]) -> str:
    order_id = str(row.get("order_id") or row.get("exchange_order_id") or row.get("cl_ord_id") or "")
    if order_id:
        return order_id
    return "|".join([symbol_value(row), side_value(row), str(qty_value(row)), f"{price_value(row):.2f}"])


# MFT-048: this desk's canonical statutory-cost model lives in exactly one
# place -- markets/strategies/costs/india_transaction_costs.h, mirrored in
# research/data/research/india_costs.py and cross-checked against the C++ binary by
# tests/unit/test_india_costs.py. This used to call
# agents.shared.firm_management.transaction_costs(), which hardcoded its own
# rate table missing the 2026-04-01 F&O STT hike and charging every fill at
# the equity-intraday rate regardless of instrument -- a second, silently
# drifting cost model computing net_pnl for this very report. _match_key is
# reused as the order-grouping key so brokerage is charged once per order,
# not once per fill, matching costs_for_fills' contract.
#
# MFT-051: each fill is costed at its product's class -- equity delivery for a
# DELIVERY fill, equity intraday otherwise -- the same rule execution_gateway.h
# applies in paper (paper_pnl_reconcile.cost_class). trades.log does not carry
# the product, so it comes from the order journal via `product_by_order`.
def cost_summary(fills: list[dict[str, Any]], product_by_order: dict[str, str] | None = None) -> dict[str, float]:
    products = product_by_order or {}
    by_class: dict[InstrumentClass, list[tuple[str, str, float]]] = defaultdict(list)
    for row in fills:
        key = _match_key(row)
        cls = InstrumentClass.EQUITY_DELIVERY if products.get(key) == "DELIVERY" else InstrumentClass.EQUITY_INTRADAY
        by_class[cls].append((key, side_value(row), qty_value(row) * price_value(row)))
    total: dict[str, float] = defaultdict(float)
    for cls, rows in by_class.items():
        for name, value in costs_for_fills(rows, cls).items():
            total[name] += value
    return dict(total) if total else costs_for_fills([])


def journal_products(path: Path | None) -> dict[str, str]:
    """client_order_id -> product from the order journal's fill rows (MFT-152)."""
    if path is None or not path.is_file():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("event") == "fill" and row.get("product"):
            out[str(row.get("client_order_id"))] = str(row["product"])
    return out


def reconcile(
    *,
    session_date: str | None = None,
    trades_log: Path = Path("logs/trades.log"),
    journal: Path | None = None,
    reports_dir: Path = Path("intelligence/agents/reports"),
) -> dict[str, Any]:
    today = datetime.now(IST).strftime("%Y%m%d")
    date_key = session_date or today
    fills = load_internal_fills(trades_log)
    if date_key == today:
        broker_available, broker_fills, broker_error = fetch_broker_fills()
    else:
        # get-trades-for-day returns only today's trades, so a past session
        # cannot be compared against the broker after the fact.
        broker_available, broker_fills, broker_error = False, [], "broker_trades_are_today_only"
    cfg = ConfigManager().read()
    paper_mode = bool(
        str(cfg.get("mode", "")).lower() == "paper"
        or cfg.get("paper_trade") is True
        or os.getenv("VOID_SYSTEMS_MODE", "").lower() == "paper"
        or os.getenv("AGENT_TEST_MODE") == "true"
    )
    broker_by_key = {_match_key(row): row for row in broker_fills}
    matched = 0
    unmatched: list[dict[str, Any]] = []
    field_mismatches: list[dict[str, Any]] = []
    for row in fills:
        key = _match_key(row)
        broker = broker_by_key.get(key)
        if not broker:
            unmatched.append({
                "order_id": key,
                "instrument": symbol_value(row),
                "side": side_value(row),
                "qty": qty_value(row),
                "price": price_value(row),
            })
            continue
        matched += 1
        checks = {
            "instrument": (symbol_value(row), symbol_value(broker)),
            "side": (side_value(row), side_value(broker)),
            "qty": (qty_value(row), qty_value(broker)),
            "price": (round(price_value(row), 2), round(price_value(broker), 2)),
        }
        for field, (local, remote) in checks.items():
            if field == "price":
                if abs(float(local) - float(remote)) <= 0.01:
                    continue
            elif local == remote:
                continue
            field_mismatches.append({"order_id": key, "field": field, "internal": local, "broker": remote})

    products = journal_products(journal)
    costs = cost_summary(fills, products)
    gross_pnl = gross_pnl_from_fills(fills)
    net_pnl = gross_pnl - costs["total"]
    paper_local_only = bool(paper_mode and fills and not broker_fills)
    status = "clean"
    if paper_local_only:
        status = "paper_local_only"
        unmatched = []
        field_mismatches = []
        broker_error = broker_error or "paper_mode_no_broker_fills_expected"
    elif unmatched or field_mismatches:
        status = "discrepancies"
    elif not broker_available:
        status = "local_only"

    report = {
        "date": f"{date_key[:4]}-{date_key[4:6]}-{date_key[6:]}",
        "generated_at": datetime.now(IST).isoformat(),
        "trades_log": str(trades_log),
        "journal": str(journal) if journal else None,
        "products_from_journal": len(products),
        "broker_available": broker_available,
        "broker_error": broker_error,
        "paper_mode": paper_mode,
        "total_fills": len(fills),
        "matched_fills": matched,
        "broker_fills": len(broker_fills),
        "unmatched_fills": unmatched[:500],
        "field_mismatches": field_mismatches[:500],
        "gross_pnl": gross_pnl,
        "total_costs": costs,
        "net_pnl": net_pnl,
        "fill_summary": summarize_fills(fills),
        "reconciliation_status": status,
        "action_required": status not in {"clean", "paper_local_only", "local_only"},
    }
    out = reports_dir / f"reconciliation_{date_key}.json"
    report["path"] = str(out)
    write_report(out, report)
    log_agent(AGENT, "INFO", "full_reconcile_complete", status=status, report=str(out))
    return report


async def _alert(report: dict[str, Any]) -> None:
    level = "CRITICAL" if report.get("action_required") else "INFO"
    await telegram_send(
        "Reconciliation {status}: fills={fills} matched={matched} broker={broker} net_pnl={net:.2f}".format(
            status=report.get("reconciliation_status"),
            fills=report.get("total_fills"),
            matched=report.get("matched_fills"),
            broker=report.get("broker_fills"),
            net=float(report.get("net_pnl") or 0.0),
        ),
        level,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--date", help="session date YYYYMMDD (default today); a past date skips the broker")
    parser.add_argument("--trades-log", type=Path, default=Path("logs/trades.log"))
    parser.add_argument("--journal", type=Path, help="order journal, for each fill's product")
    parser.add_argument("--no-alert", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    report = reconcile(session_date=args.date, trades_log=args.trades_log, journal=args.journal)
    if not (args.test or args.no_alert):
        import asyncio

        asyncio.run(_alert(report))
    print(json.dumps({"ok": True, "status": report["reconciliation_status"], "path": report["path"]}))
    return 0 if args.test or report["reconciliation_status"] in {"clean", "paper_local_only", "local_only"} else 12


if __name__ == "__main__":
    raise SystemExit(main())
