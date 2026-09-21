#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[4]))

from agents.shared.firm_management import log_agent, pctile, safe_float, safe_int, write_report  # noqa: E402
from agents.shared.utils import write_json  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
REPO_ROOT = Path(__file__).resolve().parents[4]
AGENT = "stat_arb_paper_eod"

REJECT_REASON_BY_INDEX = {
    0: "NONE",
    1: "KILL_SWITCH",
    2: "BAD_QUANTITY",
    3: "BAD_PRICE",
    4: "MAX_ORDER_SIZE",
    5: "MAX_OPEN_ORDERS",
    6: "POSITION_LIMIT",
    7: "PRICE_SANITY",
    8: "FAT_FINGER",
    9: "GROSS_EXPOSURE",
    10: "DAILY_LOSS",
    11: "FILL_RATE_ANOMALY",
    12: "QUEUE_OVERFLOW",
    13: "BOOK_INVALID",
    14: "ORDER_THROTTLE",
    15: "EXPIRED",
    16: "MARKET_CLOSED",
    17: "CIRCUIT_BREAKER",
    18: "TRANSPORT_FAILURE",
    19: "BROKER_REJECTION",
    20: "ORDER_SLOTS_EXHAUSTED",
}


def now_ist() -> datetime:
    return datetime.now(IST)


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if isinstance(row, dict):
                yield row


def repo_path(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


def latest_run_dir() -> Path:
    candidates = [p for p in (REPO_ROOT / "runtime/stat_arb_paper").glob("*") if p.is_dir()]
    if not candidates:
        raise SystemExit("no stat-arb paper run directories found under runtime/stat_arb_paper")
    return sorted(candidates, key=lambda p: p.stat().st_mtime)[-1]


def read_metrics(path: Path) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    if not path.exists():
        return metrics
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        reader = csv.reader(handle)
        for row in reader:
            if len(row) < 2 or row[0] == "metric":
                continue
            key = row[0].strip()
            value = row[1].strip()
            if not key:
                continue
            numeric = safe_float(value, math.nan)
            metrics[key] = numeric if math.isfinite(numeric) else value
    rejects = {}
    for key, value in metrics.items():
        if not key.startswith("reject_"):
            continue
        idx = safe_int(key.split("_", 1)[1], -1)
        reason = REJECT_REASON_BY_INDEX.get(idx, key)
        if safe_int(value) > 0:
            rejects[reason] = safe_int(value)
    metrics["rejects_by_reason"] = rejects
    return metrics


def add_reject_summary(metrics: dict[str, Any]) -> dict[str, Any]:
    rejects = {}
    for key, value in metrics.items():
        if not str(key).startswith("reject_"):
            continue
        idx = safe_int(str(key).split("_", 1)[1], -1)
        reason = REJECT_REASON_BY_INDEX.get(idx, str(key))
        if safe_int(value) > 0:
            rejects[reason] = safe_int(value)
    metrics["rejects_by_reason"] = rejects
    return metrics


def read_metrics_aggregate(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "metrics_aggregate.json"
    if not path.exists():
        return {}
    aggregate = read_json(path, {})
    if not isinstance(aggregate, dict):
        return {}
    metrics: dict[str, Any] = {}
    for section in ("totals", "weighted_latency_avg_us", "worst_latency_percentiles_us"):
        values = aggregate.get(section, {})
        if isinstance(values, dict):
            metrics.update(values)
    if not metrics:
        return {}
    metrics["source"] = "metrics_aggregate"
    metrics["aggregate_run_count"] = safe_int(aggregate.get("run_count"))
    return add_reject_summary(metrics)


def endpoint_payload(snapshot: dict[str, Any], name: str) -> Any:
    endpoints = snapshot.get("endpoints", {}) if isinstance(snapshot, dict) else {}
    row = endpoints.get(name, {}) if isinstance(endpoints, dict) else {}
    if not isinstance(row, dict) or not row.get("ok"):
        return {}
    return row.get("data", {})


def nested_float(data: dict[str, Any], *path: str, default: float = 0.0) -> float:
    value: Any = data
    for key in path:
        if not isinstance(value, dict):
            return default
        value = value.get(key)
    return safe_float(value, default)


def read_shutdown_snapshot(run_dir: Path) -> dict[str, Any]:
    direct = run_dir / "shutdown_snapshot.json"
    if direct.exists():
        return read_json(direct, {})
    manifest = read_json(run_dir / "manifest.json", {})
    path = str(manifest.get("shutdown_snapshot_path") or "")
    if not path:
        return {}
    return read_json(repo_path(path), {})


def collection_size(value: Any) -> int:
    if isinstance(value, list):
        return len(value)
    if not isinstance(value, dict):
        return 0
    for key in ("orders", "open_orders", "fills", "positions", "data"):
        candidate = value.get(key)
        if isinstance(candidate, list):
            return len(candidate)
    return 0


def metrics_from_shutdown_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    health = endpoint_payload(snapshot, "health")
    pnl = endpoint_payload(snapshot, "pnl")
    orders_payload = endpoint_payload(snapshot, "orders")
    positions_payload = endpoint_payload(snapshot, "positions")
    if not any(isinstance(row, (dict, list)) and row for row in (health, pnl, orders_payload, positions_payload)):
        return {}
    health_dict = health if isinstance(health, dict) else {}
    pnl_dict = pnl if isinstance(pnl, dict) else {}
    orders = safe_int(health_dict.get("orders"), collection_size(orders_payload))
    fills = safe_int(health_dict.get("fills"), safe_int(pnl_dict.get("fills"), 0))
    metrics = {
        "source": "shutdown_snapshot",
        "messages": safe_int(
            health_dict.get("messages"),
            safe_int(health_dict.get("message_count"), safe_int(health_dict.get("ticks"), 0)),
        ),
        "orders": orders,
        "fills": fills,
        "cancels": safe_int(health_dict.get("cancels")),
        "amends": safe_int(health_dict.get("amends")),
        "open_orders": safe_int(health_dict.get("open_orders"), collection_size(orders_payload)),
        "positions": safe_int(health_dict.get("positions"), collection_size(positions_payload)),
        "kill_switches": 1 if bool(health_dict.get("kill_switch_active")) else safe_int(health_dict.get("kill_switches")),
        "daily_pnl_inr": safe_float(
            pnl_dict.get("daily_pnl_paise"),
            safe_float(health_dict.get("daily_pnl_paise")),
        )
        / 100.0,
        "realized_pnl_inr": safe_float(
            pnl_dict.get("realized_pnl_paise"),
            safe_float(health_dict.get("realized_pnl_paise")),
        )
        / 100.0,
        "unrealized_pnl_inr": safe_float(
            pnl_dict.get("unrealized_pnl_paise"),
            safe_float(health_dict.get("unrealized_pnl_paise")),
        )
        / 100.0,
        "total_pnl_inr": safe_float(
            pnl_dict.get("total_pnl_paise"),
            safe_float(health_dict.get("total_pnl_paise")),
        )
        / 100.0,
        "gross_exposure_inr": safe_float(
            pnl_dict.get("gross_exposure_paise"),
            safe_float(health_dict.get("gross_exposure_paise")),
        )
        / 100.0,
        "latency_end_to_end_p99_us": nested_float(
            health_dict,
            "latency",
            "end_to_end",
            "p99_us",
            default=safe_float(health_dict.get("end_to_end_p99_us")),
        ),
        "latency_feed_to_signal_p99_us": nested_float(
            health_dict,
            "latency",
            "feed_to_signal",
            "p99_us",
            default=safe_float(health_dict.get("feed_to_signal_p99_us")),
        ),
        "latency_signal_p99_us": nested_float(
            health_dict,
            "latency",
            "signal",
            "p99_us",
            default=safe_float(health_dict.get("signal_p99_us")),
        ),
        "latency_risk_p99_us": nested_float(
            health_dict,
            "latency",
            "risk",
            "p99_us",
            default=safe_float(health_dict.get("risk_p99_us")),
        ),
        "rejects_by_reason": {},
    }
    return metrics


def merge_snapshot_metrics(metrics: dict[str, Any], snapshot: dict[str, Any]) -> tuple[dict[str, Any], str]:
    snapshot_metrics = metrics_from_shutdown_snapshot(snapshot)
    if not snapshot_metrics:
        return metrics, "file_metrics"
    if not metrics:
        return snapshot_metrics, "shutdown_snapshot_fallback"
    merged = dict(metrics)
    for key, value in snapshot_metrics.items():
        if key == "rejects_by_reason":
            continue
        current = merged.get(key)
        if current in (None, "") or (safe_float(current, 0.0) == 0.0 and safe_float(value, 0.0) != 0.0):
            merged[key] = value
    merged.setdefault("shutdown_snapshot_source", True)
    return merged, "file_metrics_plus_shutdown_snapshot"


def price_from_tick(row: dict[str, Any]) -> float:
    bids = row.get("bids")
    asks = row.get("asks")
    if isinstance(bids, list) and bids and isinstance(asks, list) and asks:
        bid = safe_float((bids[0] or [0])[0])
        ask = safe_float((asks[0] or [0])[0])
        if bid > 0 and ask > 0:
            return (bid + ask) / 2.0
    return safe_float(row.get("ltp"))


def spread_from_tick(row: dict[str, Any]) -> tuple[float, float]:
    bids = row.get("bids")
    asks = row.get("asks")
    if not (isinstance(bids, list) and bids and isinstance(asks, list) and asks):
        return 0.0, 0.0
    bid = safe_float((bids[0] or [0])[0])
    ask = safe_float((asks[0] or [0])[0])
    if bid <= 0 or ask <= 0:
        return 0.0, 0.0
    mid = (bid + ask) / 2.0
    spread = max(0.0, ask - bid)
    return spread, (spread / mid * 100.0) if mid > 0 else 0.0


def load_pairs(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            lhs = str(row.get("lhs") or "").strip()
            rhs = str(row.get("rhs") or "").strip()
            if not lhs or not rhs:
                continue
            rows.append(
                {
                    "lhs": lhs,
                    "rhs": rhs,
                    "beta": safe_float(row.get("beta"), 1.0),
                    "mean": safe_float(row.get("mean"), 0.0),
                    "stdev": max(1e-9, safe_float(row.get("stdev"), 1.0)),
                }
            )
    return rows


def transaction_cost(notional: float, sell_side: bool, slippage_notional: float) -> dict[str, float]:
    n = max(0.0, float(notional))
    brokerage = 20.0 if n > 0.0 else 0.0
    exchange = n * 0.0000345
    costs = {
        "brokerage": brokerage,
        "stt": n * 0.0001 if sell_side else 0.0,
        "exchange": exchange,
        "gst": (brokerage + exchange) * 0.18,
        "sebi": n * 0.000001,
        "stamp_duty": 0.0 if sell_side else n * 0.00003,
        "slippage": max(0.0, float(slippage_notional)),
    }
    costs["total"] = sum(costs.values())
    return costs


def basis_signal_model(cash: float, future: float, config: dict[str, Any]) -> dict[str, float | bool | int]:
    lot_size = max(1, safe_int(config.get("order_qty"), 1))
    quantity = float(lot_size)
    risk_free_rate = max(0.0, safe_float(config.get("cash_fut_carry_bps"), 0.0) / 10000.0)
    dte = 7.0
    fair = cash + cash * risk_free_rate * dte / 365.0
    deviation = future - fair
    slippage_bps = safe_float(config.get("slippage_estimate_bps"), 1.0)
    fut_notional = future * quantity
    cash_notional = cash * quantity
    fut_slip = fut_notional * slippage_bps / 10000.0
    cash_slip = cash_notional * slippage_bps / 10000.0
    entry_cost = (
        transaction_cost(fut_notional, deviation > 0.0, fut_slip)["total"]
        + transaction_cost(cash_notional, deviation < 0.0, cash_slip)["total"]
    )
    round_trip_cost = entry_cost * 2.0
    multiplier = max(0.0, safe_float(config.get("cash_fut_min_edge_multiplier"), 1.5))
    min_edge = (round_trip_cost * multiplier / quantity) if quantity > 0 else 0.0
    net_edge = abs(deviation) - min_edge
    confidence = abs(deviation) / min_edge if min_edge > 0 else 0.0
    return {
        "fair_futures_price": fair,
        "basis_deviation": deviation,
        "basis_deviation_pct": deviation / fair * 100.0 if fair > 0 else 0.0,
        "min_edge_required": min_edge,
        "net_edge_available": net_edge,
        "confidence": confidence,
        "signal_active": bool(net_edge > 0.0 and dte > 0.0),
        "direction": 0 if net_edge <= 0.0 else (1 if deviation < 0.0 else -1),
        "days_to_expiry": int(math.ceil(dte)),
        "cost_of_carry_rate": risk_free_rate,
    }


def symbol_name_map(manifest: dict[str, Any], config: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in manifest.get("pairs", []) if isinstance(manifest.get("pairs"), list) else []:
        if not isinstance(pair, dict):
            continue
        if pair.get("lhs") and pair.get("lhs_symbol"):
            out[str(pair["lhs"])] = str(pair["lhs_symbol"])
        if pair.get("rhs") and pair.get("rhs_symbol"):
            out[str(pair["rhs"])] = str(pair["rhs_symbol"])
    validation = config.get("stat_arb_paper_validation", {}) if isinstance(config.get("stat_arb_paper_validation"), dict) else {}
    basis = validation.get("basis", {}) if isinstance(validation.get("basis"), dict) else {}
    etf = validation.get("etf_arb", {}) if isinstance(validation.get("etf_arb"), dict) else {}
    for key, label in (
        (basis.get("cash_key"), basis.get("cash_symbol")),
        (basis.get("future_key"), basis.get("future_underlying")),
        (etf.get("etf_key"), etf.get("etf_symbol")),
        (etf.get("future_key"), etf.get("future_underlying")),
    ):
        if key and label:
            out[str(key)] = str(label)
    mr = validation.get("intraday_mr", {}) if isinstance(validation.get("intraday_mr"), dict) else {}
    underlyings = [str(x) for x in mr.get("underlyings", [])] if isinstance(mr.get("underlyings"), list) else []
    keys = [str(x) for x in mr.get("instrument_keys", [])] if isinstance(mr.get("instrument_keys"), list) else []
    for idx, key in enumerate(keys):
        out.setdefault(key, underlyings[idx] if idx < len(underlyings) else key)
    return out


def strategy_instruments(config: dict[str, Any], pairs: list[dict[str, Any]]) -> dict[str, list[str]]:
    validation = config.get("stat_arb_paper_validation", {}) if isinstance(config.get("stat_arb_paper_validation"), dict) else {}
    basis = validation.get("basis", {}) if isinstance(validation.get("basis"), dict) else {}
    etf = validation.get("etf_arb", {}) if isinstance(validation.get("etf_arb"), dict) else {}
    mr = validation.get("intraday_mr", {}) if isinstance(validation.get("intraday_mr"), dict) else {}
    out = {
        "pairs": sorted({item for pair in pairs for item in (pair["lhs"], pair["rhs"])}),
        "basis_arb": [str(x) for x in (basis.get("cash_key"), basis.get("future_key")) if x],
        "intraday_mr": [str(x) for x in mr.get("instrument_keys", [])] if isinstance(mr.get("instrument_keys"), list) else [],
        "etf_arb": [str(x) for x in (etf.get("etf_key"), etf.get("future_key")) if x],
    }
    out["cross_instrument"] = []
    out["regime"] = []
    return out


def summarize_logs(run_dir: Path) -> dict[str, Any]:
    logs = run_dir / "logs"
    trade_events: Counter[str] = Counter()
    trade_symbols: Counter[str] = Counter()
    order_prices: defaultdict[str, list[float]] = defaultdict(list)
    risk_events: Counter[str] = Counter()
    risk_reasons: Counter[str] = Counter()
    risk_symbols: Counter[str] = Counter()
    risk_reason_by_symbol: defaultdict[str, Counter[str]] = defaultdict(Counter)
    hard_reject_reasons: Counter[str] = Counter()
    hard_reject_by_symbol: defaultdict[str, Counter[str]] = defaultdict(Counter)
    soft_warning_reasons: Counter[str] = Counter()
    soft_warning_by_symbol: defaultdict[str, Counter[str]] = defaultdict(Counter)
    levels: Counter[str] = Counter()

    for row in iter_jsonl(logs / "trades.log") or []:
        event = str(row.get("event") or "unknown")
        symbol = str(row.get("symbol") or "UNKNOWN")
        trade_events[event] += 1
        trade_symbols[symbol] += 1
        price = safe_float(row.get("price_paise")) / 100.0 if row.get("price_paise") is not None else safe_float(row.get("price"))
        if price > 0:
            order_prices[symbol].append(price)

    for row in iter_jsonl(logs / "risk.log") or []:
        event = str(row.get("event") or "unknown")
        reason = str(row.get("reason") or "UNKNOWN")
        symbol = str(row.get("symbol") or "UNKNOWN")
        level = str(row.get("level") or "INFO").upper()
        risk_events[event] += 1
        risk_reasons[reason] += 1
        risk_symbols[symbol] += 1
        risk_reason_by_symbol[symbol][reason] += 1
        if event == "order_rejected":
            hard_reject_reasons[reason] += 1
            hard_reject_by_symbol[symbol][reason] += 1
        elif event == "soft_limit_warning":
            soft_warning_reasons[reason] += 1
            soft_warning_by_symbol[symbol][reason] += 1
        levels[level] += 1

    price_summary = {}
    for symbol, values in order_prices.items():
        price_summary[symbol] = {
            "min": min(values),
            "max": max(values),
            "first": values[0],
            "last": values[-1],
            "amend_count": max(0, len(values) - 1),
        }

    return {
        "trade_events": dict(trade_events),
        "trade_symbols": dict(trade_symbols),
        "order_price_summary": price_summary,
        "risk_events": dict(risk_events),
        "risk_reasons": dict(risk_reasons),
        "risk_symbols": dict(risk_symbols),
        "risk_reason_by_symbol": {symbol: dict(counter) for symbol, counter in risk_reason_by_symbol.items()},
        "hard_reject_reasons": dict(hard_reject_reasons),
        "hard_reject_by_symbol": {symbol: dict(counter) for symbol, counter in hard_reject_by_symbol.items()},
        "soft_warning_reasons": dict(soft_warning_reasons),
        "soft_warning_by_symbol": {symbol: dict(counter) for symbol, counter in soft_warning_by_symbol.items()},
        "risk_levels": dict(levels),
    }


def analyze_ticks(ticks_path: Path, pairs: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    instruments: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "messages": 0,
            "snapshots": 0,
            "heartbeats": 0,
            "first_capture_ns": None,
            "last_capture_ns": None,
            "max_gap_seconds": 0.0,
            "stale_gaps_gt_5s": 0,
            "prices": [],
            "spreads": [],
            "spread_pct": [],
        }
    )
    last_price: dict[str, float] = {}
    pair_state = {
        f"{pair['lhs']}::{pair['rhs']}": {
            "lhs": pair["lhs"],
            "rhs": pair["rhs"],
            "samples": 0,
            "max_z": -math.inf,
            "min_z": math.inf,
            "max_abs_z": 0.0,
            "entry_crosses": 0,
        }
        for pair in pairs
    }
    basis_key = str(config.get("cash_fut_cash_symbol") or "")
    basis_future = str(config.get("cash_fut_future_symbol") or "")
    etf_key = str(config.get("index_arb_etf_symbol") or "")
    etf_future = str(config.get("option_mm_futures_symbol") or config.get("cash_fut_future_symbol") or "")
    basis_values: list[float] = []
    basis_model_samples: list[dict[str, Any]] = []
    etf_premiums: list[float] = []
    malformed = 0
    total = 0

    for row in iter_jsonl(ticks_path) or []:
        total += 1
        symbol = str(row.get("symbol") or "UNKNOWN")
        kind = str(row.get("type") or "unknown")
        capture_ns = safe_int(row.get("capture_ns"))
        stat = instruments[symbol]
        stat["messages"] += 1
        if kind == "snapshot":
            stat["snapshots"] += 1
        elif kind == "heartbeat":
            stat["heartbeats"] += 1
        else:
            malformed += 1

        last_capture = stat["last_capture_ns"]
        if capture_ns > 0:
            if stat["first_capture_ns"] is None:
                stat["first_capture_ns"] = capture_ns
            if isinstance(last_capture, int) and last_capture > 0:
                gap = max(0.0, (capture_ns - last_capture) / 1e9)
                stat["max_gap_seconds"] = max(stat["max_gap_seconds"], gap)
                if gap > 5.0:
                    stat["stale_gaps_gt_5s"] += 1
            stat["last_capture_ns"] = capture_ns

        if kind != "snapshot":
            continue
        price = price_from_tick(row)
        if price <= 0:
            malformed += 1
            continue
        last_price[symbol] = price
        stat["prices"].append(price)
        spread, spread_pct = spread_from_tick(row)
        if spread > 0:
            stat["spreads"].append(spread)
            stat["spread_pct"].append(spread_pct)

        for pair in pairs:
            if pair["lhs"] not in last_price or pair["rhs"] not in last_price:
                continue
            spread_now = last_price[pair["lhs"]] - pair["beta"] * last_price[pair["rhs"]] - pair["mean"]
            z = spread_now / pair["stdev"]
            key = f"{pair['lhs']}::{pair['rhs']}"
            ps = pair_state[key]
            ps["samples"] += 1
            ps["max_z"] = max(ps["max_z"], z)
            ps["min_z"] = min(ps["min_z"], z)
            ps["max_abs_z"] = max(ps["max_abs_z"], abs(z))
            if abs(z) >= safe_float(config.get("stat_arb_entry_z"), 2.0):
                ps["entry_crosses"] += 1

        if basis_key in last_price and basis_future in last_price:
            cash = last_price[basis_key]
            future = last_price[basis_future]
            if cash > 0:
                basis_values.append((future - cash) / cash * 10000.0)
                basis_model_samples.append(basis_signal_model(cash, future, config))

        if etf_key in last_price and etf_future in last_price:
            future = last_price[etf_future]
            etf = last_price[etf_key]
            if future > 0:
                etf_premiums.append((etf * 100.0 - future) / future * 100.0)

    instrument_summary = {}
    for symbol, stat in instruments.items():
        prices = stat.pop("prices")
        spreads = stat.pop("spreads")
        spread_pct = stat.pop("spread_pct")
        instrument_summary[symbol] = {
            **stat,
            "first_price": prices[0] if prices else 0.0,
            "last_price": prices[-1] if prices else 0.0,
            "min_price": min(prices) if prices else 0.0,
            "max_price": max(prices) if prices else 0.0,
            "price_range_pct": ((max(prices) - min(prices)) / statistics.mean(prices) * 100.0) if len(prices) >= 2 and statistics.mean(prices) > 0 else 0.0,
            "avg_spread": statistics.fmean(spreads) if spreads else 0.0,
            "avg_spread_pct": statistics.fmean(spread_pct) if spread_pct else 0.0,
            "p95_spread_pct": pctile(spread_pct, 0.95) if spread_pct else 0.0,
        }

    entry_bps = safe_float(config.get("cash_fut_entry_buffer_bps"), 8.0)
    etf_threshold_pct = safe_float(config.get("index_arb_threshold_bps"), 5.0) / 100.0
    active_basis_model = [sample for sample in basis_model_samples if sample.get("signal_active")]
    max_confidence_sample = max(
        basis_model_samples,
        key=lambda sample: safe_float(sample.get("confidence")),
        default={},
    )
    return {
        "total_messages": total,
        "malformed_or_unusable_messages": malformed,
        "instruments": instrument_summary,
        "pairs": [
            {
                **value,
                "max_z": 0.0 if value["max_z"] == -math.inf else value["max_z"],
                "min_z": 0.0 if value["min_z"] == math.inf else value["min_z"],
            }
            for value in pair_state.values()
        ],
        "basis": {
            "cash_symbol": basis_key,
            "future_symbol": basis_future,
            "samples": len(basis_values),
            "max_basis_bps": max(basis_values) if basis_values else 0.0,
            "min_basis_bps": min(basis_values) if basis_values else 0.0,
            "max_abs_basis_bps": max((abs(v) for v in basis_values), default=0.0),
            "entry_buffer_bps": entry_bps,
            "entry_crosses": sum(1 for value in basis_values if abs(value) >= entry_bps),
            "model": {
                "samples": len(basis_model_samples),
                "signal_active_samples": len(active_basis_model),
                "max_abs_deviation": max((abs(safe_float(sample.get("basis_deviation"))) for sample in basis_model_samples), default=0.0),
                "max_confidence": safe_float(max_confidence_sample.get("confidence")),
                "min_edge_required_at_max_confidence": safe_float(max_confidence_sample.get("min_edge_required")),
                "net_edge_at_max_confidence": safe_float(max_confidence_sample.get("net_edge_available")),
                "fair_futures_at_max_confidence": safe_float(max_confidence_sample.get("fair_futures_price")),
                "cost_of_carry_rate": safe_float(max_confidence_sample.get("cost_of_carry_rate")),
                "active_under_transaction_cost_model": bool(active_basis_model),
                "diagnostic_note": "Fixed brokerage and round-trip cost still exceed observed replay basis edge." if basis_model_samples and not active_basis_model else "Basis edge exceeded replay transaction-cost model." if active_basis_model else "Basis model did not have enough paired samples.",
            },
        },
        "etf": {
            "etf_symbol": etf_key,
            "future_symbol": etf_future,
            "samples": len(etf_premiums),
            "max_premium_pct": max(etf_premiums) if etf_premiums else 0.0,
            "min_premium_pct": min(etf_premiums) if etf_premiums else 0.0,
            "max_abs_premium_pct": max((abs(v) for v in etf_premiums), default=0.0),
            "threshold_pct": etf_threshold_pct,
            "entry_crosses": sum(1 for value in etf_premiums if abs(value) >= etf_threshold_pct),
        },
    }


def classify(payload: dict[str, Any]) -> dict[str, Any]:
    logs = payload["logs"]
    ticks = payload["ticks"]
    metrics = payload["metrics"]
    config = payload["config_summary"]
    strategy_keys = payload["strategy_instruments"]
    active_strategy = str(config.get("active_strategy") or payload.get("manifest", {}).get("active_strategy") or "")
    risk_by_symbol = logs.get("hard_reject_by_symbol", {})
    soft_by_symbol = logs.get("soft_warning_by_symbol", {})
    trade_symbols = logs.get("trade_symbols", {})
    metrics_rejects = metrics.get("rejects_by_reason", {}) if isinstance(metrics.get("rejects_by_reason"), dict) else {}
    fills = safe_int(metrics.get("fills"))

    def active(module: str) -> bool:
        return active_strategy in {module, "stat_arb_all", "stat_arb_composite"}

    statuses: dict[str, dict[str, Any]] = {}
    pair_rows = ticks.get("pairs", [])
    pair_crosses = sum(safe_int(row.get("entry_crosses")) for row in pair_rows)
    pair_max_z = max((safe_float(row.get("max_abs_z")) for row in pair_rows), default=0.0)
    pair_accepted = sum(trade_symbols.get(key, 0) for key in strategy_keys.get("pairs", [])) if active("stat_arb_pairs") else 0
    statuses["pairs"] = {
        "status": "NOT_ACTIVE_IN_THIS_RUN" if not active("stat_arb_pairs") else "ACCEPTED_AND_FILLED" if pair_accepted and fills > 0 else "ACCEPTED_NO_FILL" if pair_accepted else "NO_ENTRY_CROSS" if pair_crosses == 0 else "ENTRY_CROSSED_NO_ACCEPTED_ORDER",
        "entry_crosses": pair_crosses,
        "max_abs_z": pair_max_z,
        "accepted_orders": pair_accepted,
        "soft_warnings": {key: soft_by_symbol.get(key, {}) for key in strategy_keys.get("pairs", []) if soft_by_symbol.get(key)},
        "note": "Pair z-score crossed and replay produced paper fills." if pair_accepted and fills > 0 else "Pair z-score crossed and paper orders were accepted, but replay produced no fills." if pair_accepted else "Pair z-score crossed the configured entry level, but no pair order was accepted." if pair_crosses and active("stat_arb_pairs") else "Pair z-score did not cross the configured entry level." if active("stat_arb_pairs") else "Inactive module in this single-strategy replay.",
    }

    basis = ticks.get("basis", {})
    basis_model = basis.get("model", {}) if isinstance(basis.get("model"), dict) else {}
    basis_future = str(config.get("cash_fut_future_symbol") or "")
    basis_rejects = risk_by_symbol.get(basis_future, {})
    basis_trade_symbols = strategy_keys.get("basis_arb", [])
    basis_accepted = sum(trade_symbols.get(key, 0) for key in basis_trade_symbols) if active("stat_arb_basis") else 0
    statuses["basis_arb"] = {
        "status": "NOT_ACTIVE_IN_THIS_RUN" if not active("stat_arb_basis") else "ACCEPTED_AND_FILLED" if basis_accepted and fills > 0 else "ACCEPTED_NO_FILL" if basis_accepted else "ENTRY_CROSSED_RISK_BLOCKED" if safe_int(basis.get("entry_crosses")) and basis_rejects else "MODEL_EDGE_BELOW_COST" if safe_int(basis.get("entry_crosses")) and not safe_int(basis_model.get("signal_active_samples")) else "NO_ENTRY_CROSS" if not safe_int(basis.get("entry_crosses")) else "ENTRY_CROSSED_NO_ACCEPTED_ORDER",
        "entry_crosses": safe_int(basis.get("entry_crosses")),
        "max_abs_basis_bps": safe_float(basis.get("max_abs_basis_bps")),
        "model": basis_model,
        "accepted_orders": basis_accepted,
        "risk_rejects": basis_rejects,
        "note": "Basis order was accepted and replay produced a paper fill." if basis_accepted and fills > 0 else "Basis order was accepted, but replay produced no fills." if basis_accepted else str(basis_model.get("diagnostic_note")) if safe_int(basis.get("entry_crosses")) and active("stat_arb_basis") else "Basis threshold did not cross." if active("stat_arb_basis") else "Inactive module in this single-strategy replay.",
    }

    etf = ticks.get("etf", {})
    etf_key = str(config.get("index_arb_etf_symbol") or "")
    etf_future = str(config.get("option_mm_futures_symbol") or config.get("cash_fut_future_symbol") or "")
    etf_accepted = trade_symbols.get(etf_key, 0) if active("stat_arb_etf") else 0
    etf_future_rejects = risk_by_symbol.get(etf_future, {})
    statuses["etf_arb"] = {
        "status": "NOT_ACTIVE_IN_THIS_RUN" if not active("stat_arb_etf") else "HEDGE_LEG_BLOCKED_ETF_LEG_LIVE" if etf_accepted and etf_future_rejects else "ACCEPTED_AND_FILLED" if etf_accepted and fills > 0 else "ACCEPTED_NO_FILL" if etf_accepted else "NO_ACCEPTED_ORDER",
        "entry_crosses": safe_int(etf.get("entry_crosses")),
        "max_abs_premium_pct": safe_float(etf.get("max_abs_premium_pct")),
        "accepted_orders_or_requotes": etf_accepted,
        "future_leg_rejects": etf_future_rejects,
        "soft_warnings": soft_by_symbol.get(etf_key, {}),
        "note": "ETF order was accepted and replay produced a paper fill." if etf_accepted and fills > 0 else "ETF order was accepted/requoted but no fill occurred; futures hedge leg had paper risk rejects." if etf_accepted and etf_future_rejects else "",
    }

    mr_rejects = {key: risk_by_symbol.get(key, {}) for key in strategy_keys.get("intraday_mr", []) if risk_by_symbol.get(key)}
    mr_accepted = sum(trade_symbols.get(key, 0) for key in strategy_keys.get("intraday_mr", [])) if active("stat_arb_intraday_mr") else 0
    statuses["intraday_mr"] = {
        "status": "NOT_ACTIVE_IN_THIS_RUN" if not active("stat_arb_intraday_mr") else "ACCEPTED_AND_FILLED" if mr_accepted and fills > 0 else "ACCEPTED_NO_FILL" if mr_accepted else "RISK_BLOCKED_OR_UNDISAMBIGUATED" if mr_rejects else "NO_ACCEPTED_ORDER",
        "accepted_orders": mr_accepted,
        "risk_rejects": mr_rejects,
        "note": "Replay validation mode produced accepted MR paper fills from price/depth snapshots." if mr_accepted and fills > 0 else "Runtime tick snapshots do not carry cumulative trade prints; MR diagnostics are limited to price/depth replay evidence.",
    }

    statuses["cross_instrument"] = {
        "status": "ADVISORY_OVERLAY_ONLY",
        "note": "No standalone orders expected; used as factor overlay/gating input.",
    }
    statuses["regime"] = {
        "status": "PAPER_GATE_ACTIVE_LIVE_BLOCKED",
        "note": "Paper runtime uses a forced ranging validation gate; live activation remains blocked by config.",
    }

    blockers = []
    if str(payload.get("evidence_mode")) == "shutdown_snapshot_fallback":
        blockers.append("Using shutdown snapshot fallback because stat-arb file logs/metrics were incomplete; session is diagnostic, not clean validation evidence.")
    elif str(payload.get("evidence_mode")) == "file_metrics_plus_shutdown_snapshot" and not logs.get("trade_events"):
        blockers.append("Endpoint metrics were supplemented from the shutdown snapshot, but trade-log attribution is incomplete.")
    if safe_int(metrics.get("fills")) == 0:
        blockers.append("No paper fills occurred; strategy behavior cannot be treated as a clean paper session.")
    if logs.get("hard_reject_reasons"):
        blockers.append("Risk rejects occurred during paper validation and must be calibrated before the next all-strategy run.")
    if metrics_rejects:
        blockers.append(f"Metrics-level rejects were recorded: {metrics_rejects}.")
    if safe_int(metrics_rejects.get("ORDER_THROTTLE")) > 0:
        blockers.append("Paper run hit order throttling; run single-strategy tests before another all-strategy session.")
    if statuses["etf_arb"]["status"] == "HEDGE_LEG_BLOCKED_ETF_LEG_LIVE":
        blockers.append("ETF arb showed leg-risk in paper validation: hedge future was rejected while ETF order remained live/requoted.")
    if safe_int(metrics.get("kill_switches")) > 0 or "intraday_squareoff_triggered" in logs.get("risk_events", {}):
        blockers.append("Session hit end-of-day/squareoff control events; not a clean stat-arb paper validation sample.")
    if safe_int(metrics.get("malformed_messages")) > 0:
        blockers.append("Replay contained malformed messages; acceptable for diagnostics, not clean alpha evidence.")

    next_actions = [
        "Run single-strategy paper tests next: stat_arb_etf, stat_arb_intraday_mr, stat_arb_basis, then stat_arb_pairs.",
        "Tune paper-only futures risk envelope so NIFTY/BANKNIFTY micro-lot validation does not trip circuit/fat-finger checks.",
        "Add or preserve strategy tags in risk-reject evidence before using aggregate all-strategy paper results for attribution.",
        "Keep stat_arb.activation_allowed=false until clean data, backtests, and five clean stat-arb paper sessions pass.",
    ]
    return {
        "strategy_status": statuses,
        "blockers": blockers,
        "next_actions": next_actions,
        "recommendation": "KEEP_BLOCKED_AND_TUNE_PAPER_RISK" if blockers else "READY_FOR_NEXT_PAPER_SESSION",
    }


def summarize_config(config: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "active_strategy",
        "mode",
        "paper_trade",
        "enable_live_execution",
        "execution_reports_enabled",
        "observe_only",
        "order_qty",
        "max_single_order_qty",
        "max_position_qty",
        "max_open_orders",
        "max_orders_per_second",
        "daily_loss_limit",
        "max_order_value",
        "max_gross_exposure",
        "enforce_fo_lot_size",
        "cash_fut_cash_symbol",
        "cash_fut_future_symbol",
        "cash_fut_entry_buffer_bps",
        "index_arb_etf_symbol",
        "index_arb_threshold_bps",
        "option_mm_futures_symbol",
        "stat_arb_entry_z",
        "stat_arb_exit_z",
        "stat_arb_stop_z",
        "stat_arb_paper_single_symbol_validation",
        "stat_arb_paper_validation_mode",
    )
    out = {key: config.get(key) for key in keys if key in config}
    stat = config.get("stat_arb", {}) if isinstance(config.get("stat_arb"), dict) else {}
    out["stat_arb_activation_allowed"] = bool(stat.get("activation_allowed"))
    out["stat_arb_activation_block_reason"] = stat.get("activation_block_reason")
    return out


def markdown_report(payload: dict[str, Any]) -> str:
    manifest = payload["manifest"]
    metrics = payload["metrics"]
    logs = payload["logs"]
    classification = payload["classification"]
    names = payload["symbol_names"]

    def label(symbol: str) -> str:
        name = names.get(symbol)
        return f"{name} ({symbol})" if name and name != symbol else symbol

    lines = [
        f"# Stat-Arb Paper EOD - {payload['session_key']}",
        "",
        f"- Generated: {payload['generated_at']}",
        f"- Run dir: `{payload['run_dir']}`",
        f"- Strategy: `{manifest.get('active_strategy')}`",
        f"- Status: `{manifest.get('status')}` / rc `{manifest.get('last_returncode')}`",
        f"- Recommendation: `{classification['recommendation']}`",
        "",
        "## Session Metrics",
        "",
        f"- Evidence mode: `{payload.get('evidence_mode', 'file_metrics')}`",
        f"- Messages: {safe_int(metrics.get('messages')):,}",
        f"- Orders: {safe_int(metrics.get('orders')):,}",
        f"- Fills: {safe_int(metrics.get('fills')):,}",
        f"- Cancels: {safe_int(metrics.get('cancels')):,}",
        f"- Amends: {safe_int(metrics.get('amends')):,}",
        f"- Open orders: {safe_int(metrics.get('open_orders')):,}",
        f"- Positions: {safe_int(metrics.get('positions')):,}",
        f"- Total PnL INR: {safe_float(metrics.get('total_pnl_inr')):.2f}",
        f"- Gross exposure INR: {safe_float(metrics.get('gross_exposure_inr')):.2f}",
        f"- End-to-end p99 us: {safe_float(metrics.get('latency_end_to_end_p99_us')):.2f}",
        f"- Feed-to-signal p99 us: {safe_float(metrics.get('latency_feed_to_signal_p99_us')):.2f}",
        "",
        "## Strategy Classification",
        "",
    ]
    for name, status in classification["strategy_status"].items():
        lines.append(f"- `{name}`: `{status.get('status')}`")
        if status.get("note"):
            lines.append(f"  - {status['note']}")
        if status.get("risk_rejects"):
            lines.append(f"  - Risk rejects: `{status['risk_rejects']}`")
        if status.get("future_leg_rejects"):
            lines.append(f"  - Future leg rejects: `{status['future_leg_rejects']}`")

    lines.extend(["", "## Risk Rejects", ""])
    if logs.get("hard_reject_reasons"):
        lines.append("Hard rejects:")
        for reason, count in sorted(logs["hard_reject_reasons"].items(), key=lambda item: item[1], reverse=True):
            lines.append(f"- {reason}: {count:,}")
    else:
        lines.append("- Hard rejects: none")
    if logs.get("soft_warning_reasons"):
        lines.append("")
        lines.append("Soft warnings:")
        for reason, count in sorted(logs["soft_warning_reasons"].items(), key=lambda item: item[1], reverse=True):
            lines.append(f"- {reason}: {count:,}")
    metric_rejects = metrics.get("rejects_by_reason", {}) if isinstance(metrics.get("rejects_by_reason"), dict) else {}
    if metric_rejects:
        lines.append("")
        lines.append("Metrics counters:")
        for reason, count in sorted(metric_rejects.items(), key=lambda item: item[1], reverse=True):
            lines.append(f"- {reason}: {count:,}")

    lines.extend(["", "## Order Evidence", ""])
    if logs.get("trade_symbols"):
        for symbol, count in sorted(logs["trade_symbols"].items(), key=lambda item: item[1], reverse=True):
            lines.append(f"- {label(symbol)}: {count:,} trade-log events")
    else:
        lines.append("- No trade-log events")

    snapshot = payload.get("shutdown_snapshot", {}) if isinstance(payload.get("shutdown_snapshot"), dict) else {}
    lines.extend(["", "## Shutdown Snapshot Evidence", ""])
    if snapshot:
        health = endpoint_payload(snapshot, "health")
        pnl = endpoint_payload(snapshot, "pnl")
        health_dict = health if isinstance(health, dict) else {}
        pnl_dict = pnl if isinstance(pnl, dict) else {}
        lines.append(f"- Snapshot phase: `{snapshot.get('phase', 'unknown')}`")
        lines.append(f"- Endpoint orders/fills: {safe_int(health_dict.get('orders')):,}/{safe_int(health_dict.get('fills')):,}")
        lines.append(f"- Endpoint open orders: {safe_int(health_dict.get('open_orders'), safe_int(metrics.get('open_orders'))):,}")
        lines.append(f"- Endpoint positions: {safe_int(health_dict.get('positions'), safe_int(metrics.get('positions'))):,}")
        lines.append(
            f"- Endpoint total PnL INR: "
            f"{safe_float(pnl_dict.get('total_pnl_paise'), safe_float(health_dict.get('total_pnl_paise'))) / 100.0:.2f}"
        )
    else:
        lines.append("- No shutdown snapshot found")

    lines.extend(["", "## Instrument Coverage", ""])
    for symbol, stat in sorted(payload["ticks"]["instruments"].items(), key=lambda item: item[1].get("snapshots", 0), reverse=True):
        lines.append(
            f"- {label(symbol)}: {safe_int(stat.get('snapshots')):,} snapshots, "
            f"last {safe_float(stat.get('last_price')):.2f}, "
            f"avg spread {safe_float(stat.get('avg_spread_pct')):.4f}%"
        )

    lines.extend(["", "## Blockers", ""])
    for blocker in classification["blockers"] or ["No blockers found."]:
        lines.append(f"- {blocker}")

    lines.extend(["", "## Next Actions", ""])
    for action in classification["next_actions"]:
        lines.append(f"- {action}")
    lines.append("")
    return "\n".join(lines)


def analyze_run(run_dir: Path, write_outputs: bool = True) -> dict[str, Any]:
    run_dir = repo_path(run_dir)
    manifest = read_json(run_dir / "manifest.json", {})
    config = read_json(run_dir / "config.json", {})
    pairs = load_pairs(run_dir / "pairs.csv")
    metrics = read_metrics_aggregate(run_dir)
    metrics_source = "metrics_aggregate" if metrics else "file_metrics"
    if not metrics:
        metrics = read_metrics(run_dir / "metrics.csv")
    shutdown_snapshot = read_shutdown_snapshot(run_dir)
    metrics, evidence_mode = merge_snapshot_metrics(metrics, shutdown_snapshot)
    if metrics_source == "metrics_aggregate":
        evidence_mode = evidence_mode.replace("file_metrics", "metrics_aggregate")
    logs = summarize_logs(run_dir)
    ticks_path = run_dir / "ticks" / now_ist().strftime("%Y%m%d") / "ticks.jsonl"
    if not ticks_path.exists():
        candidates = sorted((run_dir / "ticks").glob("**/ticks.jsonl"))
        ticks_path = candidates[-1] if candidates else ticks_path
    ticks = analyze_ticks(ticks_path, pairs, config) if ticks_path.exists() else {
        "total_messages": 0,
        "malformed_or_unusable_messages": 0,
        "instruments": {},
        "pairs": [],
        "basis": {},
        "etf": {},
    }
    config_summary = summarize_config(config)
    symbols = symbol_name_map(manifest, config)
    strategy_keys = strategy_instruments(config, pairs)
    payload = {
        "generated_at": now_ist().isoformat(),
        "session_key": run_dir.name,
        "run_dir": str(run_dir.relative_to(REPO_ROOT) if run_dir.is_relative_to(REPO_ROOT) else run_dir),
        "ticks_path": str(ticks_path.relative_to(REPO_ROOT) if ticks_path.exists() and ticks_path.is_relative_to(REPO_ROOT) else ticks_path),
        "manifest": manifest,
        "config_summary": config_summary,
        "symbol_names": symbols,
        "strategy_instruments": strategy_keys,
        "metrics": metrics,
        "evidence_mode": evidence_mode,
        "shutdown_snapshot": shutdown_snapshot,
        "logs": logs,
        "ticks": ticks,
    }
    payload["classification"] = classify(payload)
    if write_outputs:
        json_path = write_report(f"void-systems/research/data/analytics/research/stat_arb_paper_eod_{run_dir.name}.json", payload)
        md = markdown_report(payload)
        md_path = REPO_ROOT / "agents" / "reports" / f"stat_arb_paper_eod_{run_dir.name}.md"
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md, encoding="utf-8")
        latest_json = REPO_ROOT / "void-systems/research/data/analytics/research/stat_arb_paper_eod_latest.json"
        latest_md = REPO_ROOT / "void-systems/intelligence/agents/reports/stat_arb_paper_eod_latest.md"
        write_json(latest_json, payload)
        latest_md.write_text(md, encoding="utf-8")
        payload["artifacts"] = {
            "json": str(json_path.relative_to(REPO_ROOT)),
            "markdown": str(md_path.relative_to(REPO_ROOT)),
            "latest_json": str(latest_json.relative_to(REPO_ROOT)),
            "latest_markdown": str(latest_md.relative_to(REPO_ROOT)),
        }
        log_agent(AGENT, "INFO", "stat-arb paper EOD generated", run_dir=str(run_dir), recommendation=payload["classification"]["recommendation"])
    return payload


def build_test_run() -> Path:
    root = Path(tempfile.mkdtemp(prefix="void_systems_stat_arb_eod_"))
    run = root / "20260520_test"
    (run / "logs").mkdir(parents=True)
    (run / "ticks/20260520").mkdir(parents=True)
    write_json(
        run / "manifest.json",
        {
            "active_strategy": "stat_arb_all",
            "status": "COMPLETED",
            "last_returncode": 0,
            "pairs": [{"lhs": "A", "rhs": "B", "lhs_symbol": "AAA", "rhs_symbol": "BBB"}],
        },
    )
    write_json(
        run / "config.json",
        {
            "active_strategy": "stat_arb_all",
            "mode": "paper",
            "paper_trade": True,
            "enable_live_execution": False,
            "cash_fut_cash_symbol": "A",
            "cash_fut_future_symbol": "F",
            "index_arb_etf_symbol": "E",
            "option_mm_futures_symbol": "NF",
            "stat_arb_entry_z": 2.0,
            "cash_fut_entry_buffer_bps": 8.0,
            "index_arb_threshold_bps": 5.0,
            "stat_arb_paper_validation": {
                "basis": {"cash_key": "A", "cash_symbol": "AAA", "future_key": "F", "future_underlying": "AAA"},
                "etf_arb": {"etf_key": "E", "etf_symbol": "ETF", "future_key": "NF", "future_underlying": "NIFTY"},
                "intraday_mr": {"underlyings": ["NIFTY"], "instrument_keys": ["NF"]},
            },
        },
    )
    (run / "pairs.csv").write_text("lhs,rhs,beta,mean,stdev\nA,B,1.0,0.0,1.0\n", encoding="utf-8")
    (run / "metrics.csv").write_text(
        "metric,value\nmessages,4\norders,1\nfills,0\ncancels,0\namends,0\nreject_17,2\nlatency_end_to_end_p99_us,50\nlatency_feed_to_signal_p99_us,25\n",
        encoding="utf-8",
    )
    (run / "logs/trades.log").write_text(
        json.dumps({"event": "order_accepted", "symbol": "E", "side": "SELL", "qty": 1, "price_paise": 25000}) + "\n",
        encoding="utf-8",
    )
    (run / "logs/risk.log").write_text(
        json.dumps({"level": "WARN", "event": "order_rejected", "reason": "CIRCUIT_BREAKER", "symbol": "NF"}) + "\n",
        encoding="utf-8",
    )
    ticks = [
        {"type": "snapshot", "symbol": "A", "capture_ns": 1, "ltp": 100.0, "bids": [[99.9, 1]], "asks": [[100.1, 1]]},
        {"type": "snapshot", "symbol": "B", "capture_ns": 2, "ltp": 98.0, "bids": [[97.9, 1]], "asks": [[98.1, 1]]},
        {"type": "snapshot", "symbol": "E", "capture_ns": 3, "ltp": 250.0, "bids": [[249.9, 1]], "asks": [[250.1, 1]]},
        {"type": "snapshot", "symbol": "NF", "capture_ns": 4, "ltp": 24000.0, "bids": [[23999.0, 1]], "asks": [[24001.0, 1]]},
    ]
    (run / "ticks/20260520/ticks.jsonl").write_text("\n".join(json.dumps(row) for row in ticks) + "\n", encoding="utf-8")
    return run


def run_test() -> int:
    run = build_test_run()
    fallback = build_test_run()
    try:
        payload = analyze_run(run, write_outputs=False)
        assert payload["classification"]["recommendation"] == "KEEP_BLOCKED_AND_TUNE_PAPER_RISK"
        assert payload["logs"]["risk_reasons"]["CIRCUIT_BREAKER"] == 1
        assert payload["ticks"]["total_messages"] == 4
        assert payload["classification"]["strategy_status"]["etf_arb"]["status"] == "HEDGE_LEG_BLOCKED_ETF_LEG_LIVE"

        (fallback / "metrics.csv").unlink(missing_ok=True)
        (fallback / "logs/trades.log").write_text("", encoding="utf-8")
        (fallback / "logs/risk.log").write_text("", encoding="utf-8")
        write_json(
            fallback / "shutdown_snapshot.json",
            {
                "phase": "pre_terminate_signal",
                "endpoints": {
                    "health": {
                        "ok": True,
                        "data": {
                            "messages": 100,
                            "orders": 7,
                            "fills": 7,
                            "open_orders": 0,
                            "positions": 0,
                            "latency": {
                                "feed_to_signal": {"p99_us": 100},
                                "end_to_end": {"p99_us": 150},
                            },
                        },
                    },
                    "pnl": {
                        "ok": True,
                        "data": {
                            "total_pnl_paise": -12389,
                            "realized_pnl_paise": -12389,
                            "unrealized_pnl_paise": 0,
                            "gross_exposure_paise": 0,
                        },
                    },
                    "orders": {"ok": True, "data": {"open_orders": []}},
                    "positions": {"ok": True, "data": {"positions": []}},
                },
            },
        )
        fallback_payload = analyze_run(fallback, write_outputs=False)
        assert fallback_payload["evidence_mode"] == "shutdown_snapshot_fallback"
        assert fallback_payload["metrics"]["orders"] == 7
        assert fallback_payload["metrics"]["fills"] == 7
        assert fallback_payload["metrics"]["total_pnl_inr"] == -123.89
        assert fallback_payload["classification"]["blockers"]
    finally:
        shutil.rmtree(run.parent, ignore_errors=True)
        shutil.rmtree(fallback.parent, ignore_errors=True)
    print("stat_arb_paper_eod_test=PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate stat-arb paper EOD diagnostics from a completed runtime run.")
    parser.add_argument("--run-dir", type=Path, help="Runtime run directory, e.g. runtime/stat_arb_paper/20260520_150809")
    parser.add_argument("--run-once", action="store_true", help="Generate the report once.")
    parser.add_argument("--test", action="store_true", help="Run a local smoke test without writing repo artifacts.")
    args = parser.parse_args()

    if args.test:
        return run_test()
    run_dir = args.run_dir or latest_run_dir()
    payload = analyze_run(run_dir, write_outputs=True)
    print(json.dumps({"recommendation": payload["classification"]["recommendation"], "artifacts": payload.get("artifacts", {})}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
