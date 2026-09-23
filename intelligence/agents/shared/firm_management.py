from __future__ import annotations

import asyncio
import csv
import json
import math
import os
import statistics
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from agents.shared.config_manager import ConfigManager
from agents.shared.internal_api_client import InternalAPIClient
from agents.shared.models.model_router import ModelRouter
from agents.shared.telegram_bot import TelegramBot
from agents.shared.utils import append_jsonl, read_json, write_json


IST = ZoneInfo("Asia/Kolkata")
REPO_ROOT = Path(__file__).resolve().parents[3]
AGENT_LOG_DIR = REPO_ROOT / "intelligence" / "agents" / "logs"
REPORT_DIR = REPO_ROOT / "intelligence" / "agents" / "reports"
SIGNAL_DIR = REPO_ROOT / "intelligence" / "agents" / "signals"
PROPOSAL_DIR = REPO_ROOT / "intelligence" / "agents" / "proposals"


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist(compact: bool = False) -> str:
    fmt = "%Y%m%d" if compact else "%Y-%m-%d"
    return now_ist().strftime(fmt)


def ensure_dirs() -> None:
    for path in (AGENT_LOG_DIR, REPORT_DIR, SIGNAL_DIR, PROPOSAL_DIR, REPO_ROOT / "research" / "data" / "analytics", REPO_ROOT / "research" / "data" / "eod", REPO_ROOT / "research" / "data" / "tax"):
        path.mkdir(parents=True, exist_ok=True)


def json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
        return out if math.isfinite(out) else default
    except Exception:
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except Exception:
        return default


def pctile(values: Iterable[float], pct: float) -> float:
    rows = sorted(v for v in values if math.isfinite(v))
    if not rows:
        return 0.0
    idx = min(len(rows) - 1, max(0, round((len(rows) - 1) * pct)))
    return float(rows[idx])


def write_report(path: str | Path, payload: Any) -> Path:
    path = REPO_ROOT / path if not Path(path).is_absolute() else Path(path)
    write_json(path, payload)
    return path


def log_agent(agent: str, level: str, message: str, **kwargs: Any) -> None:
    ensure_dirs()
    record = {
        "ts_ns": time.time_ns(),
        "ts_ist": now_ist().isoformat(),
        "agent": agent,
        "level": level.upper(),
        "message": message,
        **kwargs,
    }
    append_jsonl(AGENT_LOG_DIR / f"{agent}.jsonl", record)
    append_jsonl(AGENT_LOG_DIR / "agents.jsonl", record)


def read_jsonl(path: str | Path, limit: int | None = None) -> list[dict[str, Any]]:
    p = REPO_ROOT / path if not Path(path).is_absolute() else Path(path)
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    if limit is not None:
        lines = lines[-max(0, limit):]
    out: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
        except Exception:
            continue
    return out


def side_value(row: dict[str, Any]) -> str:
    side = str(row.get("side") or row.get("transaction_type") or row.get("order_side") or "").upper()
    if side in {"BUY", "B"}:
        return "BUY"
    if side in {"SELL", "S"}:
        return "SELL"
    return "UNKNOWN"


def symbol_value(row: dict[str, Any]) -> str:
    return str(row.get("symbol") or row.get("instrument") or row.get("instrument_key") or row.get("trading_symbol") or row.get("instrument_token") or "UNKNOWN")


def qty_value(row: dict[str, Any]) -> int:
    for key in ("qty", "filled_quantity", "filled_qty", "quantity", "trade_quantity"):
        if key in row:
            return safe_int(row.get(key))
    return 0


def price_value(row: dict[str, Any]) -> float:
    if "price_paise" in row:
        return safe_float(row.get("price_paise")) / 100.0
    for key in ("price", "average_price", "avg_price", "trade_price"):
        if key in row:
            return safe_float(row.get(key))
    return 0.0


def load_internal_fills(path: str | Path = "logs/trades.log") -> list[dict[str, Any]]:
    rows = read_jsonl(path)
    accepted: dict[Any, dict[str, Any]] = {}
    fills: list[dict[str, Any]] = []
    for row in rows:
        event = row.get("event")
        cl_id = row.get("cl_ord_id") or row.get("order_id")
        if event in {"order_accepted", "order_submitted"} and cl_id is not None:
            accepted[cl_id] = {"side": side_value(row), "symbol": symbol_value(row)}
        elif event in {"fill", "order_filled", "trade"}:
            merged = dict(row)
            if cl_id in accepted:
                merged.setdefault("side", accepted[cl_id]["side"])
                merged.setdefault("symbol", accepted[cl_id]["symbol"])
            fills.append(merged)
    return fills


def summarize_fills(fills: list[dict[str, Any]]) -> dict[str, Any]:
    by_symbol_side: dict[str, dict[str, Any]] = defaultdict(lambda: {"fills": 0, "qty": 0, "notional": 0.0})
    by_side = Counter()
    turnover = 0.0
    for row in fills:
        qty = qty_value(row)
        price = price_value(row)
        if qty <= 0:
            continue
        side = side_value(row)
        symbol = symbol_value(row)
        notional = qty * price
        key = f"{symbol}|{side}"
        by_symbol_side[key]["fills"] += 1
        by_symbol_side[key]["qty"] += qty
        by_symbol_side[key]["notional"] += notional
        by_side[side] += 1
        turnover += notional
    return {
        "fill_count": len(fills),
        "by_side": dict(by_side),
        "by_symbol_side": dict(sorted(by_symbol_side.items())),
        "turnover": turnover,
    }


# NOTE (MFT-048): transaction_costs() used to live here. It hardcoded its own
# brokerage/STT/exchange/GST rate table -- missing the 2026-04-01 F&O STT hike
# and charging every fill at the equity-intraday rate regardless of
# instrument -- alongside the canonical model in
# void-systems/markets/strategies/costs/india_transaction_costs.h and its Python mirror
# void-systems/research/data/research/india_costs.py. That made a THIRD, silently drifting cost
# model computing net_pnl in the daily reconciliation report. Removed; every
# caller now builds (order_key, side, notional) tuples from its own fill rows
# using qty_value/price_value/side_value below and calls
# data.research.india_costs.costs_for_fills() directly -- see
# void-systems/infrastructure/ops/reconciliation/full_reconcile.py::cost_summary(),
# void-systems/infrastructure/ops/tax/tax_tracker.py::run_tracker(), void-systems/infrastructure/ops/compliance/sebi_monitor.py::run_monitor().


def load_recent_reports(pattern: str, days: int = 7) -> list[dict[str, Any]]:
    cutoff = time.time() - days * 86400
    rows: list[dict[str, Any]] = []
    for path in sorted(REPO_ROOT.glob(pattern)):
        try:
            if path.stat().st_mtime < cutoff:
                continue
            data = read_json(path, {})
            if isinstance(data, dict):
                rows.append({"path": str(path), "data": data})
        except Exception:
            continue
    return rows


def latest_file(pattern: str) -> Path | None:
    files = sorted(REPO_ROOT.glob(pattern), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    return files[0] if files else None


def config_section(*names: str) -> Any:
    cfg = ConfigManager().read()
    cur: Any = cfg
    for name in names:
        if not isinstance(cur, dict):
            return {}
        cur = cur.get(name, {})
    return cur


async def model_summary(agent_name: str, prompt: str, data: dict[str, Any] | None = None) -> str:
    if os.getenv("AGENT_TEST_MODE") == "true":
        return "test-mode summary"
    try:
        return (await ModelRouter().call(agent_name, prompt, data))[:5000]
    except Exception as exc:
        log_agent(agent_name, "ERROR", "model_summary_failed", error=str(exc))
        return ""


async def telegram_send(message: str, level: str = "INFO") -> bool:
    try:
        return await TelegramBot().send(message, level)
    except Exception:
        return False


async def api_snapshot() -> dict[str, Any]:
    api = InternalAPIClient()
    try:
        positions, pnl, risk, health, orders = await asyncio.gather(
            api.get_positions(),
            api.get_pnl(),
            api.get_risk_metrics(),
            api.get_health(),
            api.get_orders(),
            return_exceptions=True,
        )
        return {
            "positions": positions if isinstance(positions, dict) else {},
            "pnl": pnl if isinstance(pnl, dict) else {},
            "risk": risk if isinstance(risk, dict) else {},
            "health": health if isinstance(health, dict) else {},
            "orders": orders if isinstance(orders, list) else [],
        }
    finally:
        await api.close()


def rolling_returns_from_daily_reports(days: int = 60) -> list[float]:
    returns: list[float] = []
    for report in load_recent_reports("intelligence/agents/reports/daily_*.json", days=days):
        data = report.get("data", {})
        pnl = safe_float(data.get("net_pnl") or data.get("pnl") or data.get("daily_pnl") or data.get("gross_pnl"))
        capital = max(1.0, safe_float(data.get("capital") or data.get("capital_base") or 1_000_000.0))
        returns.append(pnl / capital)
    return returns


def simple_sharpe(returns: list[float]) -> float:
    if len(returns) < 2:
        return 0.0
    std = statistics.pstdev(returns)
    if std <= 0:
        return 0.0
    return statistics.mean(returns) / std * math.sqrt(252)
