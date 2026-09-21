"""Versioned, dependency-free contracts for the read-only operator console.

The C++ API is authoritative. These helpers only rename fields, attach units,
and make unavailable values explicit; they never recompute positions or P&L.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypedDict


SCHEMA_VERSION = "v1"


class APIEnvelope(TypedDict):
    schema_version: str
    source: str
    as_of: str | None
    received_at: str
    stale_after_ms: int
    stale: bool
    data: dict[str, Any]


def _integer(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _number(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _nanoseconds_to_iso(value: Any) -> str | None:
    timestamp_ns = _integer(value)
    if timestamp_ns <= 0:
        return None
    try:
        return datetime.fromtimestamp(timestamp_ns / 1_000_000_000, timezone.utc).isoformat()
    except (OSError, OverflowError, ValueError):
        return None


def _positions(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw_positions = payload.get("positions")
    if not isinstance(raw_positions, dict):
        return []
    result: list[dict[str, Any]] = []
    for symbol, raw in raw_positions.items():
        if not isinstance(symbol, str) or not isinstance(raw, dict):
            continue
        result.append(
            {
                "symbol": symbol,
                "quantity": _integer(raw.get("qty", raw.get("quantity"))),
                "mark_price_rupees": _number(raw.get("mark_price", raw.get("price"))),
                "market_value_paise": _integer(raw.get("value_paise")),
                "unrealized_pnl_paise": None,
            }
        )
    return sorted(result, key=lambda row: row["symbol"])


def _orders(payload: Any) -> list[dict[str, Any]]:
    raw_orders = payload.get("orders", []) if isinstance(payload, dict) else payload
    if not isinstance(raw_orders, list):
        return []
    result: list[dict[str, Any]] = []
    for raw in raw_orders:
        if not isinstance(raw, dict):
            continue
        result.append(
            {
                "client_order_id": str(raw.get("client_order_id", raw.get("id", ""))),
                "exchange_order_id": str(raw.get("exchange_order_id", "")),
                "symbol": str(raw.get("symbol", "")),
                "side": str(raw.get("side", "UNKNOWN")),
                "order_type": str(raw.get("type", "UNKNOWN")),
                "status": str(raw.get("status", "UNKNOWN")),
                "quantity": _integer(raw.get("qty")),
                "filled_quantity": _integer(raw.get("filled_qty")),
                "remaining_quantity": _integer(raw.get("leaves_qty")),
                "price_paise": _integer(raw.get("price_paise")),
                "snapshot_timestamp_ns": _integer(raw.get("timestamp_ns")) or None,
                "tag": str(raw.get("tag", "")),
                "average_fill_price_paise": None,
                "reject_reason": None,
            }
        )
    return result


def _market(payload: dict[str, Any], last_tick_ns: int) -> list[dict[str, Any]]:
    instruments = payload.get("instruments")
    if not isinstance(instruments, dict):
        return []
    result: list[dict[str, Any]] = []
    for symbol, raw in instruments.items():
        if not isinstance(symbol, str) or not isinstance(raw, dict):
            continue
        result.append(
            {
                "symbol": symbol,
                "bid_price_rupees": _number(raw.get("bid")),
                "bid_quantity": _integer(raw.get("bid_qty")),
                "ask_price_rupees": _number(raw.get("ask")),
                "ask_quantity": _integer(raw.get("ask_qty")),
                "mid_price_rupees": _number(raw.get("mid")),
                "last_price_rupees": _number(raw.get("last_price", raw.get("ltp"))),
                "sequence": _integer(raw.get("seq")),
                "last_update_ns": last_tick_ns or None,
                "volume": None,
            }
        )
    return sorted(result, key=lambda row: row["symbol"])


def normalize_operator_snapshot(
    *,
    health: Any,
    positions: Any,
    pnl: Any,
    risk: Any,
    orders: Any,
    latency: Any,
    received_at: datetime | None = None,
) -> APIEnvelope:
    """Normalize one bounded poll of the existing C++ read interfaces."""

    health_data = health if isinstance(health, dict) else {}
    position_data = positions if isinstance(positions, dict) else {}
    pnl_data = pnl if isinstance(pnl, dict) else {}
    risk_data = risk if isinstance(risk, dict) else {}
    latency_data = latency if isinstance(latency, dict) else {}
    received = received_at or datetime.now(timezone.utc)
    last_tick_ns = _integer(health_data.get("last_tick_timestamp"))
    backend_available = bool(health_data)
    feed_stale = bool(health_data.get("feed_stale", True))
    risk_locked = bool(risk_data.get("risk_locked", health_data.get("risk_locked", False)))
    paused = bool(risk_data.get("paused", health_data.get("paused", False)))

    if not backend_available:
        engine_state = "UNAVAILABLE"
    elif risk_locked:
        engine_state = "BLOCKED"
    elif paused:
        engine_state = "PAUSED"
    else:
        engine_state = "RUNNING"

    unavailable: list[str] = []
    for name, value in (
        ("positions", positions),
        ("pnl", pnl),
        ("risk", risk),
        ("orders", orders),
        ("latency", latency),
    ):
        if not value:
            unavailable.append(name)

    data = {
        "session": {
            "engine_state": engine_state,
            "mode": str(health_data.get("mode", "UNKNOWN")).upper(),
            "paper_trade": bool(health_data.get("paper_trade", False)),
            "promotion_state": str(health_data.get("promotion_state", "UNKNOWN")),
            "paused": paused,
            "risk_locked": risk_locked,
            "overnight_position_guard": bool(
                risk_data.get("overnight_position_guard", health_data.get("overnight_position_guard", False))
            ),
            "feed_state": "UNAVAILABLE" if not backend_available else ("STALE" if feed_stale else "HEALTHY"),
            "last_tick_ns": last_tick_ns or None,
            "tick_count_per_minute": _integer(health_data.get("tick_count_per_minute")),
            "messages": _integer(health_data.get("messages")),
            "orders": _integer(risk_data.get("orders", health_data.get("orders"))),
            "fills": _integer(risk_data.get("fills", health_data.get("fills"))),
            "rejects": _integer(risk_data.get("rejects")),
        },
        "pnl": {
            "realized_pnl_paise": _integer(pnl_data.get("realized_pnl_paise")),
            "unrealized_pnl_paise": _integer(pnl_data.get("unrealized_pnl_paise")),
            "total_pnl_paise": _integer(pnl_data.get("total_pnl_paise")),
            "daily_pnl_paise": _integer(pnl_data.get("daily_pnl_paise")),
            "max_drawdown_paise": _integer(pnl_data.get("max_drawdown_paise")),
            "gross_exposure_paise": _integer(pnl_data.get("gross_exposure_paise")),
        },
        "risk": {
            "state": "BLOCKED" if risk_locked else ("WARNING" if feed_stale else "NORMAL"),
            "kill_reason": str(risk_data.get("kill_reason", "")),
            "overnight_position_guard_reason": str(risk_data.get("overnight_position_guard_reason", "")),
            "daily_loss_limit_paise": _integer(risk_data.get("daily_loss_limit_paise")),
            "rejection_rate": _number(risk_data.get("rejection_rate", risk_data.get("reject_rate"))),
            "fill_rate": _number(risk_data.get("fill_rate")),
            "cancel_rate": _number(risk_data.get("cancel_rate")),
            "book_gaps": _integer(risk_data.get("book_gaps")),
            "stale_feed_events": _integer(risk_data.get("stale_feed_events")),
            "kill_switches": _integer(risk_data.get("kill_switches")),
        },
        "market": _market(health_data, last_tick_ns),
        "positions": _positions(position_data),
        "orders": _orders(orders),
        "latency": latency_data,
        "unavailable": unavailable,
    }
    stale_after_ms = max(250, _integer(health_data.get("feed_staleness_timeout_ms"), 3000))
    return {
        "schema_version": SCHEMA_VERSION,
        "source": "operator-console-gateway/trading-core",
        "as_of": _nanoseconds_to_iso(last_tick_ns),
        "received_at": received.astimezone(timezone.utc).isoformat(),
        "stale_after_ms": stale_after_ms,
        "stale": not backend_available or feed_stale,
        "data": data,
    }
