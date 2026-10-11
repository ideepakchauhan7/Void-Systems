#!/usr/bin/env python3
"""Measure MFT-102's `pnl_reconciled` for one paper session instead of defaulting it.

Two independent records the engine leaves behind must agree:

1. Fills. The order journal (``order_fill_journal_path``, event "fill") and
   ``<log_dir>/trades.log`` (event "fill", side joined from "order_accepted") must
   hold the same fills per client order id: quantity, price and side.
2. Realized P&L. The engine's shutdown amount and, when present, last
   ``pnl_update.realized_paise`` must equal restored delivery history plus a
   recomputation from this session's journal fills: FIFO gross realized
   (``pnl_engine.h::apply_fifo_locked``, no lot multiplier) minus exactly the fees
   ``execution_gateway.h`` charges in paper -- ``brokerage_per_executed_order`` x
   (1 + GST) once per order, plus the statutory stack of the fill's product
   excluding its brokerage: equity-delivery for a DELIVERY fill, equity-intraday
   otherwise (MFT-159; until then paper charged intraday rates on every fill).
3. Total P&L. Remaining journal lots are marked from the final recorded market
   snapshot and compared with the engine's shutdown realized + unrealized total.
   Missing marks leave this check incomplete.
4. Economic daily P&L (when --eod-dir is given). Change in marked book value
   since the preceding EOD, plus fill cash flows and less independently costed
   fees, is compared with the change in archived engine total P&L. Missing or
   nonadjacent EOD snapshots leave this check incomplete.

A campaign journal spans several sessions (MFT-143). When the session's
system.log records its startup, only journal fills inside the session window are
this session's, and the FIFO starts from the lots the engine logged as restored
(``journal_position_restored``), exactly as ``restore_positions`` rebuilt them.
Earlier delivery gains and journaled fees are included in restored realized P&L.

Exit 0 when reconciled, 1 when not, 2 when the inputs are missing. Writes
``pnl_reconciliation.json`` beside the journal.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys
import time
from collections import deque
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))

from data.research.india_costs import InstrumentClass, one_side, rates_for  # noqa: E402

PAPER_CLASS = InstrumentClass.EQUITY_INTRADAY  # what execution_gateway.h charges a non-delivery fill
MARK_MAX_AGE_NS = 5 * 60 * 1_000_000_000


def cost_class(product: str) -> InstrumentClass:
    return InstrumentClass.EQUITY_DELIVERY if product == "DELIVERY" else PAPER_CLASS


def llround(x: float) -> int:
    """C++ std::llround: halves round away from zero (Python's round() is banker's)."""
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def strict_jsonl(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("non-object journal row")
    return rows


def journal_fills(rows: list[dict], lo: float = 0, hi: float = math.inf) -> list[dict]:
    return [{"id": int(r["client_order_id"]), "symbol": str(r.get("symbol")), "side": str(r.get("side")),
             "qty": int(r.get("fill_qty", 0)), "price": int(r.get("fill_price", 0)),
             "product": str(r.get("product", ""))}
            for r in rows if r.get("event") == "fill" and lo <= int(r.get("ts_wall_ns", 0)) <= hi]


def session_window(system_log: Path) -> tuple[float, float, dict[str, tuple[int, int]]]:
    """(start, end, restored lots) from the engine's system.log; the whole journal if absent."""
    rows = jsonl(system_log) if system_log.is_file() else []
    starts = [int(r["ts_wall_ns"]) for r in rows if r.get("event") == "startup" and "ts_wall_ns" in r]
    if not starts:
        return 0, math.inf, {}
    ends = [int(r["ts_wall_ns"]) for r in rows if r.get("event") == "shutdown" and "ts_wall_ns" in r]
    restored = {str(r["symbol"]): (int(r["qty"]), int(r["avg_price_paise"]))
                for r in rows if r.get("event") == "journal_position_restored"}
    return min(starts), (max(ends) if ends else math.inf), restored


def trades_log(rows: list[dict]) -> tuple[list[dict], int | None]:
    side = {int(r["cl_ord_id"]): str(r.get("side")) for r in rows if r.get("event") == "order_accepted" and "cl_ord_id" in r}
    fills = [{"id": int(r["cl_ord_id"]), "symbol": str(r.get("symbol")), "side": side.get(int(r["cl_ord_id"]), "UNKNOWN"),
              "qty": int(r.get("qty", 0)), "price": int(r.get("price_paise", 0))}
             for r in rows if r.get("event") == "fill" and "cl_ord_id" in r]
    pnl = [r for r in rows if r.get("event") == "pnl_update" and "realized_paise" in r]
    return fills, (int(pnl[-1]["realized_paise"]) if pnl else None)


def fill_fee_paise(fill: dict, brokerage_rupees: float, charged: set[int]) -> int:
    cls = cost_class(fill.get("product", ""))
    gst = rates_for(cls).gst_rate
    fee = 0
    if fill["id"] not in charged:
        charged.add(fill["id"])
        fee += llround(llround(brokerage_rupees * 100) * (1.0 + gst))
    stat = one_side(float(fill["price"] * fill["qty"]), fill["side"] == "SELL", cls)
    return fee + llround(stat.total - stat.brokerage * (1.0 + gst))


def recompute_realized(fills: list[dict], brokerage_rupees: float,
                       opening: dict[str, tuple[int, int]] | None = None,
                       open_lots: dict[str, deque] | None = None) -> int:
    """Realized paise exactly as the paper engine books it (see module docstring).
    `opening` is symbol -> (qty, avg price paise) restored at session start."""
    lots: dict[str, deque] = {s: deque([(q, px)]) for s, (q, px) in (opening or {}).items() if q}
    charged: set[int] = set()
    realized = 0
    for f in fills:
        realized -= fill_fee_paise(f, brokerage_rupees, charged)
        book = lots.setdefault(f["symbol"], deque())
        remaining = f["qty"] if f["side"] == "BUY" else -f["qty"]
        while remaining and book and (remaining > 0) != (book[0][0] > 0):
            lot_qty, lot_price = book[0]
            close = min(abs(remaining), abs(lot_qty))
            direction = 1 if lot_qty > 0 else -1
            realized += (f["price"] - lot_price) * close * direction
            lot_qty -= direction * close
            remaining += close if remaining < 0 else -close
            if lot_qty == 0:
                book.popleft()
            else:
                book[0] = (lot_qty, lot_price)
        if remaining:
            book.append((remaining, f["price"]))
    if open_lots is not None:
        open_lots.update({symbol: book for symbol, book in lots.items() if book})
    return realized


def prior_delivery_realized(rows: list[dict], startup_ns: int) -> int:
    """Rebuild delivery gains and journaled fees that the engine restores at startup."""
    if not startup_ns:
        return 0
    positions: dict[str, tuple[int, int, str]] = {}
    realized = 0
    for row in rows:
        if int(row.get("ts_wall_ns") or 0) >= startup_ns:
            continue
        if row.get("event") == "pnl_fee" and row.get("product") == "DELIVERY":
            realized -= int(row["fee_paise"])
        if row.get("event") != "fill":
            continue
        symbol = str(row["symbol"])
        signed = int(row["fill_qty"]) * (1 if row["side"] == "BUY" else -1)
        price = int(row["fill_price"])
        before, average, product = positions.get(symbol, (0, 0, ""))
        after = before + signed
        if before and (before > 0) != (signed > 0) and product == "DELIVERY":
            realized += (price - average) * min(abs(before), abs(signed)) * (1 if before > 0 else -1)
        if not after:
            positions.pop(symbol, None)
        elif not before or (before > 0) != (after > 0):
            positions[symbol] = (after, price, str(row.get("product", "")))
        elif (before > 0) == (signed > 0):
            positions[symbol] = (after, (average * abs(before) + price * abs(signed)) // abs(after), product)
    return realized


def recorded_marks(path: Path, symbols: set[str], shutdown_ns: int) -> dict[str, int]:
    """Last valid recorded book snapshot per open symbol, in integer paise."""
    latest: dict[str, dict] = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                return {}  # a broken recording cannot certify final marks
            if not isinstance(row, dict):
                return {}
            symbol = row.get("symbol")
            if symbol in symbols and row.get("type") in {"snapshot", "update"}:
                latest[symbol] = row
    marks: dict[str, int] = {}
    for symbol in symbols:
        row = latest.get(symbol, {})
        try:
            tick_ns = int(row.get("ts_ns", 0))
        except (TypeError, ValueError):
            continue
        if row.get("type") != "snapshot" or not 0 <= shutdown_ns - tick_ns <= MARK_MAX_AGE_NS:
            continue  # an update after the snapshot or a stale/missing mark is incomplete
        try:
            bid_price = Decimal(str(row["bids"][0][0])) * 100
            ask_price = Decimal(str(row["asks"][0][0])) * 100
        except (IndexError, KeyError, TypeError, ValueError, InvalidOperation):
            continue
        if bid_price != bid_price.to_integral_value() or ask_price != ask_price.to_integral_value():
            continue
        bid, ask = int(bid_price), int(ask_price)
        if 0 < bid < ask:
            marks[symbol] = (bid + ask) // 2
    return marks


def eod_pnl_snapshot(path: Path) -> tuple[int, dict[str, tuple[int, int]]]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    total = int(doc["total_pnl_paise"])
    positions: dict[str, tuple[int, int]] = {}
    for symbol, row in doc["by_symbol"].items():
        qty = int(row["net_qty"])
        if not qty:
            continue
        price = Decimal(str(row["mark_price"])) * 100
        if price <= 0 or price != price.to_integral_value():
            raise ValueError(f"invalid EOD mark for {symbol}")
        positions[symbol] = (qty, int(price))
    return total, positions


def economic_daily_pnl(journal_rows: list[dict], shutdown: dict, config: dict, eod_dir: Path) -> dict:
    """Independent change in marked book value since the previous EOD snapshot."""
    date = datetime.fromtimestamp(int(shutdown["ts_wall_ns"]) / 1e9, ZoneInfo("Asia/Kolkata")).strftime("%Y%m%d")
    current = eod_dir / f"pnl_{date}.json"
    archive = eod_dir.parent.glob("*/pnl_????????.json") if eod_dir.name == date else eod_dir.glob("pnl_????????.json")
    previous = sorted((p for p in archive if p.name < current.name), key=lambda p: p.name)
    if not current.is_file():
        return {"economic_daily_status": "incomplete", "economic_daily_reason": "missing_current_eod_snapshot"}
    try:
        current_date = datetime.strptime(date, "%Y%m%d").date()
        current_total, current_positions = eod_pnl_snapshot(current)
        if previous:
            prior = previous[-1]
            prior_date = datetime.strptime(prior.stem[4:], "%Y%m%d").date()
            # shortcut: require the immediately preceding weekday; holidays need an explicit session calendar.
            expected_prior = current_date - timedelta(days=3 if current_date.weekday() == 0 else 1)
            if current_date.weekday() > 4 or prior_date != expected_prior:
                raise ValueError("previous EOD snapshot is not the preceding weekday")
            prior_total, prior_positions = eod_pnl_snapshot(prior)
        else:
            prior_date = None
            prior_total, prior_positions = 0, {}
    except (OSError, AttributeError, KeyError, TypeError, ValueError, InvalidOperation) as exc:
        return {"economic_daily_status": "incomplete", "economic_daily_reason": f"invalid_eod_snapshot: {exc}"}
    midnight_ns = int(datetime.combine(current_date, datetime.min.time(), ZoneInfo("Asia/Kolkata")).timestamp() * 1e9)
    snapshot_end_ns = current.stat().st_mtime_ns
    if not midnight_ns <= snapshot_end_ns <= int(shutdown["ts_wall_ns"]):
        return {"economic_daily_status": "incomplete", "economic_daily_reason": "EOD_snapshot_time_outside_session"}
    for row in journal_rows:
        if row.get("event") in {"fill", "pnl_fee"}:
            try:
                if int(row["ts_wall_ns"]) <= 0:
                    raise ValueError("nonpositive timestamp")
            except (KeyError, TypeError, ValueError):
                return {"economic_daily_status": "incomplete", "economic_daily_reason": "untimed_journal_event"}
    if prior_date is None:
        if any(r.get("event") in {"fill", "pnl_fee"} and int(r.get("ts_wall_ns") or 0) < midnight_ns
               for r in journal_rows):
            return {"economic_daily_status": "incomplete", "economic_daily_reason": "missing_previous_eod_for_existing_history"}
    else:
        preceding_midnight_ns = int(datetime.combine(prior_date + timedelta(days=1), datetime.min.time(), ZoneInfo("Asia/Kolkata")).timestamp() * 1e9)
        if any(r.get("event") == "fill" and preceding_midnight_ns <= int(r.get("ts_wall_ns") or 0) < midnight_ns
               for r in journal_rows):
            return {"economic_daily_status": "incomplete", "economic_daily_reason": "intervening_unattributed_fill"}
    try:
        today_rows = [r for r in journal_rows if r.get("event") == "fill" and
                      midnight_ns <= int(r.get("ts_wall_ns") or 0) <= snapshot_end_ns]
        fills = journal_fills(today_rows)
    except (KeyError, TypeError, ValueError) as exc:
        return {"economic_daily_status": "incomplete", "economic_daily_reason": f"invalid_journal_fill: {exc}"}
    if any(not r.get("product") or not r.get("ts_wall_ns") for r in today_rows):
        return {"economic_daily_status": "incomplete", "economic_daily_reason": "missing_fill_product_or_timestamp"}
    if any(f["side"] not in {"BUY", "SELL"} or f["qty"] <= 0 or f["price"] <= 0 for f in fills):
        return {"economic_daily_status": "incomplete", "economic_daily_reason": "invalid_day_fill"}
    expected_qty = collections.Counter({s: qty for s, (qty, _) in prior_positions.items()})
    cashflow = 0
    charged: set[int] = set()
    fees = 0
    try:
        for fill in fills:
            sign = 1 if fill["side"] == "BUY" else -1
            expected_qty[fill["symbol"]] += sign * fill["qty"]
            cashflow -= sign * fill["qty"] * fill["price"]
            fees += fill_fee_paise(fill, float(config.get("brokerage_per_executed_order", 20.0)), charged)
    except (KeyError, TypeError, ValueError) as exc:
        return {"economic_daily_status": "incomplete", "economic_daily_reason": f"invalid_fill_cost: {exc}"}
    end_qty = {s: qty for s, (qty, _) in current_positions.items()}
    if {s: q for s, q in expected_qty.items() if q} != end_qty:
        if prior_date is None:
            return {"economic_daily_status": "incomplete", "economic_daily_reason": "unexplained_opening_position_without_prior_eod"}
        return {"economic_daily_status": "breach", "economic_daily_reason": "journal_fills_do_not_bridge_EOD_positions"}
    start_value = sum(qty * mark for qty, mark in prior_positions.values())
    end_value = sum(qty * mark for qty, mark in current_positions.values())
    independent = end_value - start_value + cashflow - fees
    engine = current_total - prior_total
    return {"economic_daily_status": "clean" if abs(independent - engine) <= 1 else "breach",
            "economic_daily_pnl_reconciled": abs(independent - engine) <= 1,
            "independent_daily_paise": independent, "engine_daily_change_paise": engine,
            "economic_daily_difference_paise": independent - engine,
            "economic_daily_period": f"{prior_date.isoformat() if prior_date else 'flat_open'}_to_{current_date.isoformat()}_close",
            "economic_daily_fills": len(fills), "economic_daily_fees_paise": fees,
            "economic_daily_mark_source": "engine EOD by_symbol marks; P&L arithmetic independent",
            "economic_daily_snapshot_end_ns": snapshot_end_ns,
            "economic_daily_tolerance_paise": 1}


def reconcile(config_path: Path, eod_dir: Path | None = None) -> dict:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    journal = ROOT / str(cfg.get("order_fill_journal_path") or "runtime/order_fill_journal.jsonl")
    trades = ROOT / str(cfg.get("log_dir") or "logs") / "trades.log"
    missing = [str(p) for p in (journal, trades) if not p.is_file()]
    if missing:
        return {"pnl_reconciled": False, "error": f"missing input: {', '.join(missing)}"}

    system_log = trades.parent / "system.log"
    if not system_log.is_file():
        return {"pnl_reconciled": False, "error": f"missing input: {system_log}"}
    system_rows = jsonl(system_log)
    shutdowns = [r for r in system_rows if r.get("event") == "shutdown" and
                 "realized_paise" in r and "unrealized_paise" in r and "ts_ns" in r and "ts_wall_ns" in r]
    if not shutdowns:
        return {"pnl_reconciled": False, "error": "missing final engine P&L in system.log"}
    shutdown = shutdowns[-1]
    lo, hi, restored = session_window(system_log)
    try:
        journal_rows = strict_jsonl(journal) if eod_dir is not None else jsonl(journal)
    except (OSError, ValueError) as exc:
        return {"pnl_reconciled": False, "error": f"invalid order journal: {exc}"}
    j_fills = journal_fills(journal_rows, lo, hi)
    t_fills, engine_realized = trades_log(jsonl(trades))
    key = lambda f: (f["id"], f["side"], f["qty"], f["price"])  # noqa: E731
    only_journal = sorted(set(map(key, j_fills)) - set(map(key, t_fills)))
    only_trades = sorted(set(map(key, t_fills)) - set(map(key, j_fills)))
    fills_match = not only_journal and not only_trades and len(j_fills) == len(t_fills)

    open_lots: dict[str, deque] = {}
    restored_realized = prior_delivery_realized(journal_rows, int(lo))
    recomputed = restored_realized + recompute_realized(
        j_fills, float(cfg.get("brokerage_per_executed_order", 20.0)), restored, open_lots)
    symbols = set(open_lots)
    date = datetime.fromtimestamp(int(shutdown["ts_wall_ns"]) / 1e9, ZoneInfo("Asia/Kolkata")).strftime("%Y%m%d")
    ticks = ROOT / str(cfg.get("market_data_recording_dir") or "research/data/market_data/live_ticks") / date / "ticks.jsonl"
    marks = recorded_marks(ticks, symbols, int(shutdown["ts_ns"])) if symbols and ticks.is_file() else {}
    missing_marks = sorted(symbols - marks.keys())
    incomplete_reasons = []
    if missing_marks:
        incomplete_reasons.append("missing_or_stale_recorded_marks")
    recomputed_unrealized = sum((marks[s] - price) * abs(qty) * (1 if qty > 0 else -1)
                                for s, book in open_lots.items() if s in marks for qty, price in book)
    engine_daily = int(shutdown["realized_paise"]) + int(shutdown["unrealized_paise"])
    recomputed_daily = recomputed + recomputed_unrealized
    pnl_match = abs(int(shutdown["realized_paise"]) - recomputed) <= 1
    if engine_realized is None:
        pnl_match = pnl_match and not j_fills  # no fills needs no pnl_update
    else:
        pnl_match = pnl_match and abs(engine_realized - recomputed) <= 1
    realized_match = bool(fills_match and pnl_match)
    daily_match = not incomplete_reasons and abs(engine_daily - recomputed_daily) <= 1
    status = ("breach" if not realized_match or (not incomplete_reasons and not daily_match)
              else "incomplete" if incomplete_reasons else "clean")
    result = {
        "pnl_reconciled": realized_match,  # existing MFT-102 fill/realized gate
        "daily_pnl_reconciled": bool(realized_match and daily_match),  # legacy total-P&L field without EOD snapshots
        "total_pnl_reconciled": bool(realized_match and daily_match),
        "status": status,
        "incomplete_reasons": incomplete_reasons,
        "fills_match": fills_match,
        "journal_fills": len(j_fills),
        "trades_log_fills": len(t_fills),
        "only_in_journal": only_journal,
        "only_in_trades_log": only_trades,
        "engine_realized_paise": engine_realized,
        "restored_realized_paise": restored_realized,
        "recomputed_realized_paise": recomputed,
        "engine_daily_paise": engine_daily,
        "recomputed_daily_paise": recomputed_daily if not incomplete_reasons else None,
        "engine_total_paise": engine_daily,
        "recomputed_total_paise": recomputed_daily if not incomplete_reasons else None,
        "recomputed_unrealized_paise": recomputed_unrealized if not incomplete_reasons else None,
        "mark_prices_paise": marks,
        "missing_marks": missing_marks,
        "mark_source": show(ticks),
        "tolerance_paise": 1,
        "fee_model": "paper gateway: brokerage x (1+GST) per order + the fill product's statutory stack "
                     "(equity_delivery for DELIVERY, equity_intraday otherwise)",
        "restored_positions": len(restored),
        "journal": show(journal),
        "trades_log": show(trades),
    }
    if eod_dir is not None:
        result.update(economic_daily_pnl(journal_rows, shutdown, cfg, eod_dir))
        result["daily_pnl_reconciled"] = result.get("economic_daily_pnl_reconciled", False)
        result["economic_daily_pnl_reconciled"] = result["daily_pnl_reconciled"]
        if result["economic_daily_status"] == "breach":
            result["status"] = "breach"
        elif result["economic_daily_status"] == "incomplete" and result["status"] == "clean":
            result["status"] = "incomplete"
    return result


def show(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def demo() -> None:
    """Self-check one BUY at 23,213.45 with the current fee model and a round trip."""
    one = [{"id": 1, "symbol": "X", "side": "BUY", "qty": 1, "price": 2321345}]
    assert recompute_realized(one, 20.0) == -2516, recompute_realized(one, 20.0)
    trip = one + [{"id": 2, "symbol": "X", "side": "SELL", "qty": 1, "price": 2321845}]
    fees_only = recompute_realized([dict(trip[0]), dict(trip[1], price=2321345)], 20.0)
    assert recompute_realized(trip, 20.0) - fees_only >= 500 - 1  # +₹5 gross, within a paisa of fee drift
    assert llround(2.5) == 3 and llround(-2.5) == -3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, help="the session config the engine ran with")
    parser.add_argument("--eod-dir", type=Path, help="archived EOD P&L snapshots for economic daily attribution")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if args.demo:
        demo()
        print("demo ok")
        return 0
    if not args.config:
        parser.error("--config is required")
    config = args.config if args.config.is_absolute() else ROOT / args.config
    eod_dir = args.eod_dir if args.eod_dir is None or args.eod_dir.is_absolute() else ROOT / args.eod_dir
    result = reconcile(config, eod_dir)
    if "journal" in result:  # ROOT / an absolute path is that absolute path
        (ROOT / result["journal"]).parent.joinpath("pnl_reconciliation.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8")
    alert_status = result.get("status") or ("incomplete" if "error" in result else None)
    if alert_status in {"breach", "incomplete"}:
        alert = {"ts_ns": time.time_ns(), "level": "ERROR" if alert_status == "breach" else "WARN",
                 "component": "paper_pnl_reconcile", "event": "independent_daily_pnl_" + alert_status,
                 "message": f"paper P&L {alert_status}: engine_total={result.get('engine_daily_paise')} "
                            f"independent_total={result.get('recomputed_daily_paise')} paise; "
                            f"reasons={result.get('incomplete_reasons', result.get('error'))}; "
                            f"economic_daily={result.get('economic_daily_status', 'not_requested')} "
                            f"difference={result.get('economic_daily_difference_paise')}"}
        alert_path = Path(os.getenv("VOID_SYSTEMS_ALERT_LOG", "logs/alerts.log"))
        alert_path.parent.mkdir(parents=True, exist_ok=True)
        with alert_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(alert, separators=(",", ":")) + "\n")
    print(json.dumps(result, separators=(",", ":")))
    if "error" in result:
        return 2
    status_ok = result.get("status") != "breach" if eod_dir is None else result.get("status") == "clean"
    return 0 if result["pnl_reconciled"] and status_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
