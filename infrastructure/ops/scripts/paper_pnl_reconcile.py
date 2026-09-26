#!/usr/bin/env python3
"""Measure MFT-102's `pnl_reconciled` for one paper session instead of defaulting it.

Two independent records the engine leaves behind must agree:

1. Fills. The order journal (``order_fill_journal_path``, event "fill") and
   ``<log_dir>/trades.log`` (event "fill", side joined from "order_accepted") must
   hold the same fills per client order id: quantity, price and side.
2. Realized P&L. The engine's last ``pnl_update.realized_paise`` in trades.log must
   equal a recomputation from the journal fills: FIFO gross realized
   (``pnl_engine.h::apply_fifo_locked``, no lot multiplier) minus exactly the fees
   ``execution_gateway.h`` charges in paper -- ``brokerage_per_executed_order`` x
   (1 + GST) once per order, plus the statutory stack of the fill's product
   excluding its brokerage: equity-delivery for a DELIVERY fill, equity-intraday
   otherwise (MFT-159; until then paper charged intraday rates on every fill).

A campaign journal spans several sessions (MFT-143). When the session's
system.log records its startup, only journal fills inside the session window are
this session's, and the FIFO starts from the lots the engine logged as restored
(``journal_position_restored``), exactly as ``restore_positions`` rebuilt them.

Exit 0 when reconciled, 1 when not, 2 when the inputs are missing. Writes
``pnl_reconciliation.json`` beside the journal.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))

from data.research.india_costs import InstrumentClass, one_side, rates_for  # noqa: E402

PAPER_CLASS = InstrumentClass.EQUITY_INTRADAY  # what execution_gateway.h charges a non-delivery fill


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


def recompute_realized(fills: list[dict], brokerage_rupees: float,
                       opening: dict[str, tuple[int, int]] | None = None) -> int:
    """Realized paise exactly as the paper engine books it (see module docstring).
    `opening` is symbol -> (qty, avg price paise) restored at session start."""
    lots: dict[str, deque] = {s: deque([(q, px)]) for s, (q, px) in (opening or {}).items() if q}
    charged: set[int] = set()
    realized = 0
    for f in fills:
        cls = cost_class(f.get("product", ""))
        gst = rates_for(cls).gst_rate
        brokerage_fee = llround(llround(brokerage_rupees * 100) * (1.0 + gst))
        if f["id"] not in charged and brokerage_fee > 0:
            charged.add(f["id"])
            realized -= brokerage_fee
        stat = one_side(float(f["price"] * f["qty"]), f["side"] == "SELL", cls)
        fee = llround(stat.total - stat.brokerage * (1.0 + gst))
        if fee > 0:
            realized -= fee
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
    return realized


def reconcile(config_path: Path) -> dict:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    journal = ROOT / str(cfg.get("order_fill_journal_path") or "runtime/order_fill_journal.jsonl")
    trades = ROOT / str(cfg.get("log_dir") or "logs") / "trades.log"
    missing = [str(p) for p in (journal, trades) if not p.is_file()]
    if missing:
        return {"pnl_reconciled": False, "error": f"missing input: {', '.join(missing)}"}

    lo, hi, restored = session_window(trades.parent / "system.log")
    j_fills = journal_fills(jsonl(journal), lo, hi)
    t_fills, engine_realized = trades_log(jsonl(trades))
    key = lambda f: (f["id"], f["side"], f["qty"], f["price"])  # noqa: E731
    only_journal = sorted(set(map(key, j_fills)) - set(map(key, t_fills)))
    only_trades = sorted(set(map(key, t_fills)) - set(map(key, j_fills)))
    fills_match = not only_journal and not only_trades and len(j_fills) == len(t_fills)

    recomputed = recompute_realized(j_fills, float(cfg.get("brokerage_per_executed_order", 20.0)), restored)
    if engine_realized is None:
        pnl_match = not j_fills  # no fills and no pnl_update is consistent; fills without one is not
    else:
        pnl_match = abs(engine_realized - recomputed) <= 1  # 1 paisa for float noise in the stack
    return {
        "pnl_reconciled": bool(fills_match and pnl_match),
        "fills_match": fills_match,
        "journal_fills": len(j_fills),
        "trades_log_fills": len(t_fills),
        "only_in_journal": only_journal,
        "only_in_trades_log": only_trades,
        "engine_realized_paise": engine_realized,
        "recomputed_realized_paise": recomputed,
        "fee_model": "paper gateway: brokerage x (1+GST) per order + the fill product's statutory stack "
                     "(equity_delivery for DELIVERY, equity_intraday otherwise)",
        "restored_positions": len(restored),
        "journal": show(journal),
        "trades_log": show(trades),
    }


def show(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def demo() -> None:
    """Self-check against the 2026-09-24 session: one BUY of 1 at 23,213.45 was booked
    by the engine as -2,514 paise; and a round trip nets gross P&L minus both legs' fees."""
    one = [{"id": 1, "symbol": "X", "side": "BUY", "qty": 1, "price": 2321345}]
    assert recompute_realized(one, 20.0) == -2514, recompute_realized(one, 20.0)
    trip = one + [{"id": 2, "symbol": "X", "side": "SELL", "qty": 1, "price": 2321845}]
    fees_only = recompute_realized([dict(trip[0]), dict(trip[1], price=2321345)], 20.0)
    assert recompute_realized(trip, 20.0) - fees_only >= 500 - 1  # +₹5 gross, within a paisa of fee drift
    assert llround(2.5) == 3 and llround(-2.5) == -3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, help="the session config the engine ran with")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if args.demo:
        demo()
        print("demo ok")
        return 0
    if not args.config:
        parser.error("--config is required")
    config = args.config if args.config.is_absolute() else ROOT / args.config
    result = reconcile(config)
    if "journal" in result:  # ROOT / an absolute path is that absolute path
        (ROOT / result["journal"]).parent.joinpath("pnl_reconciliation.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, separators=(",", ":")))
    if "error" in result:
        return 2
    return 0 if result["pnl_reconciled"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
