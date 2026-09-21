#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import select
import sys
import time
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, safe_float, safe_int  # noqa: E402
from agents.shared.strategy_capability import is_constructible  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
IST = ZoneInfo("Asia/Kolkata")
AGENT = "live_dashboard"

try:
    from rich import box
    from rich.columns import Columns
    from rich.console import Console
    from rich.layout import Layout
    from rich.live import Live
    from rich.panel import Panel
    from rich.progress import BarColumn, Progress
    from rich.style import Style
    from rich.table import Table
    from rich.text import Text
except Exception:  # pragma: no cover - exercised only when rich is unavailable
    class Text(str):
        def __new__(cls, value: str = "", style: str | None = None) -> "Text":
            obj = str.__new__(cls, value)
            obj.style = style
            return obj

        def append(self, value: str, style: str | None = None) -> None:
            self.__dict__["_extra"] = self.__dict__.get("_extra", "") + value

    class Panel:
        def __init__(self, renderable: Any, title: str = "", border_style: str = "") -> None:
            self.renderable = renderable
            self.title = title
            self.border_style = border_style

        def __str__(self) -> str:
            return f"{self.title}\n{self.renderable}"

    class Table:
        def __init__(self, *_, title: str = "", **__: Any) -> None:
            self.title = title
            self.rows: list[tuple[Any, ...]] = []
            self.columns: list[str] = []

        def add_column(self, name: str, **_: Any) -> None:
            self.columns.append(name)

        def add_row(self, *values: Any, **_: Any) -> None:
            self.rows.append(values)

        def __str__(self) -> str:
            lines = [" | ".join(self.columns)]
            lines.extend(" | ".join(map(str, row)) for row in self.rows)
            return "\n".join(lines)

    class Layout:
        def __init__(self, name: str | None = None, **_: Any) -> None:
            self.name = name
            self.children: dict[str, "Layout"] = {}
            self.renderable: Any = ""

        def split_column(self, *children: "Layout") -> None:
            self.children.update({c.name or str(i): c for i, c in enumerate(children)})

        def split_row(self, *children: "Layout") -> None:
            self.split_column(*children)

        def __getitem__(self, key: str) -> "Layout":
            return self.children[key]

        def update(self, renderable: Any) -> None:
            self.renderable = renderable

    class Live:
        def __init__(self, renderable: Any, **_: Any) -> None:
            self.renderable = renderable

        def __enter__(self) -> "Live":
            return self

        def __exit__(self, *_: Any) -> None:
            return None

        def update(self, renderable: Any) -> None:
            self.renderable = renderable

    class Console:
        def print(self, *args: Any, **_: Any) -> None:
            print(*args)

    class Columns(list):
        pass

    class Style:
        def __init__(self, *_: Any, **__: Any) -> None:
            pass

    class BarColumn:
        pass

    class Progress:
        pass

    class _Box:
        SIMPLE_HEAVY = None
        ROUNDED = None

    box = _Box()


def _json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _tail_jsonl(path: Path, n: int = 8) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines: list[str] = []
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 1_000_000))
            lines = fh.read().decode("utf-8", errors="ignore").splitlines()[-n:]
    except Exception:
        return []
    out = []
    for line in lines:
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
        except Exception:
            continue
    return out


def _last_json(paths: list[Path]) -> dict[str, Any]:
    existing = [p for p in paths if p.exists()]
    if not existing:
        return {}
    latest = max(existing, key=lambda p: p.stat().st_mtime)
    rows = _tail_jsonl(latest, 20)
    if not rows:
        return {}
    row = dict(rows[-1])
    row["_source_path"] = str(latest.relative_to(ROOT))
    row["_source_mtime_s"] = latest.stat().st_mtime
    return row


def money(value: Any) -> str:
    v = safe_float(value)
    sign = "-" if v < 0 else ""
    return f"{sign}₹{abs(v):,.0f}"


def has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str) and not value.strip():
        return False
    try:
        float(value)
        return True
    except Exception:
        return False


def money_or_dash(value: Any) -> str:
    return money(value) if has_value(value) else "-"


def price_or_dash(value: Any) -> str:
    return f"{safe_float(value):.2f}" if has_value(value) else "-"


def pct_or_dash(value: Any) -> str:
    return f"{safe_float(value):.2f}%" if has_value(value) else "-"


def pct_or_na(value: Any) -> str:
    return f"{safe_float(value):.1f}%" if has_value(value) else "N/A"


def paise_to_inr(value: Any) -> float:
    return safe_float(value) / 100.0


def paise_or_none(value: Any) -> float | None:
    return paise_to_inr(value) if has_value(value) else None


def first_present(data: dict[str, Any], *keys: str, default: Any = 0) -> Any:
    for key in keys:
        if key in data and data.get(key) is not None:
            return data.get(key)
    return default


def first_present_or_none(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data and data.get(key) is not None:
            return data.get(key)
    return None


def ns_age_seconds(value: Any) -> float | None:
    try:
        ns = int(value)
    except Exception:
        return None
    if ns <= 0:
        return None
    return max(0.0, (time.time_ns() - ns) / 1_000_000_000.0)


def age_label(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    if seconds < 90:
        return f"{seconds:.0f}s"
    if seconds < 7200:
        return f"{seconds / 60.0:.0f}m"
    return f"{seconds / 3600.0:.1f}h"


def is_fresh_ns(value: Any, max_age_s: float = 120.0) -> bool:
    age = ns_age_seconds(value)
    return age is not None and age <= max_age_s


def pct_bar(value: Any, width: int = 14) -> str:
    pct = max(0.0, min(100.0, safe_float(value)))
    filled = int(round(width * pct / 100))
    return "█" * filled + "░" * (width - filled)


LATENCY_STAGE_TARGET_US = {
    "feed_to_signal": 10.0,
    "signal": 5.0,
    "risk": 1.0,
    "gateway": 50.0,
    "fill": 50.0,
    "end_to_end": 100.0,
}


LATENCY_STAGE_ALIASES = {
    "feed_to_signal": ("feed_to_signal", "tick_to_signal"),
    "signal": ("signal", "signal_to_order"),
    "risk": ("risk", "risk_check"),
    "gateway": ("gateway", "order_to_ack", "order_to_exchange"),
    "fill": ("fill", "fill_ack"),
    "end_to_end": ("end_to_end", "tick_to_trade"),
}


def layout_child_names(layout: Any) -> list[str]:
    children = getattr(layout, "children", {})
    if isinstance(children, dict):
        return list(children.keys())
    return [str(getattr(child, "name", "")) for child in children if getattr(child, "name", None)]


def discover_internal_api_url(default: str = "http://127.0.0.1:8080") -> str:
    configured = os.getenv("INTERNAL_API_URL")
    if configured:
        return configured.rstrip("/")
    candidates: list[str] = []
    session = _json(ROOT / "void-systems/intelligence/agents/signals/stat_arb_paper_session.json", {})
    if isinstance(session, dict):
        health_url = session.get("health_url")
        if isinstance(health_url, str) and "/internal/health" in health_url:
            candidates.append(health_url.split("/internal/health", 1)[0])
        health_port = session.get("health_port")
        if health_port:
            candidates.append(f"http://127.0.0.1:{safe_int(health_port)}")
    candidates.extend(["http://127.0.0.1:18081", "http://127.0.0.1:18120", "http://127.0.0.1:8080", "http://localhost:8080"])
    seen: set[str] = set()
    for candidate in candidates:
        candidate = candidate.rstrip("/")
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        try:
            with urllib.request.urlopen(candidate + "/internal/health", timeout=0.2) as response:
                if response.status == 200:
                    return candidate
        except Exception:
            continue
    return default.rstrip("/")


class DashboardDataFetcher:
    def __init__(self, base_url: str = "http://127.0.0.1:8080") -> None:
        self.base_url = discover_internal_api_url(base_url)
        self.data: dict[str, Any] = {}
        self.last_update: dict[str, float] = {}
        self.errors: dict[str, str | None] = {}
        self.client: Any | None = None
        try:
            import httpx

            self.client = httpx.AsyncClient(base_url=self.base_url, timeout=httpx.Timeout(0.5, connect=0.2))
        except Exception:
            self.client = None

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()

    async def poll_all(self) -> None:
        await asyncio.gather(
            self.poll("/internal/positions", "positions"),
            self.poll("/internal/pnl", "pnl"),
            self.poll("/internal/risk_metrics", "risk"),
            self.poll("/internal/orders", "orders"),
            self.poll("/internal/health", "health"),
            return_exceptions=True,
        )

    async def poll(self, endpoint: str, key: str) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.data.setdefault(key, {} if key != "orders" else [])
            self.last_update[key] = time.time()
            self.errors[key] = None
            return
        try:
            if self.client is not None:
                response = await self.client.get(endpoint)
                response.raise_for_status()
                self.data[key] = response.json()
            else:
                self.data[key] = await asyncio.to_thread(self._urllib_json, endpoint)
            self.last_update[key] = time.time()
            self.errors[key] = None
        except Exception as exc:
            self.errors[key] = str(exc)

    def _urllib_json(self, endpoint: str) -> Any:
        with urllib.request.urlopen(self.base_url + endpoint, timeout=0.5) as response:
            return json.loads(response.read().decode("utf-8"))

    async def tail_latency_log(self) -> None:
        paths = [ROOT / "void-systems/core/logs/latency.log", ROOT / "logs/latency.log"]
        session = _json(ROOT / "void-systems/intelligence/agents/signals/stat_arb_paper_session.json", {})
        if isinstance(session, dict) and isinstance(session.get("run_dir"), str):
            paths.insert(0, ROOT / session["run_dir"] / "logs/latency.log")
        self.data["latency"] = _last_json(paths)

    async def tail_alerts(self, n: int = 8) -> None:
        rows: list[dict[str, Any]] = []
        for path in [ROOT / "void-systems/intelligence/agents/logs/alerts.jsonl", ROOT / "logs/alerts.log"]:
            file_rows = _tail_jsonl(path, n)
            for row in file_rows:
                row.setdefault("_source_mtime_s", path.stat().st_mtime if path.exists() else 0)
            rows.extend(file_rows)
        rows.sort(key=lambda r: safe_float(r.get("ts_ns")) or safe_float(r.get("_source_mtime_s")) * 1_000_000_000, reverse=True)
        self.data["alerts"] = rows[:n]

    async def read_signals(self) -> None:
        files = [
            "void-systems/intelligence/agents/signals/market_regime.json",
            "void-systems/intelligence/agents/signals/regime_strategy_matrix.json",
            "void-systems/intelligence/agents/signals/cross_asset_signals.json",
            "void-systems/intelligence/agents/signals/alternative_data.json",
            "void-systems/intelligence/agents/signals/news_events.json",
            "void-systems/intelligence/agents/signals/intraday_state.json",
            "void-systems/intelligence/agents/signals/broker_health.json",
            "void-systems/intelligence/agents/signals/strategy_lifecycle.json",
            "void-systems/intelligence/agents/signals/stat_arb_paper_session.json",
            "void-systems/intelligence/agents/signals/basis_arb_state.json",
            "void-systems/intelligence/agents/signals/intraday_mr_state.json",
            "void-systems/intelligence/agents/signals/paper_strategy_scope.json",
        ]
        for filepath in files:
            path = ROOT / filepath
            self.data[path.stem] = _json(path, {})

    async def refresh_once(self) -> None:
        await self.poll_all()
        await self.tail_latency_log()
        await self.tail_alerts()
        await self.read_signals()
        await self.read_position_costs()
        self.data["agent_health"] = self._agent_health()

    async def read_position_costs(self) -> None:
        session = self.data.get("stat_arb_paper_session") if isinstance(self.data.get("stat_arb_paper_session"), dict) else {}
        candidates = []
        run_dir = session.get("run_dir")
        if isinstance(run_dir, str) and run_dir:
            candidates.append(ROOT / run_dir / "logs/trades.log")
        candidates.extend([ROOT / "logs/trades.log"])
        path = next((item for item in candidates if item.exists()), None)
        self.data["position_costs"] = self._position_costs_from_trades(path) if path else {}

    def _position_costs_from_trades(self, path: Path, max_lines: int = 5000) -> dict[str, Any]:
        rows = _tail_jsonl(path, max_lines)
        order_side: dict[int, str] = {}
        state: dict[str, dict[str, float]] = {}
        for row in rows:
            event = row.get("event")
            cl_ord_id = safe_int(row.get("cl_ord_id"))
            if event == "order_accepted" and cl_ord_id:
                order_side[cl_ord_id] = str(row.get("side") or "").upper()
                continue
            if event != "fill":
                continue
            symbol = str(row.get("symbol") or "")
            side = order_side.get(cl_ord_id, "")
            qty_abs = abs(safe_float(row.get("qty")))
            price = safe_float(row.get("price") or paise_to_inr(row.get("price_paise")))
            if not symbol or side not in {"BUY", "SELL"} or qty_abs <= 0 or price <= 0:
                continue
            signed_qty = qty_abs if side == "BUY" else -qty_abs
            current = state.setdefault(symbol, {"qty": 0.0, "avg_price": 0.0, "realized_pnl": 0.0})
            old_qty = current["qty"]
            old_avg = current["avg_price"]
            if old_qty == 0 or (old_qty > 0 and signed_qty > 0) or (old_qty < 0 and signed_qty < 0):
                new_qty = old_qty + signed_qty
                current["avg_price"] = ((abs(old_qty) * old_avg) + (abs(signed_qty) * price)) / max(1e-9, abs(new_qty))
                current["qty"] = new_qty
                continue
            closing_qty = min(abs(old_qty), abs(signed_qty))
            if old_qty > 0:
                current["realized_pnl"] += (price - old_avg) * closing_qty
            else:
                current["realized_pnl"] += (old_avg - price) * closing_qty
            new_qty = old_qty + signed_qty
            current["qty"] = new_qty
            if new_qty == 0:
                current["avg_price"] = 0.0
            elif (old_qty > 0 > new_qty) or (old_qty < 0 < new_qty):
                current["avg_price"] = price
        return {symbol: row for symbol, row in state.items() if abs(row.get("qty", 0.0)) > 0}

    def _agent_health(self) -> dict[str, Any]:
        now = time.time()
        rows = []
        for path in (ROOT / "void-systems/intelligence/agents/logs").glob("*.jsonl"):
            if path.name in {"agents.jsonl", "alerts.jsonl"}:
                continue
            age = now - path.stat().st_mtime
            last = _tail_jsonl(path, 1)
            level = str(last[-1].get("level", "")).upper() if last else ""
            if level in {"ERROR", "CRITICAL"} and age <= 21_600:
                status = "failed"
            elif level in {"WARN", "WARNING"} and age <= 21_600:
                status = "degraded"
            elif age <= 3600:
                status = "healthy"
            else:
                status = "idle"
            rows.append({"name": path.stem, "status": status, "age_s": age, "level": level, "last_message": last[-1].get("message") if last else ""})
        return {
            "healthy": sum(1 for r in rows if r["status"] == "healthy"),
            "idle": sum(1 for r in rows if r["status"] == "idle"),
            "degraded": sum(1 for r in rows if r["status"] == "degraded"),
            "failed": sum(1 for r in rows if r["status"] == "failed"),
            "agents": sorted(rows, key=lambda r: ({"failed": 0, "degraded": 1, "healthy": 2, "idle": 3}.get(r["status"], 4), r["name"])),
        }


class LiveDashboard:
    def __init__(self, mode: str = "paper", view: int = 1) -> None:
        self.mode = mode.upper()
        self.fetcher = DashboardDataFetcher()
        self.console = Console()
        self.layout = self.build_layout()
        self.running = True
        self.view = view
        self.alerts: deque[str] = deque(maxlen=100)
        self.show_agents = False
        self.show_latency_detail = False
        self.show_help = False
        self.kill_confirm_stage = 0
        self.kill_switch_confirmed = False

    def build_layout(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="top_row", size=10),
            Layout(name="positions", size=10),
            Layout(name="mid_row", size=8),
            Layout(name="agents", size=3),
            Layout(name="alerts", size=8),
            Layout(name="footer", size=3),
        )
        layout["top_row"].split_row(Layout(name="pnl", ratio=1), Layout(name="risk", ratio=1), Layout(name="latency", ratio=1))
        layout["mid_row"].split_row(Layout(name="strategies", ratio=1), Layout(name="signals", ratio=1))
        return layout

    def session_status(self) -> tuple[str, str]:
        now = datetime.now(IST)
        hhmm = now.hour * 100 + now.minute
        if 900 <= hhmm < 915:
            return "PRE-OPEN", "yellow"
        if 915 <= hhmm < 1530:
            return "MARKET OPEN", "bright_green"
        if 1530 <= hhmm < 1600:
            return "MARKET CLOSED", "bright_red"
        return "OFFLINE", "dim"

    def render_header(self) -> Panel:
        health = self.fetcher.data.get("health", {}) if isinstance(self.fetcher.data.get("health"), dict) else {}
        api_error = self.fetcher.errors.get("health")
        status, color = self.session_status()
        if api_error:
            status, color = "API OFFLINE", "blink bright_red"
        elif health.get("risk_locked"):
            status, color = "RISK LOCKED", "blink bright_red"
        elif health.get("paused"):
            status, color = "PAUSED", "bright_yellow"
        now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        api = getattr(self.fetcher, "base_url", "-").replace("http://", "")
        ticks = safe_int(health.get("tick_count_per_minute") or health.get("messages"))
        text = Text(f" AI PROP FIRM    {now}    MODE: {self.mode.upper()}    {status}    API: {api}    TICKS/MIN: {ticks:,}", style=f"bold {color}")
        return Panel(text, border_style="blue")

    @staticmethod
    def pnl_color(value: Any) -> str:
        v = safe_float(value)
        return "bright_green" if v > 0 else ("bright_red" if v < 0 else "white")

    def render_pnl(self, pnl: dict[str, Any]) -> Text:
        if self.fetcher.errors.get("pnl"):
            return Text("PNL API offline\nNo live paper PnL available", style="bright_red")
        net = safe_float(first_present(pnl, "pnl_today_net_inr", "net_pnl", "daily_pnl", "pnl", default=paise_to_inr(pnl.get("daily_pnl_paise"))))
        gross = safe_float(first_present(pnl, "pnl_today_gross_inr", "gross_pnl", default=net))
        costs = safe_float(first_present(pnl, "pnl_today_costs_inr", "costs", default=0))
        unreal = safe_float(first_present(pnl, "pnl_unrealized_inr", "unrealized_pnl", default=paise_to_inr(pnl.get("unrealized_pnl_paise"))))
        realized = safe_float(first_present(pnl, "pnl_realized_inr", "realized_pnl", default=paise_to_inr(pnl.get("realized_pnl_paise"))))
        total = safe_float(first_present(pnl, "total_pnl_inr", "total_pnl", default=paise_to_inr(pnl.get("total_pnl_paise"))))
        trades = safe_int(pnl.get("trade_count_today") or pnl.get("trades"))
        wins = safe_int(pnl.get("win_count_today") or pnl.get("wins"))
        losses = safe_int(pnl.get("loss_count_today") or pnl.get("losses"))
        win_rate = wins / trades * 100.0 if trades else safe_float(pnl.get("win_rate_pct_today"))
        arrow = "▲" if net > 0 else ("▼" if net < 0 else "•")
        return Text(
            f"NET:    {money(net)} {arrow}\n"
            f"Gross:  {money(gross)}\n"
            f"Costs:  {money(costs)}\n"
            f"Unreal: {money(unreal)}\n"
            f"Real:   {money(realized)}  Total: {money(total)}\n"
            "----------------\n"
            f"Trades: {trades}  W:{wins}  L:{losses}\n"
            f"Win Rate: {win_rate:.1f}%\n"
            f"Week: {money(first_present(pnl, 'pnl_week_inr', 'weekly_pnl', default=paise_to_inr(pnl.get('weekly_pnl_paise'))))}",
            style=self.pnl_color(net),
        )

    @staticmethod
    def risk_color(pct: Any) -> str:
        v = safe_float(pct)
        if v >= 95:
            return "blink bold bright_red"
        if v >= 80:
            return "bright_red"
        if v >= 60:
            return "bright_yellow"
        return "bright_green"

    def risk_border_color(self, risk: dict[str, Any]) -> str:
        dll = self._dll_used_pct(risk)
        risk_values = [dll]
        for value in (
            first_present_or_none(risk, "position_limit_used_pct"),
            first_present_or_none(risk, "margin_used_pct", "margin_utilization"),
        ):
            if has_value(value):
                risk_values.append(safe_float(value))
        return self.risk_color(max(risk_values))

    def _dll_used_pct(self, risk: dict[str, Any]) -> float:
        explicit = risk.get("dll_used_pct")
        if explicit is not None:
            return safe_float(explicit)
        limit = abs(safe_float(risk.get("daily_loss_limit_inr") or paise_to_inr(risk.get("daily_loss_limit_paise"))))
        pnl = safe_float(risk.get("daily_pnl_inr") or paise_to_inr(risk.get("daily_pnl_paise")))
        return max(0.0, abs(min(0.0, pnl)) / limit * 100.0) if limit else 0.0

    def render_risk(self, risk: dict[str, Any]) -> Text:
        if self.fetcher.errors.get("risk"):
            return Text("Risk API offline\nNo live risk metrics available", style="bright_red")
        dll = self._dll_used_pct(risk)
        pos_raw = first_present_or_none(risk, "position_limit_used_pct")
        margin_raw = first_present_or_none(risk, "margin_used_pct", "margin_utilization")
        pos = safe_float(pos_raw) if has_value(pos_raw) else None
        margin = safe_float(margin_raw) if has_value(margin_raw) else None
        kill = bool(risk.get("kill_switch_active") or risk.get("risk_locked"))
        paused = bool(risk.get("paused"))
        exposure = first_present(risk, "gross_exposure_inr", "gross_exposure", default=paise_to_inr(risk.get("gross_exposure_paise")))
        pos_line = f"POS: {pct_or_na(pos_raw):>5} {pct_bar(pos)}" if pos is not None else f"POS: {'N/A':>5} {'░' * 14}"
        margin_line = f"MGN: {pct_or_na(margin_raw):>5} {pct_bar(margin)}" if margin is not None else f"MGN: {'N/A':>5} {'░' * 14}"
        risk_values = [dll]
        if pos is not None:
            risk_values.append(pos)
        if margin is not None:
            risk_values.append(margin)
        return Text(
            f"DLL: {dll:5.1f}% {pct_bar(dll)}\n"
            f"{pos_line}\n"
            f"{margin_line}\n"
            "----------------\n"
            f"EXPOSURE: {money(exposure)}\n"
            f"ORD/FILL/REJ: {safe_int(risk.get('orders'))}/{safe_int(risk.get('fills'))}/{safe_int(risk.get('rejects'))}\n"
            f"FILL/REJECT: {safe_float(risk.get('fill_rate')):.1f}%/{safe_float(risk.get('reject_rate') or risk.get('rejection_rate')):.1f}%\n"
            f"STATE: {'PAUSED' if paused else 'ACTIVE'}  KILL SW: {'TRIGGERED' if kill else 'ARMED'}",
            style="blink bright_red" if kill else self.risk_color(max(risk_values)),
        )

    @staticmethod
    def latency_color(metric: str, value: Any) -> str:
        v = safe_float(value)
        if metric in LATENCY_STAGE_TARGET_US:
            target = LATENCY_STAGE_TARGET_US[metric]
            return "bright_green" if v <= target else ("bright_yellow" if v <= target * 2 else "bright_red")
        if metric == "order_to_ack":
            return "bright_green" if v < 500 else ("bright_yellow" if v < 2000 else "bright_red")
        if metric == "tick_to_trade":
            return "bright_green" if v < 100 else ("bright_yellow" if v < 500 else "bright_red")
        if metric == "feed_staleness":
            return "bright_green" if v < 5 else ("bright_yellow" if v < 15 else "bright_red")
        return "bright_green" if v < 50 else ("bright_yellow" if v < 100 else "bright_red")

    def latency_stage_value(self, latency: dict[str, Any], stage: str, percentile: str) -> float:
        for alias in LATENCY_STAGE_ALIASES.get(stage, (stage,)):
            value = latency.get(f"{alias}_{percentile}_us")
            if value is not None:
                return safe_float(value)
        if percentile == "p99":
            return self.latency_stage_value(latency, stage, "p95")
        if percentile == "p95":
            return self.latency_stage_value(latency, stage, "p50")
        return 0.0

    def latency_flag(self, stage: str, value: Any) -> str:
        v = safe_float(value)
        target = LATENCY_STAGE_TARGET_US.get(stage, 100.0)
        if v <= target:
            return "OK"
        if v <= target * 2:
            return "WARN"
        return "SLOW"

    def render_latency(self, latency: dict[str, Any]) -> Text:
        if self.fetcher.errors.get("health"):
            sample_age = safe_float(latency.get("latency_sample_age_s"))
            return Text(
                "API offline - latency is not live\n"
                f"Last latency sample age: {sample_age:.1f}s\n"
                "Feed: DISCONNECTED",
                style="bright_red",
            )
        feed = self.latency_stage_value(latency, "feed_to_signal", "p99")
        sig = self.latency_stage_value(latency, "signal", "p99")
        risk = self.latency_stage_value(latency, "risk", "p99")
        gateway = self.latency_stage_value(latency, "gateway", "p99")
        fill = self.latency_stage_value(latency, "fill", "p99")
        e2e = self.latency_stage_value(latency, "end_to_end", "p99")
        lag = safe_float(latency.get("feed_staleness_ms"))
        connected = latency.get("feed_connected", True)
        sample_age = safe_float(latency.get("latency_sample_age_s"))
        orders = safe_int(latency.get("hft_orders") or latency.get("orders"))
        fills = safe_int(latency.get("hft_fills") or latency.get("fills"))
        cancels = safe_int(latency.get("hft_cancels") or latency.get("cancels"))
        rejects = safe_int(latency.get("hft_rejects") or latency.get("rejects"))
        gaps = safe_int(latency.get("book_gaps") or latency.get("hft_book_gaps"))
        stale = safe_int(latency.get("stale_feed_events") or latency.get("hft_stale_feed_events"))

        if self.show_latency_detail:
            rows = [
                ("Feed->Signal", "feed_to_signal"),
                ("Signal calc", "signal"),
                ("Risk check", "risk"),
                ("Gateway", "gateway"),
                ("Fill path", "fill"),
                ("End-to-end", "end_to_end"),
            ]
            lines = ["STAGE           p50   p95   p99  SLA"]
            for label, stage in rows:
                p50 = self.latency_stage_value(latency, stage, "p50")
                p95 = self.latency_stage_value(latency, stage, "p95")
                p99 = self.latency_stage_value(latency, stage, "p99")
                target = LATENCY_STAGE_TARGET_US[stage]
                lines.append(f"{label:<13}{p50:>4.0f}{p95:>6.0f}{p99:>6.0f}  <{target:.0f}us {self.latency_flag(stage, p99)}")
            lines.extend(
                [
                    f"ORD/FILL/CXL/REJ: {orders}/{fills}/{cancels}/{rejects}",
                    f"GAPS/STALE: {gaps}/{stale}  Feed: {'CONNECTED' if connected else 'DISCONNECTED'}",
                    f"Feed lag: {lag:.1f}ms  Sample age: {sample_age:.1f}s",
                ]
            )
            return Text("\n".join(lines), style=self.latency_color("end_to_end", e2e))

        return Text(
            f"Feed->Signal p99: {feed:>4.0f}us {self.latency_flag('feed_to_signal', feed)}\n"
            f"Signal calc p99:  {sig:>4.0f}us {self.latency_flag('signal', sig)}\n"
            f"Risk check p99:   {risk:>4.0f}us {self.latency_flag('risk', risk)}\n"
            f"Gateway p99:      {gateway:>4.0f}us {self.latency_flag('gateway', gateway)}\n"
            f"Fill path p99:    {fill:>4.0f}us {self.latency_flag('fill', fill)}\n"
            f"End-to-end p99:   {e2e:>4.0f}us {self.latency_flag('end_to_end', e2e)}\n"
            "----------------\n"
            f"Feed lag: {lag:.1f}ms  Age: {sample_age:.1f}s\n"
            f"Feed: {'CONNECTED' if connected else 'DISCONNECTED'}  ORD/FILL/REJ: {orders}/{fills}/{rejects}",
            style=self.latency_color("end_to_end", e2e),
        )

    def render_positions(self, positions: Any) -> Table | Text:
        if self.fetcher.errors.get("positions"):
            return Text("Positions API offline - no live book available", style="bright_red")
        health = self.fetcher.data.get("health", {}) if isinstance(self.fetcher.data.get("health"), dict) else {}
        instruments = health.get("instruments", {}) if isinstance(health.get("instruments"), dict) else {}
        costs = self.fetcher.data.get("position_costs", {}) if isinstance(self.fetcher.data.get("position_costs"), dict) else {}
        raw_rows = positions if isinstance(positions, list) else positions.get("positions", []) if isinstance(positions, dict) else []
        if isinstance(raw_rows, dict):
            rows = [{"instrument": key, "instrument_key": key, **(value if isinstance(value, dict) else {})} for key, value in raw_rows.items()]
        else:
            rows = raw_rows if isinstance(raw_rows, list) else []
        if not rows:
            return Text("No open positions", style="dim")
        table = Table(box=box.SIMPLE_HEAVY)
        for name in ["INSTRUMENT", "SIDE", "QTY", "AVG PRICE", "LTP", "PNL", "PNL%", "EXPOSURE", "LIMIT USED%"]:
            table.add_column(name, no_wrap=True)
        rows = sorted(rows, key=lambda r: abs(safe_float(first_present_or_none(r, "pnl", "pnl_inr", "pnl_paise") or first_present_or_none(r, "value", "value_paise"))), reverse=True)[:10]
        for row in rows:
            key = str(row.get("instrument") or row.get("symbol") or row.get("instrument_key") or "-")
            live = instruments.get(key) if isinstance(instruments.get(key), dict) else {}
            cost = costs.get(key) if isinstance(costs.get(key), dict) else {}
            qty_value = first_present_or_none(row, "qty", "quantity", "net_qty", "net_quantity")
            qty = safe_float(qty_value)
            side = str(row.get("side") or row.get("position_side") or ("LONG" if qty > 0 else ("SHORT" if qty < 0 else "-"))).upper()
            avg_price = first_present_or_none(cost, "avg_price")
            if avg_price is None:
                avg_price = first_present_or_none(row, "avg_price", "average_price", "entry_price")
            ltp = first_present_or_none(row, "ltp", "last_price", "mark_price")
            if ltp is None:
                ltp = first_present_or_none(live, "ltp", "last_price", "mid")
            pnl_value = first_present_or_none(row, "pnl", "pnl_inr")
            if pnl_value is None:
                pnl_value = paise_or_none(first_present_or_none(row, "pnl_paise", "unrealized_pnl_paise"))
            if pnl_value is None and has_value(avg_price) and has_value(ltp) and qty:
                pnl_value = (safe_float(ltp) - safe_float(avg_price)) * qty
            exposure_value = first_present_or_none(row, "exposure", "exposure_inr", "value")
            if exposure_value is None:
                exposure_value = paise_or_none(first_present_or_none(row, "value_paise", "exposure_paise"))
            if exposure_value is None and ltp is not None:
                exposure_value = abs(qty * safe_float(ltp))
            pnl_pct = first_present_or_none(row, "pnl_pct", "pnl_percent")
            if pnl_pct is None and pnl_value is not None and has_value(avg_price) and qty:
                basis = abs(safe_float(avg_price) * qty)
                if basis > 0:
                    pnl_pct = safe_float(pnl_value) / basis * 100.0
            limit = first_present_or_none(row, "limit_used_pct", "position_limit_used_pct")
            limit_num = safe_float(limit)
            pnl_num = safe_float(pnl_value) if pnl_value is not None else 0.0
            style = "bright_red" if pnl_num < 0 or limit_num > 95 else ("bright_yellow" if limit_num > 80 else ("bright_cyan" if qty > 0 else "bright_magenta" if qty < 0 else "white"))
            table.add_row(
                key[:22],
                side,
                f"{qty:g}",
                price_or_dash(avg_price),
                price_or_dash(ltp),
                money_or_dash(pnl_value),
                pct_or_dash(pnl_pct),
                money_or_dash(exposure_value),
                pct_or_dash(limit),
                style=style,
            )
        return table

    def dashboard_latency(self, data: dict[str, Any]) -> dict[str, Any]:
        merged = data.get("latency", {}) if isinstance(data.get("latency"), dict) else {}
        health = data.get("health", {}) if isinstance(data.get("health"), dict) else {}
        risk = data.get("risk", {}) if isinstance(data.get("risk"), dict) else {}
        health_latency = health.get("latency") if isinstance(health.get("latency"), dict) else {}
        out = dict(merged)
        mapping = {
            "feed_to_signal": ("feed_to_signal", "tick_to_signal"),
            "signal": ("signal", "signal_to_order"),
            "risk": ("risk", "risk_check"),
            "gateway": ("gateway", "order_to_ack"),
            "fill": ("fill",),
            "end_to_end": ("end_to_end", "tick_to_trade"),
        }
        for source, targets in mapping.items():
            row = health_latency.get(source)
            if isinstance(row, dict):
                for percentile in ("p50_us", "p95_us", "p99_us"):
                    if row.get(percentile) is None:
                        continue
                    for target in targets:
                        out.setdefault(f"{target}_{percentile}", row.get(percentile))
        source_mtime = safe_float(out.get("_source_mtime_s"))
        if source_mtime:
            out["latency_sample_age_s"] = max(0.0, time.time() - source_mtime)
        if health:
            if health.get("order_ack_delay_ms") is not None:
                out.setdefault("order_to_ack_p99_us", safe_float(health.get("order_ack_delay_ms")) * 1000.0)
                out.setdefault("gateway_p99_us", safe_float(health.get("order_ack_delay_ms")) * 1000.0)
            last_tick_ns = safe_float(health.get("last_tick_timestamp"))
            if last_tick_ns > 100_000_000_000_000_000:
                out.setdefault("feed_staleness_ms", max(0.0, (time.time_ns() - last_tick_ns) / 1_000_000.0))
            out.setdefault("feed_connected", bool(health.get("ok")) and safe_int(health.get("tick_count_per_minute")) > 0)
            out.setdefault("messages", health.get("messages") or health.get("tick_count_per_minute"))
            out.setdefault("paused", health.get("paused"))
            out.setdefault("risk_locked", health.get("risk_locked"))
            if health_latency:
                out["latency_sample_age_s"] = 0.0
        if self.fetcher.errors.get("health"):
            out["feed_connected"] = False
            out.setdefault("latency_sample_age_s", safe_float(out.get("latency_sample_age_s")))
        orders_obj = data.get("orders")
        order_count = len(orders_obj) if isinstance(orders_obj, list) else 0
        out.setdefault("hft_orders", first_present(risk, "orders", "total_orders", default=out.get("orders") or order_count))
        out.setdefault("hft_fills", first_present(risk, "fills", "total_fills", default=out.get("fills")))
        out.setdefault("hft_cancels", first_present(risk, "cancels", "cancelled", "canceled", default=out.get("cancels")))
        out.setdefault("hft_rejects", first_present(risk, "rejects", "rejections", "rejected", default=out.get("rejects")))
        out.setdefault("hft_fill_rate_pct", first_present(risk, "fill_rate", "fill_rate_pct", default=0))
        out.setdefault("hft_reject_rate_pct", first_present(risk, "reject_rate", "rejection_rate", "reject_rate_pct", default=0))
        out.setdefault("hft_book_gaps", first_present(risk, "book_gaps", "market_data_gaps", default=0))
        out.setdefault("hft_stale_feed_events", first_present(risk, "stale_feed_events", default=0))
        out.setdefault("kill_switches", first_present(risk, "kill_switches", "kill_switch_count", default=1 if risk.get("risk_locked") else 0))
        return out

    def render_strategies(self, data: dict[str, Any]) -> Text:
        state = data.get("intraday_state") if isinstance(data.get("intraday_state"), dict) else {}
        lifecycle = data.get("strategy_lifecycle") if isinstance(data.get("strategy_lifecycle"), dict) else {}
        strategies = state.get("strategies") or lifecycle.get("strategies") or {}
        if not isinstance(strategies, dict) or not strategies:
            session = data.get("stat_arb_paper_session") if isinstance(data.get("stat_arb_paper_session"), dict) else {}
            coverage = session.get("strategy_coverage") if isinstance(session.get("strategy_coverage"), dict) else {}
            if coverage:
                api_online = not self.fetcher.errors.get("health") and bool(data.get("health"))
                session_age = ns_age_seconds(session.get("updated_ns") or session.get("ts_ns"))
                if not api_online and (session_age is None or session_age > 120):
                    return Text(
                        "Stat-arb paper session is offline\n"
                        f"Last manifest age: {age_label(session_age)}\n"
                        "Restart paper engine to resume live strategy state.",
                        style="bright_red",
                    )
                risk = data.get("risk", {}) if isinstance(data.get("risk"), dict) else {}
                pairs = session.get("pairs") if isinstance(session.get("pairs"), list) else []
                state_label = session.get("status", "RUNNING") if api_online else f"STALE {age_label(session_age)}"
                lines = [
                    f"{state_label:<5} {session.get('active_strategy', 'stat_arb'):<18} Ord/Fills: {safe_int(risk.get('orders'))}/{safe_int(risk.get('fills'))}",
                    f"SAFE  paper only          Restarts: {safe_int(session.get('restarts'))}  Pos: {safe_int(data.get('positions', {}).get('count') if isinstance(data.get('positions'), dict) else 0)}",
                ]
                labels = {
                    "pairs": f"{len(pairs)} pairs",
                    "basis_arb": "data ready" if coverage.get("basis_arb") else "no data",
                    "intraday_mr": "data ready" if coverage.get("intraday_mr") else "no data",
                }
                # MFT-079: `coverage` says whether DATA is configured for a
                # construction (e.g. "at least one pair passed the screen"),
                # never whether the engine can trade it -- it comes from
                # void-systems/infrastructure/ops/scripts/prepare_stat_arb_paper_config.py, which computes
                # it from instrument availability alone. Rendering it as a
                # green "ON" (as this used to do unconditionally) claimed
                # market_making, basis_arb, pairs, intraday_mr and etf_arb
                # were live strategies; strategy_factory.h has never had any
                # of them, so is_constructible() is the ground truth checked
                # here instead. "etf_arb" was dropped from the loop entirely:
                # no void-systems/intelligence/agents/layer6_strategy/ agent computes it at all, so the
                # flag had nothing genuine behind it even as a data-readiness
                # signal. If a strategy is ever registered in the factory,
                # is_constructible() will say so and this panel can show "ON"
                # for it again without another code change here.
                for name in ("pairs", "basis_arb", "intraday_mr"):
                    raw = coverage.get(name)
                    data_ready = raw is True or (isinstance(raw, str) and raw not in {"", "false", "False"})
                    if is_constructible(name):
                        marker = "ON" if data_ready else "WAIT"
                    else:
                        marker = "ADV" if data_ready else "OFF"
                    lines.append(f"{marker:<5} {name:<18} {labels.get(name, '')}")
                lines.append("ADV = advisory research only, not constructible in strategy_factory.h")
                return Text("\n".join(lines), style="yellow")
            return Text("No strategy state available for this API target", style="dim")
        lines = []
        for name, row in strategies.items():
            row = row if isinstance(row, dict) else {}
            status = str(row.get("status") or ("ON" if row.get("enabled") else "OFF")).upper()
            mark = "OK" if status == "ON" else ("PAUSE" if status == "PAUSED" else "OFF")
            lines.append(f"{mark:<5} {name:<18} {money(row.get('pnl')):<10} Fills:{safe_int(row.get('fills'))} {row.get('reason','')}")
        return Text("\n".join(lines))

    def render_signals(self, data: dict[str, Any]) -> Text:
        regime = data.get("market_regime", {}) if isinstance(data.get("market_regime"), dict) else {}
        matrix = data.get("regime_strategy_matrix", {}) if isinstance(data.get("regime_strategy_matrix"), dict) else {}
        cross = data.get("cross_asset_signals", {}) if isinstance(data.get("cross_asset_signals"), dict) else {}
        alt = data.get("alternative_data", {}) if isinstance(data.get("alternative_data"), dict) else {}
        news = data.get("news_events", {}) if isinstance(data.get("news_events"), dict) else {}
        session = data.get("stat_arb_paper_session", {}) if isinstance(data.get("stat_arb_paper_session"), dict) else {}
        events = news.get("events") if isinstance(news, dict) else []
        events = events if isinstance(events, list) else []
        regime_age = ns_age_seconds(regime.get("ts_ns"))
        alt_age = ns_age_seconds(alt.get("ts_ns"))
        regime_label = matrix.get("current_regime") if matrix.get("current_regime") not in {None, "", "UNKNOWN"} else regime.get("regime", regime.get("market_regime"))
        if regime_age is not None and regime_age > 21_600:
            regime_label = f"{regime_label or '-'} (stale {age_label(regime_age)})"
        vix = first_present_or_none(matrix, "vix_level")
        if not has_value(vix) or safe_float(vix) == 0:
            vix = first_present_or_none(regime.get("indicators", {}) if isinstance(regime.get("indicators"), dict) else {}, "vix")
        if (not has_value(vix) or safe_float(vix) == 0) and (alt_age is None or alt_age > 21_600):
            vix_text = "-"
        else:
            vix_text = f"{safe_float(vix):.1f}" if has_value(vix) else "-"
        pcr = first_present_or_none(alt, "pcr", "pcr_nifty")
        pcr_text = f"{safe_float(pcr):.2f}" if has_value(pcr) and not (safe_float(pcr) == 0 and alt_age and alt_age > 21_600) else "-"
        fii = first_present_or_none(alt, "fii_net", "fii_net_inr_today")
        fii_text = money(fii) if has_value(fii) and not (safe_float(fii) == 0 and alt_age and alt_age > 21_600) else "-"
        cross_signals = cross.get("signals") if isinstance(cross.get("signals"), dict) else {}
        vix_regime = ""
        if isinstance(cross_signals.get("india_vix"), dict):
            vix_regime = str(cross_signals["india_vix"].get("regime") or "")
        pair_count = len(session.get("pairs", [])) if isinstance(session.get("pairs"), list) else 0
        api_online = not self.fetcher.errors.get("health") and bool(data.get("health"))
        session_age = ns_age_seconds(session.get("updated_ns") or session.get("ts_ns"))
        if session and not api_online and (session_age is None or session_age > 120):
            stat_arb_status = f"OFFLINE stale {age_label(session_age)}"
        else:
            stat_arb_status = str(session.get("status", "-"))
        lines = [
            f"Market: {regime_label or '-'}",
            f"VIX:    {vix_text}{(' ' + vix_regime) if vix_regime and vix_regime != 'UNKNOWN' else ''}",
            f"PCR:    {pcr_text}",
            f"FII:    {fii_text}",
            f"StatArb:{stat_arb_status}  Pairs:{pair_count}  Instruments:{len(session.get('instrument_keys', [])) if isinstance(session.get('instrument_keys'), list) else '-'}",
            "----------------",
        ]
        if not events:
            lines.append("No fresh news/events signal loaded")
        lines.extend(str(e.get("headline") if isinstance(e, dict) else e)[:70] for e in events[:3])
        return Text("\n".join(lines))

    def render_agent_health(self, health: dict[str, Any]) -> Panel:
        total = safe_int(health.get("healthy")) + safe_int(health.get("idle")) + safe_int(health.get("degraded")) + safe_int(health.get("failed"))
        healthy = safe_int(health.get("healthy"))
        idle = safe_int(health.get("idle"))
        degraded = safe_int(health.get("degraded"))
        failed = safe_int(health.get("failed"))
        if self.show_agents:
            table = Table(title="Agent Health", box=box.SIMPLE_HEAVY)
            table.add_column("Agent")
            table.add_column("Status")
            table.add_column("Age")
            table.add_column("Last")
            for row in health.get("agents", [])[:18]:
                table.add_row(row["name"], row["status"], age_label(safe_float(row["age_s"])), str(row.get("last_message") or row.get("level") or "")[:28])
            return Panel(table, border_style="cyan")
        active_pct = (healthy + idle) / max(1, total) * 100.0
        return Panel(Text(f"{total} agents: {pct_bar(active_pct, 40)} {healthy} ACTIVE  {idle} IDLE  {degraded} WARN  {failed} FAIL"), border_style="cyan")

    def render_alerts(self, alerts: list[dict[str, Any]]) -> Text:
        if not alerts:
            return Text("No alerts", style="dim")
        ages = []
        for row in alerts:
            age = ns_age_seconds(row.get("ts_ns"))
            if age is None and row.get("_source_mtime_s"):
                age = max(0.0, time.time() - safe_float(row.get("_source_mtime_s")))
            if age is not None:
                ages.append(age)
        if ages and min(ages) > 21_600:
            return Text(f"No fresh alerts. Latest alert source is stale ({age_label(min(ages))} old).", style="dim")
        lines = []
        for row in alerts[:8]:
            level = str(row.get("level") or "INFO").upper()
            msg = row.get("message") or row.get("event") or row
            ts = row.get("ts_ist") or ""
            time_label = str(ts)[11:19] if ts else "--:--:--"
            age = ns_age_seconds(row.get("ts_ns"))
            if age is None and row.get("_source_mtime_s"):
                age = max(0.0, time.time() - safe_float(row.get("_source_mtime_s")))
            if age is not None and age > 21_600:
                time_label = f"stale {age_label(age)}"
            marker = {"CRITICAL": "RED", "WARNING": "WARN", "WARN": "WARN", "INFO": "INFO", "DEBUG": "DBG"}.get(level, "INFO")
            lines.append(f"{time_label} {marker:<4} {msg}")
        return Text("\n".join(lines))

    def render_footer(self) -> Panel:
        return Panel(Text("[P]ause view  [R]esume view  [K]ill confirm demo  [A]gents  [L]HFT latency  [T]rades  [Q]uit  [H]elp  (read-only monitor)", style="dim"), border_style="white")

    def update_layout(self) -> None:
        d = self.fetcher.data
        self.layout["header"].update(self.render_header())
        pnl = d.get("pnl", {}) if isinstance(d.get("pnl"), dict) else {}
        pnl_value = first_present(pnl, "pnl_today_net_inr", "daily_pnl", "pnl", default=paise_to_inr(pnl.get("daily_pnl_paise")))
        self.layout["pnl"].update(Panel(self.render_pnl(pnl), title="PNL TODAY", border_style=self.pnl_color(pnl_value)))
        self.layout["risk"].update(Panel(self.render_risk(d.get("risk", {})), title="RISK", border_style=self.risk_border_color(d.get("risk", {}))))
        latency_title = "HFT LATENCY p50/p95/p99" if self.show_latency_detail else "HFT LATENCY p99"
        self.layout["latency"].update(Panel(self.render_latency(self.dashboard_latency(d)), title=latency_title, border_style="cyan"))
        self.layout["positions"].update(Panel(self.render_positions(d.get("positions", {})), title="OPEN POSITIONS", border_style="blue"))
        self.layout["strategies"].update(Panel(self.render_strategies(d), title="STRATEGIES", border_style="magenta"))
        self.layout["signals"].update(Panel(self.render_signals(d), title="SIGNALS", border_style="yellow"))
        self.layout["agents"].update(self.render_agent_health(d.get("agent_health", {})))
        self.layout["alerts"].update(Panel(self.render_alerts(d.get("alerts", [])), title="ALERTS", border_style="white"))
        self.layout["footer"].update(self.render_footer())

    async def run(self) -> None:
        async def poll_loop() -> None:
            while self.running:
                await self.fetcher.refresh_once()
                await asyncio.sleep(1)

        async def keyboard_loop() -> None:
            while self.running:
                await self.handle_keyboard()
                await asyncio.sleep(0.1)

        with Live(self.layout, refresh_per_second=1, screen=True) as live:
            await asyncio.gather(poll_loop(), keyboard_loop(), self.render_loop(live))

    async def render_loop(self, live: Live) -> None:
        while self.running:
            self.update_layout()
            live.update(self.layout)
            await asyncio.sleep(1)

    def confirm_kill_switch(self, text: str) -> bool:
        if text == "KILL":
            self.kill_switch_confirmed = True
            self.alerts.appendleft("Kill switch confirmation typed, read-only dashboard did not call endpoint")
            return True
        self.kill_switch_confirmed = False
        return False

    async def handle_keyboard(self) -> None:
        if not sys.stdin.isatty():
            return
        ready, _, _ = select.select([sys.stdin], [], [], 0)
        if not ready:
            return
        ch = sys.stdin.read(1)
        if ch in {"q", "Q"}:
            self.running = False
        elif ch in {"a", "A"}:
            self.show_agents = not self.show_agents
        elif ch in {"l", "L"}:
            self.show_latency_detail = not self.show_latency_detail
        elif ch in {"h", "H"}:
            self.show_help = not self.show_help
        elif ch in {"1", "2", "3", "4", "5"}:
            self.view = int(ch)
        elif ch in {"p", "P", "r", "R", "k", "K"}:
            self.alerts.appendleft(f"{ch.upper()} requested; monitor is read-only, no endpoint called")


async def _test(mode: str) -> int:
    os.environ["AGENT_TEST_MODE"] = "true"
    dashboard = LiveDashboard(mode=mode)
    await dashboard.fetcher.refresh_once()
    dashboard.update_layout()
    print(json.dumps({"ok": True, "panels": layout_child_names(dashboard.layout)}, separators=(",", ":")))
    await dashboard.fetcher.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only rich live dashboard for VOID SYSTEMS.")
    parser.add_argument("--mode", default="paper")
    parser.add_argument("--view", default=1, type=int)
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        return asyncio.run(_test(args.mode))
    dashboard = LiveDashboard(mode=args.mode, view=args.view)
    try:
        asyncio.run(dashboard.run())
    except KeyboardInterrupt:
        print("\nDashboard closed. Trading continues.")
    finally:
        try:
            asyncio.run(dashboard.fetcher.close())
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
