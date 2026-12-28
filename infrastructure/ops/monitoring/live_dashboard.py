#!/usr/bin/env python3
"""VOID SYSTEMS terminal operations console. READ-ONLY.

UI-to-engine boundary (see docs/runbook.md for the engine side):

    poller thread, 1 Hz ──GET /internal/*──> engine InternalAPIServer (loopback)
         │  + agent-owned files + /proc          (each GET takes the engine's
         │                                         snapshot mutexes: keep ONE
         ▼                                         poller at 1 Hz, never more)
    DashboardDataFetcher.data   <- replaced wholesale, never mutated in place
         │
    md poller thread, ~4 Hz ──HTTP──> ClickHouse void_md as read-only user `terminal`
         (market_data.py: views 8 CHAIN, 9 LIQUIDITY; never the engine, never a market-data
          WebSocket; its own cadences and quota, so a slow query cannot age the engine snapshot)

    render loop, 4 Hz: formatting only. No network, no disk, no locks.
    key loop: cbreak terminal, restored on exit. Control keys are DISABLED and
    audited; this process never calls a POST route.

Anything the engine does not publish is shown as "N/A" with the reason, never
as zero: a blank that looks healthy is worse than an honest gap.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import select
import signal
import subprocess
import sys
import termios
import time
import tty
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "intelligence"))

from agents.shared.firm_management import log_agent, safe_float, safe_int  # noqa: E402
from ops.monitoring import desk_book, market_data, md_views  # noqa: E402
from rich import box  # noqa: E402
from rich.console import Console, Group  # noqa: E402
from rich.layout import Layout  # noqa: E402
from rich.live import Live  # noqa: E402  (re-exported: session_replay imports it from here)
from rich.panel import Panel  # noqa: E402
from rich.table import Table  # noqa: E402
from rich.text import Text  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
IST = ZoneInfo("Asia/Kolkata")
AGENT = "live_dashboard"
DEFAULT_URL = "http://127.0.0.1:18081"  # MFT-081 canonical internal API port
ENGINE_ENDPOINTS = {
    "health": "/internal/health",
    "positions": "/internal/positions",
    "pnl": "/internal/pnl",
    "risk": "/internal/risk_metrics",
    "orders": "/internal/orders",
}
ENGINE_STALE_S = 3.0
RENDER_HZ = 4
MIN_W, MIN_H = 100, 24
SIDE_BY_SIDE_MIN_W = 170
VIEWS = {1: "MARKET", 2: "EXECUTION", 3: "RISK", 4: "LOGS", 5: "RESEARCH", 6: "BOOK", 7: "DESK",
         8: "CHAIN", 9: "LIQUIDITY"}   # 8-9: option order book from the MFT-223 recorder (MFT-225)
COMPACT_H = 40          # below this height: 4-row header, 4-row status (spec § 2)
# The ':' line is NAVIGATION ONLY. Anything that reads like an action is audited
# and refused, exactly like the disabled keys.
ACTION_WORDS = {"BUY", "SELL", "KILL", "PAUSE", "RESUME", "CANCEL", "FLATTEN", "ORDER", "SEND", "RELOAD"}
COUNTING_MANIFEST = Path("runtime/upstox_paper_validation_sessions.jsonl")   # upstox_paper_validation.sh default
REHEARSAL_MANIFEST = Path("runtime/basket_replay_rehearsal/manifest.jsonl")  # basket_replay_session.sh --rehearsal
ALERT_ACKS = Path("runtime/dashboard_alert_acks.json")  # the console's own file; never read by the engine
SCOPE_FILE = Path("intelligence/agents/signals/paper_strategy_scope_a2mom_12m1_quintile_longonly.json")
SYMBOL_NAMES: dict[str, str] = {}  # instrument key -> trading symbol, filled once from the scope file
ENGINE_BINARIES = {"trading_firm", "trading_engine"}
LIMIT_KEYS = ("max_gross_exposure", "max_order_value", "max_position_qty", "max_single_order_qty",
              "max_open_orders", "max_orders_per_second", "daily_loss_limit",
              "portfolio_max_single_order_qty", "portfolio_max_position_qty")  # MFT-158
LATENCY_STAGES = ("feed_to_signal", "signal", "risk", "gateway", "fill", "end_to_end")
ENGINE_LOGS = ("system", "errors", "risk", "trades")
SECRET_HINTS = ("token", "secret", "password", "auth_code", "api_key")
# Kill switch is on SHIFT-K, not k: k is vim "up", and a destructive action must
# never share a key with navigation. All of these are disabled (read-only).
DISABLED_ACTIONS = {"p": "pause strategy", "s": "resume strategy", "c": "cancel selected order",
                    "x": "cancel all orders", "K": "kill switch"}
PANEL = "on grey3"
NA = "N/A"


# ── small pure helpers ────────────────────────────────────────────────────────

def _json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _tail_jsonl(path: Path, n: int = 8) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 1_000_000))
            lines = fh.read().decode("utf-8", errors="ignore").splitlines()[-n:]
    except Exception:
        return []
    out = []
    for line in lines:
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def has_value(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    try:
        float(value)
        return True
    except Exception:
        return False


def num(value: Any) -> float | None:
    return float(value) if has_value(value) else None


def inr(value: float | None, decimals: int = 0) -> str:
    if value is None:
        return NA
    sign = "-" if value < 0 else ""
    return f"{sign}₹{abs(value):,.{decimals}f}"


def paise(value: Any) -> float | None:
    v = num(value)
    return None if v is None else v / 100.0


def price(value: Any) -> str:
    v = num(value)
    return f"{v:,.2f}" if v is not None and v > 0 else NA


def ns_age_seconds(value: Any) -> float | None:
    try:
        ns = int(value)
    except Exception:
        return None
    return None if ns <= 0 else max(0.0, (time.time_ns() - ns) / 1e9)


def age_label(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    if seconds < 90:
        return f"{seconds:.0f}s"
    if seconds < 7200:
        return f"{seconds / 60:.0f}m"
    return f"{seconds / 3600:.1f}h"


def pct_bar(pct: float, width: int = 14) -> str:
    filled = int(round(width * max(0.0, min(100.0, pct)) / 100))
    return "█" * filled + "░" * (width - filled)


def layout_child_names(layout: Any) -> list[str]:
    children = getattr(layout, "children", [])
    if isinstance(children, dict):
        return list(children)
    return [child.name for child in children if getattr(child, "name", None)]


def short_symbol(key: Any) -> str:
    """Engine books are keyed by instrument key (NSE_EQ|INE002A01018). The trading
    symbol when the a2mom scope names it, else the ISIN after the segment."""
    return SYMBOL_NAMES.get(str(key)) or str(key).split("|")[-1]


def data_table(symbol_header: str, numeric: dict[str, int], text_cols: tuple[str, ...] = ()) -> Table:
    """Numbers get a min width so they are never ellipsised ("1,334…" loses digits);
    the symbol column is the one that gives way."""
    table = Table(box=box.SIMPLE_HEAD, expand=True, header_style="grey62", style=PANEL, padding=(0, 0), pad_edge=False)
    table.add_column(symbol_header, no_wrap=True, overflow="ellipsis", min_width=8)
    for name in text_cols:
        table.add_column(name, no_wrap=True, min_width=len(name))
    for name, width in numeric.items():
        table.add_column(name, justify="right", no_wrap=True, min_width=max(width, len(name)))
    return table


def orders_list(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("orders") if isinstance(payload, dict) else payload
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def positions_map(payload: Any) -> dict[str, dict[str, Any]]:
    rows = as_dict(payload).get("positions")
    if isinstance(rows, dict):
        return {str(k): as_dict(v) for k, v in rows.items()}
    if isinstance(rows, list):  # older/replay shape
        return {str(r.get("symbol") or r.get("instrument") or "?"): r for r in rows if isinstance(r, dict)}
    return {}


def split_keys(data: str) -> tuple[list[str], str]:
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b" and (i + 1 == len(data) or data[i:i + 2] == "\x1b[" and i + 2 == len(data)):
            return keys, data[i:]
        if data.startswith("\x1b[A", i):
            keys.append("up"); i += 3
        elif data.startswith("\x1b[B", i):
            keys.append("down"); i += 3
        elif data.startswith("\x1b[C", i):
            keys.append("right"); i += 3
        elif data.startswith("\x1b[D", i):
            keys.append("left"); i += 3
        elif data[i] == "\x1b":
            keys.append("esc"); i += 1
        elif data[i] in "\r\n":
            keys.append("enter"); i += 1
        elif data[i] in "\x7f\x08":
            keys.append("backspace"); i += 1
        else:
            keys.append(data[i]); i += 1
    return keys, ""


@contextlib.contextmanager
def raw_terminal(fd: int | None) -> Iterator[None]:
    """cbreak: keys arrive unbuffered and unechoed, Ctrl-C still works.
    The saved attributes are restored however the block exits."""
    if fd is None or not os.isatty(fd):
        yield
        return
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


def discover_internal_api_url(default: str = DEFAULT_URL) -> str:
    configured = os.getenv("INTERNAL_API_URL")
    if configured:
        return configured.rstrip("/")
    session = as_dict(_json(ROOT / "intelligence/agents/signals/stat_arb_paper_session.json", {}))
    candidates = []
    if isinstance(session.get("health_url"), str) and "/internal/health" in session["health_url"]:
        candidates.append(session["health_url"].split("/internal/health", 1)[0])
    if session.get("health_port"):
        candidates.append(f"http://127.0.0.1:{safe_int(session['health_port'])}")
    candidates.append(default)
    for candidate in dict.fromkeys(c.rstrip("/") for c in candidates):
        try:
            with urllib.request.urlopen(candidate + "/internal/health", timeout=0.2) as response:
                if response.status == 200:
                    return candidate
        except Exception:
            continue
    return default.rstrip("/")


def cli_value(argv: list[str], flag: str) -> str | None:
    """Same two spellings engine/main.cpp accepts: --flag=value and --flag value."""
    for i, arg in enumerate(argv[1:], 1):
        if arg.startswith(flag + "="):
            return arg[len(flag) + 1:]
        if arg == flag and i + 1 < len(argv):
            return argv[i + 1]
    return None


def find_engine(proc: Path = Path("/proc")) -> dict[str, Any] | None:
    """The running engine's own argv is the only honest source for which config it
    loaded and which port it serves: a paper-smoke session runs from
    runtime/.../config.json on its own port, with limits 50x tighter than config.yaml.
    Newest engine wins; `count` > 1 is shown so the choice is never silent."""
    found = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = [a.decode("utf-8", "ignore") for a in (entry / "cmdline").read_bytes().split(b"\0") if a]
            if not argv or Path(argv[0]).name not in ENGINE_BINARIES:
                continue
            cwd = Path(os.readlink(entry / "cwd"))
        except Exception:
            continue
        positional = argv[1] if len(argv) > 1 and not argv[1].startswith("-") else None
        config = cli_value(argv, "--config") or positional or "config.yaml"
        # ponytail: VOID_SYSTEMS_HEALTH_PORT in the engine's environ is not read (it can hold
        # secrets); an engine started that way is still found by the default-port probe.
        found.append({"pid": int(entry.name), "cwd": str(cwd), "config": str(cwd / config),
                      "cli_port": safe_int(cli_value(argv, "--health-port")) or None})
    if not found:
        return None
    found.sort(key=lambda e: e["pid"])
    return {**found[-1], "count": len(found)}


def engine_config(engine: dict[str, Any]) -> dict[str, Any]:
    cfg = as_dict(_json(Path(engine["config"]), None))
    cwd = Path(engine["cwd"])
    files = {k: str(cwd / str(cfg[k])) for k in ("basket_replay_path", "order_fill_journal_path") if cfg.get(k)}
    return {"path": engine["config"], "readable": bool(cfg),
            "limits": {k: cfg[k] for k in LIMIT_KEYS if k in cfg},
            "session": {**files, "active_strategy": cfg.get("active_strategy"),  # MFT-163
                        "portfolio_capital_inr": cfg.get("portfolio_capital_inr"),
                        "brokerage_per_executed_order": cfg.get("brokerage_per_executed_order")},
            "log_dir": str(Path(engine["cwd"]) / str(cfg.get("log_dir") or "logs")),
            "health_port": safe_int(cfg.get("health_port")) or None}


def carry_engine_config(engine: dict[str, Any] | None, config: dict[str, Any] | None,
                        previous: dict[str, Any] | None) -> dict[str, Any] | None:
    """After the engine exits, keep the LAST engine's config (marked exited) so its
    session logs, orders and limits stay in view instead of falling back to logs/."""
    if engine is not None or not previous:
        return config
    return {**previous, "exited": True}


def parse_metrics(text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for line in text.splitlines():
        if line.startswith("void_systems_"):
            name, _, value = line.rpartition(" ")
            with contextlib.suppress(ValueError):
                out[name] = float(value)
    return out


def read_engine_logs(log_dir: Path, n: int = 60) -> list[dict[str, Any]]:
    """Newest n lines and n WARN+ lines per file, merged from a bounded tail."""
    rows = []
    for name in ENGINE_LOGS:
        # MFT-175: TRACE (a websocket ping every 5 s) filled the whole tail, 165/165 rows on
        # 2026-09-28, hiding every event. Drop it before taking the newest n; the header
        # already shows feed liveness.
        tail = [r for r in _tail_jsonl(log_dir / f"{name}.log", 5000)
                if str(r.get("level") or "").upper() != "TRACE"]
        # INFO in the same file must not evict a pause/error from STATUS or WARN+.
        warning_indexes = [i for i, r in enumerate(tail)
                           if str(r.get("level") or "").upper() in LOG_FILTERS[1][1]][-n:]
        for i in sorted(set(range(max(0, len(tail) - n), len(tail))) | set(warning_indexes)):
            row = tail[i]
            row["_log"] = name
            rows.append(row)
    rows.sort(key=lambda r: safe_int(r.get("ts_wall_ns")), reverse=True)
    return rows


LOG_FILTERS = (("ALL", set()), ("WARN+", {"WARN", "WARNING", "ERROR", "CRITICAL"}), ("ERROR", {"ERROR", "CRITICAL"}))


def filter_logs(rows: list[dict[str, Any]], mode: int) -> list[dict[str, Any]]:
    levels = LOG_FILTERS[mode % len(LOG_FILTERS)][1]
    return [r for r in rows if not levels or str(r.get("level") or "INFO").upper() in levels]


def trade_events(path: Path, n: int = 40) -> list[dict[str, Any]]:
    """Newest first. Fills carry no side in trades.log; it is joined from order_accepted."""
    rows = _tail_jsonl(path, 2000)
    side = {safe_int(r.get("cl_ord_id")): str(r.get("side") or "") for r in rows if r.get("event") == "order_accepted"}
    out = [{**r, "side": r.get("side") or side.get(safe_int(r.get("cl_ord_id")), "")}
           for r in rows if str(r.get("event", "")).startswith(("order", "fill"))]
    return out[::-1][:n]


def order_history(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per client order id from trades.log events, newest first. The engine's
    /internal/orders lists OPEN orders only, so a fill makes an order vanish from it;
    this is the record of what was placed and how it ended."""
    orders: dict[int, dict[str, Any]] = {}
    for e in sorted(events, key=lambda r: safe_int(r.get("ts_wall_ns"))):
        cid = safe_int(e.get("cl_ord_id"))
        if not cid:
            continue
        o = orders.setdefault(cid, {"cl_ord_id": cid, "side": "", "qty": 0, "filled": 0, "status": "ACCEPTED",
                                    "symbol": e.get("symbol"), "price_paise": None, "ts_wall_ns": e.get("ts_wall_ns")})
        event = str(e.get("event", ""))
        if event == "order_accepted":
            o.update(side=str(e.get("side") or ""), qty=safe_int(e.get("qty")), price_paise=e.get("price_paise"),
                     ts_wall_ns=e.get("ts_wall_ns"))
        elif event == "fill":
            o["filled"] += safe_int(e.get("qty"))
            o["fill_price_paise"] = e.get("price_paise")
            o["status"] = "FILLED" if o["qty"] and o["filled"] >= o["qty"] else "PARTIAL"
        elif event == "order_requote_amended" and has_value(e.get("price_paise")):
            o["price_paise"] = e.get("price_paise")
        elif "cancel" in event:
            o["status"] = "CANCELLED"
        elif "reject" in event or "failed" in event:
            o["status"] = "REJECTED"
        o["side"] = o["side"] or str(e.get("side") or "")
    return sorted(orders.values(), key=lambda o: safe_int(o.get("ts_wall_ns")), reverse=True)


def sandbox_shadow_rows(health: dict[str, Any]) -> list[tuple[str, str, str | None]]:
    """MFT-129: what the Upstox sandbox did with the shadowed paper orders (label, value, style)."""
    s = health.get("sandbox_shadow")
    if not isinstance(s, dict):
        return [("Sandbox shadow", NA, "grey50")]  # engine predates MFT-129
    if s.get("enabled") is not True:
        return [("Sandbox shadow", f"off ({s.get('reason', NA)})", "grey50")]
    sampled = safe_int(s.get("ack_samples")) > 0
    ms = lambda key: f"{safe_int(s.get(key)) / 1000:,.1f}" if sampled else NA  # noqa: E731

    def count(key: str, bad: str | None = None) -> tuple[str, str | None]:
        n = safe_int(s.get(key))
        return f"{n:,}", (bad if n > 0 else None)

    rows = [
        ("Ack ms p50 / p95", f"{ms('ack_p50_us')} / {ms('ack_p95_us')}", None),
        ("Ack ms p99 / max", f"{ms('ack_p99_us')} / {ms('ack_max_us')}", None),
        ("Shadowed", *count("queued")),
        ("Accepted", *count("accepted")),
        ("Rejected", *count("rejected", "yellow")),
        ("Rate-limited 429", *count("rate_limited", "yellow")),
        ("Dropped (queue full)", *count("dropped", "yellow")),
        ("Cancelled", *count("cancelled")),
        ("Cancel failed", *count("cancel_failed", "red")),  # left open on the sandbox
    ]
    if s.get("last_error"):
        rows.append(("Last error", str(s["last_error"])[:60], "yellow"))
    return rows


def wall_time(row: dict[str, Any]) -> str:
    ns = safe_int(row.get("ts_wall_ns"))
    return datetime.fromtimestamp(ns / 1e9, IST).strftime("%H:%M:%S") if ns > 0 else NA


def log_detail(row: dict[str, Any]) -> str:
    skip = {"ts_ns", "ts_wall_ns", "level", "event", "_log"}
    return " ".join(f"{k}={'<redacted>' if any(h in k.lower() for h in SECRET_HINTS) else v}"
                    for k, v in row.items() if k not in skip)


# ── file / system sources (run on the poller thread only) ─────────────────────

def read_alerts(n: int = 8) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in (ROOT / "intelligence/agents/logs/alerts.jsonl", ROOT / "logs/alerts.log"):
        mtime = path.stat().st_mtime if path.exists() else 0
        for row in _tail_jsonl(path, n):
            row.setdefault("_source_mtime_s", mtime)
            rows.append(row)
    rows.sort(key=lambda r: safe_float(r.get("ts_ns")) or safe_float(r.get("_source_mtime_s")) * 1e9, reverse=True)
    return rows[:n]


def position_costs_from_trades(path: Path, max_lines: int = 5000) -> dict[str, dict[str, float]]:
    """Average entry per symbol rebuilt from trades.log fills. The engine publishes
    quantity and mark per symbol, but no average price or per-symbol P&L."""
    order_side: dict[int, str] = {}
    state: dict[str, dict[str, float]] = {}
    for row in _tail_jsonl(path, max_lines):
        cl_ord_id = safe_int(row.get("cl_ord_id"))
        if row.get("event") == "order_accepted" and cl_ord_id:
            order_side[cl_ord_id] = str(row.get("side") or "").upper()
            continue
        if row.get("event") != "fill":
            continue
        symbol = str(row.get("symbol") or "")
        side = order_side.get(cl_ord_id, "")
        qty_abs = abs(safe_float(row.get("qty")))
        px = safe_float(row.get("price") or safe_float(row.get("price_paise")) / 100.0)
        if not symbol or side not in {"BUY", "SELL"} or qty_abs <= 0 or px <= 0:
            continue
        signed = qty_abs if side == "BUY" else -qty_abs
        cur = state.setdefault(symbol, {"qty": 0.0, "avg_price": 0.0, "realized_pnl": 0.0})
        old_qty, old_avg = cur["qty"], cur["avg_price"]
        if old_qty == 0 or (old_qty > 0) == (signed > 0):
            new_qty = old_qty + signed
            cur["avg_price"] = (abs(old_qty) * old_avg + qty_abs * px) / max(1e-9, abs(new_qty))
            cur["qty"] = new_qty
            continue
        closing = min(abs(old_qty), qty_abs)
        cur["realized_pnl"] += (px - old_avg) * closing if old_qty > 0 else (old_avg - px) * closing
        new_qty = old_qty + signed
        cur["qty"] = new_qty
        if new_qty == 0:
            cur["avg_price"] = 0.0
        elif (old_qty > 0) != (new_qty > 0):
            cur["avg_price"] = px
    return {s: r for s, r in state.items() if abs(r["qty"]) > 0}


def relative_stops(ranked: Any) -> dict[str, dict[str, Any]]:
    """MFT-157's shadow relative stop for each pilot candidate, read from the
    forward holdout the ranker named in the row's `pilot` block."""
    out: dict[str, dict[str, Any]] = {}
    for row in ranked if isinstance(ranked, list) else []:
        where = as_dict(as_dict(row).get("pilot")).get("forward_holdout")
        if isinstance(where, str) and where:
            stop = _json(ROOT / where / "relative_stop.json", None)
            if isinstance(stop, dict):
                out[str(row.get("alpha_name"))] = stop
    return out


def agent_health() -> dict[str, int]:
    counts = {"healthy": 0, "idle": 0, "degraded": 0, "failed": 0}
    now = time.time()
    for path in (ROOT / "intelligence/agents/logs").glob("*.jsonl"):
        if path.name in {"agents.jsonl", "alerts.jsonl"}:
            continue
        age = now - path.stat().st_mtime
        last = _tail_jsonl(path, 1)
        level = str(last[-1].get("level", "")).upper() if last else ""
        if level in {"ERROR", "CRITICAL"} and age <= 21_600:
            counts["failed"] += 1
        elif level in {"WARN", "WARNING"} and age <= 21_600:
            counts["degraded"] += 1
        elif age <= 3600:
            counts["healthy"] += 1
        else:
            counts["idle"] += 1
    return counts


def system_stats() -> dict[str, Any]:
    out: dict[str, Any] = {"load1": os.getloadavg()[0], "cpus": os.cpu_count() or 1, "mem_pct": None, "ntp_synced": None}
    try:
        mem = {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())}
        out["mem_pct"] = 100.0 * (1 - mem["MemAvailable"] / mem["MemTotal"])
    except Exception:
        pass
    try:
        res = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=1)
        out["ntp_synced"] = {"yes": True, "no": False}.get(res.stdout.strip())
    except Exception:
        pass
    return out


def desk_snapshot(data: dict[str, Any], log_dir: Path) -> dict[str, Any]:
    """MFT-163: desk-level readings from files only (desk_book). Each part fails alone."""
    if not SYMBOL_NAMES:
        scope = as_dict(_json(ROOT / SCOPE_FILE, {}))
        SYMBOL_NAMES.update({m["instrument_key"]: m["symbol"] for m in scope.get("members") or []
                             if isinstance(m, dict) and m.get("instrument_key") and m.get("symbol")})
    session = as_dict(as_dict(data.get("engine_config")).get("session"))
    base = as_dict(_json(ROOT / "config.yaml", {}))
    ack_limit = safe_int(base.get("paper_validation_broker_ack_us"))
    out: dict[str, Any] = {"session": session}
    parts = {
        "token_exp": lambda: desk_book.token_expiry(ROOT / ".env"),
        "campaign": lambda: desk_book.campaign_scoreboard(ROOT / COUNTING_MANIFEST, ack_limit),
        "rehearsal": lambda: (desk_book.campaign_scoreboard(ROOT / REHEARSAL_MANIFEST, ack_limit)
                              if (ROOT / REHEARSAL_MANIFEST).exists() else None),
        "benchmark": lambda: desk_book.forward_benchmark(ROOT / str(as_dict(next(
            (as_dict(r).get("pilot") for r in data.get("ranked") or [] if as_dict(as_dict(r).get("pilot")).get("forward_holdout")),
            {})).get("forward_holdout") or "-")),
        "controls": lambda: desk_book.control_actions(
            desk_book.read_jsonl(log_dir / "risk.log") + desk_book.read_jsonl(log_dir / "system.log")),
        "acks": lambda: desk_book.load_acks(ROOT / ALERT_ACKS),
    }
    positions = positions_map(data.get("positions"))
    capital = num(session.get("portfolio_capital_inr"))
    if session.get("basket_replay_path"):
        rejected = {str(r.get("symbol")): str(r.get("reason")) for r in desk_book.read_jsonl(log_dir / "risk.log")
                    if r.get("event") == "order_rejected"}
        parts["rebalance"] = lambda: desk_book.rebalance_progress(
            as_dict(_json(Path(session["basket_replay_path"]), {})), positions, orders_list(data.get("orders")), rejected)
    parts["concentration"] = lambda: desk_book.concentration(positions, capital)
    if session.get("order_fill_journal_path"):
        journal = Path(session["order_fill_journal_path"])
        midnight = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
        brokerage = num(session.get("brokerage_per_executed_order")) or 20.0
        parts["execution_today"] = lambda: desk_book.execution_quality(
            desk_book.read_jsonl(journal, int(midnight.timestamp() * 1e9)), brokerage)
        parts["execution_campaign"] = lambda: desk_book.execution_quality(desk_book.read_jsonl(journal), brokerage)
        parts["corporate_actions"] = lambda: desk_book.corporate_actions(
            journal.parent / "corporate_actions.json", datetime.now(IST).strftime("%Y-%m-%d"))
    for key, read in parts.items():
        try:
            out[key] = read()
        except Exception as exc:  # one unreadable file must not blank the others
            out[key] = None
            out.setdefault("errors", {})[key] = f"{type(exc).__name__}: {exc}"[:120]
    return out


# ── snapshot builder ──────────────────────────────────────────────────────────

class DashboardDataFetcher:
    """Builds snapshots off the render path. `data` is replaced wholesale by
    refresh_sync(), so a reader holding a reference sees one consistent snapshot."""

    def __init__(self, base_url: str = DEFAULT_URL) -> None:
        self.base_url = discover_internal_api_url(base_url)
        self.data: dict[str, Any] = {}
        self.last_update: dict[str, float] = {}
        self.errors: dict[str, str | None] = {}
        self._due: dict[str, float] = {}
        self._prev_counts: tuple[float, float, float] | None = None

    def _every(self, key: str, seconds: float) -> bool:
        now = time.monotonic()
        if now >= self._due.get(key, 0.0):
            self._due[key] = now + seconds
            return True
        return False

    def _get_text(self, endpoint: str) -> str:
        with urllib.request.urlopen(self.base_url + endpoint, timeout=0.5) as response:
            return response.read().decode("utf-8")

    def _get(self, endpoint: str) -> Any:
        return json.loads(self._get_text(endpoint))

    def adopt_engine(self, engine: dict[str, Any] | None, config: dict[str, Any] | None) -> None:
        """Point the poller at the port the running engine actually serves.
        An explicit INTERNAL_API_URL always wins."""
        if engine is None or os.getenv("INTERNAL_API_URL"):
            return
        port = engine.get("cli_port") or (config or {}).get("health_port")
        if port:
            self.base_url = f"http://127.0.0.1:{port}"

    def refresh_sync(self) -> None:
        data, last, errors = dict(self.data), dict(self.last_update), dict(self.errors)
        now = time.time()
        test_mode = os.getenv("AGENT_TEST_MODE") == "true"
        if not test_mode and self._every("engine", 5):  # tests must never see a real engine
            engine = find_engine()
            config = carry_engine_config(engine, engine_config(engine) if engine else None,
                                         as_dict(data.get("engine_config")))
            data["engine_proc"], data["engine_config"] = engine, config
            self.adopt_engine(engine, config)
        log_dir = Path(as_dict(data.get("engine_config")).get("log_dir") or ROOT / "logs")
        for key, endpoint in ENGINE_ENDPOINTS.items():
            if test_mode:  # no network in tests; nothing is fabricated either
                errors[key] = None
                continue
            try:
                data[key] = self._get(endpoint)  # last good value survives a failure
                last[key] = now
                errors[key] = None
            except Exception as exc:
                errors[key] = f"{type(exc).__name__}: {exc}"[:120]

        # Rates from monotonic engine counters; only when both reads are fresh.
        health, risk = as_dict(data.get("health")), as_dict(data.get("risk"))
        rates: dict[str, float | None] = {"msg_per_s": None, "ord_per_s": None}
        if last.get("health") == now and last.get("risk") == now and has_value(health.get("messages")):
            counts = (now, safe_float(health.get("messages")), safe_float(risk.get("orders")))
            if self._prev_counts and counts[0] > self._prev_counts[0]:
                dt = counts[0] - self._prev_counts[0]
                rates = {"msg_per_s": max(0.0, (counts[1] - self._prev_counts[1]) / dt),
                         "ord_per_s": max(0.0, (counts[2] - self._prev_counts[2]) / dt)}
            self._prev_counts = counts
        data["rates"] = rates

        if not test_mode and self._every("metrics", 2):
            try:
                data["metrics"] = parse_metrics(self._get_text("/metrics"))
                last["metrics"] = now
                errors["metrics"] = None
            except Exception as exc:
                errors["metrics"] = f"{type(exc).__name__}: {exc}"[:120]
        if self._every("logs", 2):
            data["engine_logs"] = read_engine_logs(log_dir)
            events = trade_events(log_dir / "trades.log", n=2000)
            data["trade_events"] = events[:40]
            # from every event, not the newest 40: an order whose fills outnumber that window lost its
            # order_accepted row and showed as PARTIAL, qty 0, price N/A, and older orders vanished
            data["order_history"] = order_history(events)
            data["log_dir"] = str(log_dir.relative_to(ROOT) if log_dir.is_relative_to(ROOT) else log_dir)

        if self._every("files", 5):
            data["alerts"] = read_alerts()
            trades = log_dir / "trades.log"
            data["position_costs"] = position_costs_from_trades(trades) if trades.exists() else {}
            ranked_path = ROOT / "intelligence/agents/proposals/ranked_candidates.json"
            data["ranked"] = _json(ranked_path, None)
            data["ranked_mtime"] = ranked_path.stat().st_mtime if ranked_path.exists() else None
            data["relative_stops"] = relative_stops(data["ranked"])
            data["data_quality"] = _json(ROOT / "intelligence/agents/signals/research_historical_data_quality.json", None)
            data["pit_quality"] = _json(ROOT / "intelligence/agents/signals/research_candidate_pit_quality.json", None)
            last["files"] = now
        if self._every("desk", 5):
            data["desk"] = desk_snapshot(data, log_dir)
        if self._every("agents", 15):
            data["agent_health"] = agent_health()
        if self._every("system", 5):
            data["system"] = system_stats()
        self.last_update, self.errors = last, errors
        self.data = data  # the single swap readers observe

    async def refresh_once(self) -> None:
        await asyncio.to_thread(self.refresh_sync)

    async def close(self) -> None:  # kept for callers; urllib holds no pool
        return None


# ── the console ───────────────────────────────────────────────────────────────

class LiveDashboard:
    def __init__(self, mode: str = "paper", view: int = 1) -> None:
        self.mode = mode.upper()  # what the operator LAUNCHED; the engine's mode wins
        self.fetcher = DashboardDataFetcher()
        self.console = Console()
        self.layout = self.build_layout()
        self.running = True
        self.view = view if view in VIEWS else 1
        self.selected = 0
        self.symbol_index = 0
        self.log_filter = 0
        self.show_help = False
        self.events: deque[str] = deque(maxlen=50)
        self._quit_armed_at = 0.0
        self._refresh_now: asyncio.Event | None = None
        self.holidays, self.holidays_end = desk_book.load_holidays(ROOT / "research/data/universe/nse_holidays.json")
        # Views 8-9 (MFT-225): a second poller that only reads ClickHouse, never the engine.
        self.md = market_data.MarketDataFetcher()
        self.chain_index = 0
        self.chain_sel: int | None = None    # None = follow the live ATM
        self.side = "CE"
        self.full_panel = False              # Enter: ladder / distribution full-body on small terminals
        self.command: str | None = None      # ':' line buffer while typing

    def build_layout(self) -> Layout:
        layout = Layout()
        layout.split_column(Layout(name="header", size=5), Layout(name="body"),
                            Layout(name="status", size=7), Layout(name="footer", size=1))
        return layout

    # ── state helpers ──
    def source_state(self, key: str) -> tuple[str, str]:
        last, err = self.fetcher.last_update.get(key), self.fetcher.errors.get(key)
        if last is None:
            return ("OFFLINE", "bold red") if err else ("WAITING", "yellow")
        age = time.time() - last
        if age > ENGINE_STALE_S:
            return f"STALE {age_label(age)}", "bold yellow"
        return "OK", "green"

    def engine_mode(self) -> tuple[str, str]:
        if self.mode == "REPLAY":
            return "REPLAY", "bold black on cyan"
        health = as_dict(self.fetcher.data.get("health"))
        mode = health.get("mode")
        if not isinstance(mode, str) or not mode:
            return "MODE UNKNOWN", "bold white on red3"
        label = mode.upper()
        if label == "LIVE" and health.get("paper_trade") is not True:
            return "LIVE", "bold white on red3"
        return label, "bold black on yellow"

    @staticmethod
    def pnl_color(value: Any) -> str:
        v = safe_float(value)
        return "bright_green" if v > 0 else ("bright_red" if v < 0 else "white")

    @staticmethod
    def risk_color(pct: Any) -> str:
        v = safe_float(pct)
        if v >= 95:
            return "bold bright_red"
        if v >= 80:
            return "bright_red"
        if v >= 60:
            return "bright_yellow"
        return "bright_green"

    def panel(self, body: Any, title: str, source: str | None = None, border: str = "grey35") -> Panel:
        if source:
            label, style = self.source_state(source)
            if label != "OK":
                title = f"{title} [{label}]"
                border = style.split()[-1]
        return Panel(body, title=title, title_align="left", border_style=border, style=PANEL, box=box.SQUARE)

    @staticmethod
    def strategy_status(health: dict[str, Any]) -> tuple[str, str]:
        strategy = as_dict(health.get("strategy"))
        if not strategy:
            return NA, "grey50"
        label = str(strategy.get("active") or NA)
        if strategy.get("constructible") is False:
            return f"{label} (NOT CONSTRUCTIBLE: runs observe-only)", "bold yellow"
        if strategy.get("observe_only") is True:
            return f"{label} (observe-only)", "yellow"
        return label, "green"

    @staticmethod
    def gateway_status(health: dict[str, Any]) -> tuple[str, str]:
        gateway = as_dict(health.get("gateway"))
        if not gateway:
            return NA, "grey50"
        kind = str(gateway.get("kind") or NA)
        last = str(gateway.get("last_reject") or "")
        if last and last not in {"None", "NONE"}:
            return f"{kind} (last reject {last})", "yellow"
        return kind, "cyan" if kind != "paper" else "green"

    # ── header ──
    def view_tabs(self, width: int) -> Text:
        tabs = Text(no_wrap=True, overflow="ellipsis")
        if width < 170:
            tabs.append(f"[{self.view}]{VIEWS[self.view]}", style="bold black on cyan")
            tabs.append(" (1-9)", style="grey62")
            return tabs
        for key, name in VIEWS.items():
            tabs.append(f"[{key}]{name}", style="bold black on cyan" if key == self.view else "grey62")
            tabs.append(" ")
        return tabs

    def render_header(self, compact: bool = False) -> Panel:
        d = self.fetcher.data
        health, risk, system = as_dict(d.get("health")), as_dict(d.get("risk")), as_dict(d.get("system"))
        mode_label, mode_style = self.engine_mode()
        engine_label, engine_style = self.source_state("health")
        line1 = Text(" VOID SYSTEMS ", style="bold white")
        line1.append(f" {mode_label} ", style=mode_style)
        if self.mode not in {"REPLAY", mode_label} and mode_label != "MODE UNKNOWN":
            line1.append(f" LAUNCHED AS {self.mode} ", style="bold white on red3")
        line1.append(f"  {datetime.now(IST):%Y-%m-%d %H:%M:%S} IST  ", style="white")
        line1.append("ENGINE ", style="grey62")
        line1.append(engine_label, style=engine_style)
        line1.append("  FEED ", style="grey62")
        line1.append(*self.feed_status(health, engine_label))
        line1.append("  RISK ", style="grey62")
        line1.append(*self.risk_status(health, risk))
        if health:
            paused = health.get("paused") is True
            line1.append("  PAUSED ", style="grey62")
            line1.append("YES" if paused else "no", style="bold yellow" if paused else "green")
            line1.append(f"  PROMO {health.get('promotion_state', NA)}", style="grey62")

        line2 = Text(" GATEWAY ", style="grey62")
        line2.append(*self.gateway_status(health))
        line2.append("  STRATEGY ", style="grey62")
        line2.append(*self.strategy_status(health))
        line2.append("  NTP ", style="grey62")
        ntp = system.get("ntp_synced")
        line2.append({True: "synced", False: "NOT SYNCED"}.get(ntp, NA), style={True: "green", False: "bold red"}.get(ntp, "grey50"))
        load, mem = num(system.get("load1")), num(system.get("mem_pct"))
        line2.append(f"  LOAD {load:.2f}/{system.get('cpus')}" if load is not None else f"  LOAD {NA}", style="grey62")
        line2.append(f"  MEM {mem:.0f}%" if mem is not None else f"  MEM {NA}", style="grey62")
        line2.append("  KILL/RISK-LOCK ", style="grey62")
        if "risk_locked" in health or "risk_locked" in risk:
            locked = health.get("risk_locked") is True or risk.get("risk_locked") is True
            line2.append("TRIGGERED" if locked else "not triggered", style="bold white on red3" if locked else "green")
        else:
            line2.append(NA, style="grey50")
        width = self.console.size[0]
        for line in (line1, line2):
            line.no_wrap, line.overflow = True, "ellipsis"
        if compact:   # 4 rows: the view tab LEADS line 1 (its end is what a narrow terminal cuts)
            first = self.view_tabs(width)
            first.append(" ")
            first.append_text(line1)
            first.no_wrap, first.overflow = True, "ellipsis"
            return Panel(Group(first, self.render_desk_line()), style=PANEL, border_style="grey35", box=box.SQUARE)
        line2.append("   ")
        line2.append_text(self.view_tabs(width))
        return Panel(Group(line1, line2, self.render_desk_line()), style=PANEL, border_style="grey35", box=box.SQUARE)

    def render_desk_line(self, now: datetime | None = None) -> Text:
        """MFT-163: market clock, token life, campaign score and unacknowledged alerts."""
        now = now or datetime.now(IST)
        desk = as_dict(self.fetcher.data.get("desk"))
        clock = desk_book.market_clock(now, self.holidays)
        line = Text(" MARKET ", style="grey62")
        phase = clock["phase"]
        line.append(phase, style={"OPEN": "bold green", "PRE-OPEN": "yellow", "PRE-OPEN MATCH": "yellow",
                                  "CLOSING": "yellow"}.get(phase, "grey62"))
        # The recorder chip right after the phase: on a 100-column terminal the end of this line is cut.
        line.append("  ")
        label, style = market_data.heartbeat_state(self.md.data.get("heartbeat"), phase in {"OPEN", "CLOSING"})
        line.append(label, style=style)
        line.append(f"  next {clock['next_event']} {clock['next_at']:%a %H:%M} in "
                    f"{desk_book.fmt_duration(clock['seconds_to_next'])}", style="white")
        if self.holidays_end and now.strftime("%Y-%m-%d") > self.holidays_end:
            line.append(f" (holiday list ends {self.holidays_end})", style="grey50")
        line.append("  TOKEN ", style="grey62")
        line.append(*self.token_status(desk.get("token_exp"), now))
        campaign = as_dict(desk.get("campaign"))
        line.append("  CAMPAIGN ", style="grey62")
        if campaign:
            done = safe_int(campaign.get("clean"))
            line.append(f"{done}/{safe_int(campaign.get('required'))} clean ({safe_int(campaign.get('recorded'))} recorded)",
                        style="green" if done >= safe_int(campaign.get("required")) else "white")
            if not campaign.get("broker_ack_limit_set"):
                line.append(" · ack limit unset", style="yellow")
        else:
            line.append(NA, style="grey50")
        unacked = self.unacked_alerts()
        line.append("  ALERTS ", style="grey62")
        line.append(f"{len(unacked)} unacked (7, a)" if unacked else "none new",
                    style="bold yellow" if unacked else "green")
        line.no_wrap, line.overflow = True, "ellipsis"
        return line

    @staticmethod
    def token_status(exp: Any, now: datetime) -> tuple[str, str]:
        if not exp:
            return f"{NA} (none in .env)", "yellow"
        left = safe_float(exp) - now.timestamp()
        expires = datetime.fromtimestamp(safe_float(exp), IST)
        if left <= 0:
            return "EXPIRED", "bold white on red3"
        close = now.replace(hour=15, minute=30, second=0, microsecond=0)
        if now < close and expires < close:
            return f"DIES {expires:%H:%M}, before the close", "bold red"
        return f"valid {desk_book.fmt_duration(left)} (to {expires:%a %H:%M})", "green"

    def unacked_alerts(self) -> list[dict[str, Any]]:
        d = self.fetcher.data
        acks = as_dict(d.get("desk")).get("acks") or set()
        alerts = d.get("alerts") if isinstance(d.get("alerts"), list) else []
        return [a for a in alerts if isinstance(a, dict) and desk_book.alert_id(a) not in acks]

    def feed_status(self, health: dict[str, Any], engine_label: str) -> tuple[str, str]:
        if not health:
            return NA, "grey50"
        # A feed can only be OK while the engine reporting it is: from a stale or
        # offline engine the last snapshot says nothing about the feed now.
        if engine_label != "OK":
            return f"UNKNOWN (engine {engine_label.lower()})", "bold yellow"
        ticks = safe_int(health.get("tick_count_per_minute"))
        # The engine reports last_tick = now when no tick has arrived yet, so the
        # age alone would read "0s" on a dead feed; the tick count is the tell.
        if ticks == 0:
            return "NO TICKS (1m)", "bold yellow"
        age = ns_age_seconds(health.get("last_tick_timestamp"))
        if health.get("feed_stale") is True:
            return f"STALE {age_label(age)}", "bold red"
        return f"OK {age_label(age)} {ticks}/min", "green"

    @staticmethod
    def risk_status(health: dict[str, Any], risk: dict[str, Any]) -> tuple[str, str]:
        if not health and not risk:
            return NA, "grey50"
        # MFT-156: a kill or liquidation is complete only when nothing is pending.
        pending = safe_int(risk.get("flatten_pending"))
        tail = f" · FLATTEN PENDING {pending}" if pending else ""
        book = as_dict(risk.get("portfolio"))
        if health.get("risk_locked") is True or risk.get("risk_locked") is True:
            return f"LOCKED {risk.get('kill_reason') or ''}".strip() + tail, "bold white on red3"
        if book.get("locked") is True:  # MFT-152: the delivery book is frozen, never auto-sold
            return f"BOOK LOCKED {book.get('reason') or ''}".strip() + tail, "bold white on red3"
        if health.get("overnight_position_guard") is True or risk.get("overnight_position_guard") is True:
            return f"OVERNIGHT GUARD {risk.get('overnight_position_guard_reason') or ''}".strip() + tail, "bold red"
        if pending:
            return tail.lstrip(" ·"), "bold red"
        return "OK", "green"

    # ── view 1: market ──
    def render_market(self) -> Any:
        d = self.fetcher.data
        instruments = as_dict(as_dict(d.get("health")).get("instruments"))
        ours: dict[str, list[dict[str, Any]]] = {}
        for order in orders_list(d.get("orders")):
            ours.setdefault(str(order.get("symbol")), []).append(order)
        table = data_table("SYMBOL", {"BID QTY": 7, "BID": 9, "ASK": 9, "ASK QTY": 7, "SPR bps": 7,
                                      "MID": 9, "LTP": 9, "IMB": 5, "SEQ": 6})
        for symbol, raw in sorted(instruments.items()):
            b = as_dict(raw)
            bid, ask = num(b.get("bid")), num(b.get("ask"))
            bq, aq = num(b.get("bid_qty")), num(b.get("ask_qty"))
            two_sided = bid is not None and ask is not None and bid > 0 and ask > bid
            spread = f"{(ask - bid) / ((ask + bid) / 2) * 1e4:.1f}" if two_sided else NA
            imb = f"{(bq - aq) / (bq + aq):+.2f}" if bq is not None and aq is not None and bq + aq > 0 else NA
            table.add_row(short_symbol(symbol), f"{bq:,.0f}" if bq is not None else NA, Text(price(bid), style="green"),
                          Text(price(ask), style="red"), f"{aq:,.0f}" if aq is not None else NA, spread,
                          price(b.get("mid")), price(b.get("ltp")), imb, str(b.get("seq", NA)))
            for order in ours.get(symbol, []):
                side = str(order.get("side", "?"))
                table.add_row(Text(f"  ↳ our {side} {order.get('type', '')}", style="cyan"),
                              "", "", "", f"{safe_int(order.get('leaves_qty'))}", "", "",
                              Text(price(order.get("price")), style="cyan"), "", Text(str(order.get("status", "")), style="cyan"))
        if not instruments:
            body: Any = Text("No instruments in the engine snapshot.", style="grey50")
        else:
            symbols = sorted(instruments)
            symbol = symbols[self.symbol_index % len(symbols)]
            body = Group(table, Text(""), self.render_ladder(symbol, as_dict(instruments[symbol]), ours.get(symbol, [])))
        note = Text("Trade tape and aggressor side: N/A — Upstox publishes neither per trade.", style="grey50")
        return self.split(self.panel(Group(body, note), "MARKET", "health"),
                          self.panel(self.render_orders(), "ORDERS", "orders"))

    def render_ladder(self, symbol: str, book: dict[str, Any], ours: list[dict[str, Any]]) -> Any:
        """Five levels per side from the engine's own book. A level where one of
        our orders rests is marked, which is the only queue information we have."""
        def levels(key: str) -> list[tuple[float, float]]:
            rows = book.get(key)
            if not isinstance(rows, list):
                return []
            return [(float(r[0]), float(r[1])) for r in rows
                    if isinstance(r, list) and len(r) == 2 and has_value(r[0]) and has_value(r[1])]

        bids, asks = levels("bids"), levels("asks")
        title = Text(f"DEPTH · {short_symbol(symbol)}", style="bold grey70")
        title.append("   [ ] switch symbol", style="grey50")
        if not bids and not asks:
            return Group(title, Text("N/A — this engine does not publish depth (needs the MFT-126 build).", style="grey50"))
        resting = {(str(o.get("side")), round(safe_float(o.get("price")), 2)) for o in ours}
        table = data_table("OURS", {"BID QTY": 7, "BID": 9, "ASK": 9, "ASK QTY": 7})
        for i in range(max(len(bids), len(asks))):
            bid = bids[i] if i < len(bids) else None
            ask = asks[i] if i < len(asks) else None
            our_bid = bid is not None and ("BUY", round(bid[0], 2)) in resting
            our_ask = ask is not None and ("SELL", round(ask[0], 2)) in resting
            marker = " ".join(m for m, on in (("◀ our BUY", our_bid), ("our SELL ▶", our_ask)) if on)
            table.add_row(Text(marker, style="bold cyan"),
                          f"{bid[1]:,.0f}" if bid else "",
                          Text(price(bid[0]) if bid else "", style="bold cyan" if our_bid else "green"),
                          Text(price(ask[0]) if ask else "", style="bold cyan" if our_ask else "red"),
                          f"{ask[1]:,.0f}" if ask else "")
        return Group(title, table)

    def split(self, left: Any, right: Any) -> Layout:
        """Side by side when wide; stacked below SIDE_BY_SIDE_MIN_W, so tables keep
        their full width instead of being squeezed until numbers truncate."""
        split = Layout()
        if self.console.size.width >= SIDE_BY_SIDE_MIN_W:
            split.split_row(Layout(left, ratio=3), Layout(right, ratio=2))
        else:
            split.split_column(Layout(left), Layout(right))
        return split

    def render_orders(self) -> Any:
        d = self.fetcher.data
        rows = orders_list(d.get("orders"))
        parts: list[Any] = [Text(f"OPEN ({len(rows)}) · engine /internal/orders", style="bold grey70")]
        if rows:
            table = data_table("SYMBOL", {"QTY": 5, "FILLED": 6, "PRICE": 9, "ID": 4}, ("SIDE", "STATUS"))
            for i, o in enumerate(rows):
                side = str(o.get("side", "?"))
                table.add_row(short_symbol(o.get("symbol", NA)), Text(side, style="green" if side == "BUY" else "red"),
                              str(o.get("status", NA)), f"{safe_int(o.get('qty'))}", f"{safe_int(o.get('filled_qty'))}",
                              price(o.get("price")), str(o.get("client_order_id", o.get("id", NA))),
                              style="bold black on cyan" if i == self.selected else None)
            parts.append(table)
        else:
            parts.append(Text("None open right now (a filled order leaves this list).", style="grey50"))

        history = d.get("order_history") if isinstance(d.get("order_history"), list) else []
        parts += [Text(""), Text(f"TODAY ({len(history)}) · {d.get('log_dir', NA)}/trades.log", style="bold grey70")]
        if history:
            done = data_table("SYMBOL", {"QTY": 5, "FILLED": 6, "PRICE": 9, "FILL PX": 9, "ID": 4}, ("TIME", "SIDE", "STATUS"))
            colour = {"FILLED": "green", "PARTIAL": "yellow", "REJECTED": "red", "CANCELLED": "grey62"}
            for o in history:
                side, status = str(o["side"] or NA), str(o["status"])
                done.add_row(short_symbol(o.get("symbol", NA)), wall_time(o),
                             Text(side, style="green" if side == "BUY" else ("red" if side == "SELL" else "grey50")),
                             Text(status, style=colour.get(status, "cyan")), f"{o['qty']}", f"{o['filled']}",
                             price(paise(o.get("price_paise"))), price(paise(o.get("fill_price_paise"))), str(o["cl_ord_id"]))
            parts.append(done)
        else:
            parts.append(Text("No orders in trades.log yet.", style="grey50"))
        return Group(*parts)

    # ── view 3: positions & risk ──
    def render_risk_view(self) -> Any:
        return self.split(self.panel(self.render_positions(), "POSITIONS", "positions"),
                          self.panel(self.render_risk(), "RISK & LIMITS", "risk"))

    def render_positions(self, payload: Any = None) -> Any:
        d = self.fetcher.data
        rows = positions_map(d.get("positions") if payload is None else payload)
        by_symbol = as_dict(as_dict(d.get("pnl")).get("by_symbol"))
        from_engine = "by_symbol" in as_dict(d.get("pnl"))
        costs = as_dict(d.get("position_costs"))
        # The engine's by_symbol also lists symbols closed today with realized P&L.
        symbols = set(rows) | {s for s, r in by_symbol.items() if isinstance(r, dict)}
        if not symbols:
            return Text("No open positions.", style="grey50")
        table = data_table("SYMBOL", {"QTY": 6, "AVG": 9, "MARK": 9, "VALUE": 10, "UNREAL": 10, "REALIZED": 10}, ("PROD",))
        ordered = sorted(symbols, key=lambda s: -abs(safe_float(rows.get(s, {}).get("value"))))
        for i, symbol in enumerate(ordered):
            row, eng = rows.get(symbol, {}), as_dict(by_symbol.get(symbol))
            qty = num(eng.get("net_qty", row.get("qty", row.get("quantity"))))
            mark = num(row.get("mark_price", row.get("price", eng.get("mark_price"))))
            if from_engine:
                avg = num(eng.get("avg_price")) if eng.get("avg_known") is True else None
                unreal = paise(eng.get("unrealized_pnl_paise")) if eng.get("avg_known") is True else None
                realized = paise(eng.get("realized_pnl_paise"))
            else:  # older engine: rebuild from fills, and say so below
                avg = num(as_dict(costs.get(symbol)).get("avg_price"))
                unreal = (mark - avg) * qty if None not in (mark, avg, qty) and mark and avg else None
                realized = None
            # MFT-152: CNC = delivery, held across days; MIS = intraday, flattened at 15:20.
            product = row.get("product", eng.get("product"))
            prod = Text("CNC", style="cyan") if product == "DELIVERY" else Text("MIS" if product else "", style="grey62")
            table.add_row(short_symbol(symbol), prod, Text(f"{qty:+,.0f}" if qty is not None else NA, style="green" if (qty or 0) > 0 else ("red" if (qty or 0) < 0 else "grey62")),
                          price(avg), price(mark),
                          inr(num(row.get("value"))) if mark else NA,  # engine reports value 0 when it has no mark
                          Text(inr(unreal), style=self.pnl_color(unreal) if unreal is not None else "grey50"),
                          Text(inr(realized), style=self.pnl_color(realized) if realized is not None else "grey50"),
                          style="bold black on cyan" if i == self.selected else None)
        if from_engine:
            note = "Per-symbol P&L from the engine (/internal/pnl by_symbol). AVG N/A = flat, or restored from the journal without a price."
        else:
            note = "This engine predates per-symbol P&L: AVG / UNREAL rebuilt from logs/trades.log fills; REALIZED N/A."
        return Group(table, Text(note, style="grey50"))

    def render_risk(self) -> Any:
        d = self.fetcher.data
        pnl, risk = as_dict(d.get("pnl")), as_dict(d.get("risk"))
        daily = paise(pnl.get("daily_pnl_paise"))
        if daily is None:
            daily = num(pnl.get("pnl_today_net_inr"))  # replay shape
        limit = paise(risk.get("daily_loss_limit_paise"))
        orders = num(risk.get("orders"))
        grid = Table.grid(padding=(0, 2), expand=True)
        grid.add_column(style="grey62", no_wrap=True)
        grid.add_column(justify="right", no_wrap=True)

        def row(label: str, value: str, style: str = "white") -> None:
            grid.add_row(label, Text(value, style=style if value != NA else "grey50"))

        row("Daily P&L", inr(daily), self.pnl_color(daily))
        # MFT-162: the engine judges daily_loss_limit on intraday P&L only (MFT-152 step 4);
        # a delivery book's move is judged by the portfolio limits below.
        judged = paise(risk.get("intraday_pnl_paise"))
        if judged is not None:
            row("Intraday P&L", inr(judged), self.pnl_color(judged))
        else:
            judged = daily  # older engine: no split published
        if limit and judged is not None:
            used = max(0.0, -judged) / limit * 100
            row("Daily loss limit", f"{pct_bar(used)} {used:5.1f}% of {inr(limit)}", self.risk_color(used))
        else:
            row("Daily loss limit", NA)
        # Above the limits table, so a short terminal clips configuration, not the book.
        if "flatten_pending" in risk:  # MFT-156
            symbols = [short_symbol(as_dict(p).get("symbol")) for p in risk.get("flatten_pending_symbols") or []]
            pending = safe_int(risk.get("flatten_pending"))
            row("Flatten pending", f"{pending}: {', '.join(symbols)}" if pending else "none", "bold red" if pending else "green")
        self.delivery_book_rows(as_dict(risk.get("portfolio")), row)
        row("Realized", inr(paise(pnl.get("realized_pnl_paise"))))
        row("Unrealized", inr(paise(pnl.get("unrealized_pnl_paise"))))
        row("Week / Month", f"{inr(paise(pnl.get('weekly_pnl_paise')))} / {inr(paise(pnl.get('monthly_pnl_paise')))}")
        row("Max drawdown", inr(paise(pnl.get("max_drawdown_paise"))))
        gross = paise(risk.get("gross_exposure_paise", pnl.get("gross_exposure_paise")))
        row("Gross exposure", inr(gross))
        config = as_dict(d.get("engine_config"))
        limits = as_dict(config.get("limits"))
        cap = num(limits.get("max_gross_exposure"))
        if cap and gross is not None:
            used = abs(gross) / cap * 100
            row("Exposure limit", f"{pct_bar(used)} {used:5.1f}% of {inr(cap)}", self.risk_color(used))
        else:
            row("Exposure limit", inr(cap) if cap else NA)
        for key, label in (("max_order_value", "Max order value"), ("max_position_qty", "Max position qty"),
                           ("max_single_order_qty", "Max order qty"), ("max_open_orders", "Max open orders"),
                           ("portfolio_max_single_order_qty", "CNC max order qty"),
                           ("portfolio_max_position_qty", "CNC max position qty")):
            value = num(limits.get(key))
            row(label, NA if value is None else (inr(value) if key == "max_order_value" else f"{value:,.0f}"))
        row("Orders/Fills/Cxl/Rej", "/".join(str(safe_int(risk.get(k))) if k in risk else NA
                                            for k in ("orders", "fills", "cancels", "rejects")))
        if orders:  # the engine reports 0.0 rates when no orders exist; that is not a rate
            # the engine's fill_rate is fill EVENTS per order, so partial fills push it past 1 (2.38 read as 238%)
            row("Fills per order / Reject rate", f"{safe_float(risk.get('fill_rate')):.2f} / {safe_float(risk.get('reject_rate')) * 100:.1f}%")
        else:
            row("Fills per order / Reject rate", NA)
        row("Book gaps / Stale feed", f"{risk.get('book_gaps', NA)} / {risk.get('stale_feed_events', NA)}")
        row("Kill switches (count)", str(risk.get("kill_switches", NA)))
        locked = risk.get("risk_locked")
        row("Risk lock", NA if locked is None else (f"LOCKED: {risk.get('kill_reason') or '-'}" if locked else "clear"),
            "bold red" if locked else "green")
        guard = risk.get("overnight_position_guard")
        row("Overnight guard", NA if guard is None else (f"ON: {risk.get('overnight_position_guard_reason') or '-'}" if guard else "off"),
            "bold red" if guard else "green")
        engine = as_dict(d.get("engine_proc"))
        if not engine and config.get("exited") and config.get("readable"):
            note = f"Limits from the LAST engine's config {config.get('path')} — that engine has exited."
        elif not engine:
            note = ("Limits: N/A — no trading_firm process found. config.yaml is NOT read as a stand-in: "
                    "a paper-smoke session runs its own config with different limits.")
        elif not config.get("readable"):
            note = f"Limits: N/A — engine pid {engine.get('pid')} config {config.get('path')} is unreadable."
        else:
            missing = [k for k in ("max_gross_exposure",) if k not in limits]
            note = (f"Limits from {config.get('path')} (engine pid {engine.get('pid')}; the engine re-reads it on reload)."
                    + (f" Not set there, so the engine's built-in default applies: {', '.join(missing)}." if missing else ""))
        return Group(grid, Text(note, style="grey50"))

    def delivery_book_rows(self, book: dict[str, Any], row: Any) -> None:
        """MFT-162: the delivery book against its MFT-046 limits. A breach LOCKS
        (freezes) the book; liquidation is only POST /internal/portfolio/flatten."""
        if not book:
            row("Delivery book", NA)
            return
        locked = book.get("locked") is True
        row("Delivery book", f"LOCKED: {book.get('reason') or '-'}" if locked else "trading allowed",
            "bold red" if locked else "green")
        cap, equity = paise(book.get("capital_paise")), paise(book.get("equity_paise"))
        row("  Equity / capital", f"{inr(equity)} / {inr(cap)}" if cap else NA)
        for label, ref_key, limit_key in (("  Drawdown from peak", "peak_equity_paise", "max_drawdown_pct"),
                                          ("  Day loss from open", "day_baseline_paise", "max_day_loss_pct")):
            ref, max_pct = paise(book.get(ref_key)), num(book.get(limit_key))
            if not cap or not ref or equity is None or not max_pct:
                row(label, NA)  # no reference yet: the engine sets it on the first marked observation
                continue
            pct = max(0.0, ref - equity) / cap * 100
            used = pct / max_pct * 100
            row(label, f"{pct_bar(used)} {pct:4.1f}% of {max_pct:g}%", self.risk_color(used))
        row("  Paced orders queued", str(safe_int(book.get("paced_intents"))))

    # ── view 2: execution ──
    def render_execution(self) -> Any:
        d = self.fetcher.data
        health, risk = as_dict(d.get("health")), as_dict(d.get("risk"))
        latency = as_dict(health.get("latency"))
        stages = data_table("STAGE", {"COUNT": 7, "P50": 7, "P95": 7, "P99": 7, "AVG": 7})
        for stage in LATENCY_STAGES:
            s = as_dict(latency.get(stage))
            count = safe_int(s.get("count"))
            vals = [f"{safe_float(s.get(k)):,.0f}" if count > 0 and has_value(s.get(k)) else NA
                    for k in ("p50_us", "p95_us", "p99_us", "avg_us")]
            stages.add_row(stage, f"{count:,}" if s else NA, *vals)

        flow = Table.grid(padding=(0, 2), expand=True)
        flow.add_column(style="grey62", no_wrap=True)
        flow.add_column(justify="right", no_wrap=True)
        for key in ("orders", "fills", "cancels", "rejects"):
            flow.add_row(key.capitalize(), str(safe_int(risk[key])) if key in risk else NA)
        gateway = as_dict(health.get("gateway"))
        last = str(gateway.get("last_reject") or NA)
        flow.add_row("Last reject", Text(last, style="yellow" if last not in {NA, "NONE", "None"} else "grey62"))
        by_reason = as_dict(gateway.get("rejects_by_reason"))
        for reason, count in sorted(by_reason.items(), key=lambda kv: -safe_int(kv[1])):
            flow.add_row(f"  {reason}", str(safe_int(count)))
        if gateway and not by_reason:
            flow.add_row("  by reason", "none")
        left = Group(Text("LATENCY µs (in-process only: the ~45 ms broker round trip is not in these)", style="bold grey70"),
                     stages, Text(""), Text("ORDER FLOW", style="bold grey70"), flow)
        # Compact and wrapping, at the top of the roomier panel: it must stay visible when the
        # view stacks on a narrow terminal and the EXECUTION panel clips.
        broker = Text()
        for label, value, style in sandbox_shadow_rows(health):
            broker.append(f"{label} ", style="grey62")
            broker.append(value, style=style or "")
            broker.append("   ")

        events = d.get("trade_events") if isinstance(d.get("trade_events"), list) else []
        table = data_table("EVENT", {"QTY": 5, "PRICE": 9, "ID": 4}, ("TIME", "SYMBOL", "SIDE"))
        for e in events:
            side = str(e.get("side") or "")
            px = paise(e.get("price_paise")) if has_value(e.get("price_paise")) else num(e.get("price"))
            table.add_row(str(e.get("event", NA)), wall_time(e), short_symbol(e.get("symbol", NA)),
                          Text(side or NA, style="green" if side == "BUY" else ("red" if side == "SELL" else "grey50")),
                          f"{safe_int(e.get('qty'))}" if has_value(e.get("qty")) else NA, price(px), str(e.get("cl_ord_id", NA)))
        source = Text(f"From {d.get('log_dir', NA)}/trades.log, newest first.", style="grey50")
        right = Group(Text("BROKER · Upstox sandbox shadow (place then cancel; never fills)", style="bold grey70"), broker,
                      Text(""), table if events else Text("No order or fill events in trades.log.", style="grey50"), source)
        return self.split(self.panel(left, "EXECUTION", "health"), self.panel(right, "ORDER EVENTS"))

    # ── view 4: logs ──
    def render_logs(self) -> Any:
        d = self.fetcher.data
        all_rows = d.get("engine_logs") if isinstance(d.get("engine_logs"), list) else []
        rows = filter_logs(all_rows, self.log_filter)
        label = LOG_FILTERS[self.log_filter % len(LOG_FILTERS)][0]
        table = data_table("EVENT", {}, ("TIME", "LOG", "LEVEL"))
        table.add_column("DETAIL", no_wrap=True, overflow="ellipsis", ratio=1)
        for r in rows:
            level = str(r.get("level") or "INFO").upper()
            style = "red" if level in {"ERROR", "CRITICAL"} else ("yellow" if level.startswith("WARN") else None)
            table.add_row(str(r.get("event", NA)), wall_time(r), str(r.get("_log", "")), level, log_detail(r), style=style)
        engine = as_dict(d.get("engine_proc"))
        if engine:
            suffix = ""
        elif as_dict(d.get("engine_config")).get("exited"):
            suffix = " (engine exited: last session's logs)"
        else:
            suffix = " (no engine process: showing the default log dir)"
        where = f"{d.get('log_dir', NA)}{suffix}"
        empty = "No engine log lines." if not all_rows else f"No {label} lines among the last {len(all_rows)}."
        body = Group(table if rows else Text(empty, style="grey50"),
                     Text(f"Newest first, merged from {', '.join(f'{n}.log' for n in ENGINE_LOGS)} in {where}. "
                          "Fields whose name suggests a secret are redacted.", style="grey50"))
        return self.panel(body, f"ENGINE LOGS · filter {label} ({len(rows)}/{len(all_rows)}) · f to change")

    # ── view 5: research ──
    def render_research(self) -> Any:
        d = self.fetcher.data
        ranked = d.get("ranked")
        rows = [r for r in ranked if isinstance(r, dict)] if isinstance(ranked, list) else []
        table = Table(box=box.SIMPLE_HEAD, expand=True, header_style="grey62", style=PANEL)
        table.add_column("#", justify="right")
        table.add_column("CANDIDATE", no_wrap=True)
        table.add_column("GATES", justify="right")
        table.add_column("RECOMMENDATION")
        table.add_column("P(skill) / req", justify="right")
        table.add_column("FAILED")
        table.add_column("PILOT (MFT-153)")
        for i, r in enumerate(rows):
            dsr = as_dict(r.get("deflated_sharpe"))
            p, req = num(dsr.get("deflated_probability")), num(dsr.get("required_probability"))
            rec = str(r.get("recommendation", NA))
            table.add_row(str(r.get("rank", NA)), str(r.get("alpha_name", NA)),
                          f"{safe_int(r.get('gates_passed'))}/{safe_int(r.get('gates_total'))}",
                          Text(rec, style="bold cyan" if rec == "PAPER_TRADE" else "white"),
                          f"{p:.4f} / {req:.5f}" if p is not None and req is not None else NA,
                          ", ".join(r.get("failed_gates") or []) or "-",
                          self.pilot_cell(as_dict(r.get("pilot"))),
                          style="bold black on cyan" if i == self.selected else None)
        stops = []
        for name, stop in as_dict(d.get("relative_stops")).items():  # MFT-157
            excess, level = num(stop.get("trailing_excess")), num(stop.get("stop_level"))
            line = Text(f"Relative stop · {name}: ", style="grey62")
            status = str(stop.get("status", NA))
            line.append(status, style="bold red" if "BREACH" in status else "white")
            line.append(f"  trailing excess {excess:+.1%}" if excess is not None else "  trailing excess N/A", style="white")
            line.append(f" vs stop {level:+.1%}" if level is not None else "", style="grey62")
            line.append(f"  · {safe_int(stop.get('sessions_observed'))}/{safe_int(stop.get('window_sessions'))} sessions"
                        f" · {str(stop.get('generated_at', NA))[:16]}", style="grey62")
            stops.append(line)
        left = Group(table if rows else Text("No ranked candidates file (intelligence/agents/proposals/ranked_candidates.json).", style="grey50"),
                     *stops,
                     Text("Holds ranked rows only; the full per-gate corpus view is N/A until the ranker writes it. "
                          "PAPER_TRADE and PILOT_ELIGIBLE are the ranker's recommendations, not decisions "
                          "(MFT-022, MFT-153: each stage needs the Head of Trading's sign-off).", style="grey50"))
        mtime = d.get("ranked_mtime")
        written = (f" · written {datetime.fromtimestamp(mtime, IST):%Y-%m-%d %H:%M} ({age_label(time.time() - mtime)} ago)"
                   if mtime else "")
        return self.split(self.panel(left, f"RANKED CANDIDATES{written}"),
                          self.panel(self.render_data_quality(), "DATA QUALITY"))

    @staticmethod
    def pilot_cell(pilot: dict[str, Any]) -> Text:
        status = str(pilot.get("status") or "")
        if not status:
            return Text("-", style="grey50")
        style = {"PILOT_ELIGIBLE": "bold cyan", "FROZEN_RECOMMEND_EXIT": "bold white on red3"}.get(status, "white")
        stage = pilot.get("stage_eligible")
        return Text(f"{status} ({stage})" if stage else status, style=style)

    def render_data_quality(self) -> Any:
        d = self.fetcher.data
        grid = Table.grid(padding=(0, 2), expand=True)
        grid.add_column(style="grey62", no_wrap=True)
        grid.add_column()
        dq = as_dict(d.get("data_quality"))
        if dq:
            cls = str(dq.get("classification", NA))
            grid.add_row("Historical gate", Text(cls, style="green" if cls == "RESEARCH_CLEAN" else "bold yellow"))
            grid.add_row("alpha_allowed", Text(str(dq.get("alpha_allowed")), style="green" if dq.get("alpha_allowed") is True else "bold yellow"))
            grid.add_row("Scope", f"{dq.get('unit', NA)} x{dq.get('interval', NA)}")
            grid.add_row("Generated", str(dq.get("generated_at", NA))[:19])
            grid.add_row("Reason", Text(str(dq.get("reason", ""))[:120], style="grey62"))
        else:
            grid.add_row("Historical gate", Text(NA, style="grey50"))
        pit = as_dict(d.get("pit_quality"))
        if pit:
            grid.add_row("", "")
            grid.add_row("Candidate PIT scope", str(pit.get("generated_at", NA))[:19])
            grid.add_row("Global block binding", str(pit.get("global_platform_quality_remains_binding", NA)))
            for key, value in as_dict(pit.get("summary")).items():
                if not isinstance(value, (dict, list)):
                    grid.add_row(f"  {key}", str(value))
        return grid

    # ── view 6: book (MFT-163) ──
    def render_book(self) -> Any:
        desk = as_dict(self.fetcher.data.get("desk"))
        return self.split(self.panel(self.render_rebalance(as_dict(desk.get("rebalance"))), "REBALANCE"),
                          self.panel(Group(self.render_concentration(as_dict(desk.get("concentration"))), Text(""),
                                           self.render_corporate_actions(desk), Text(""),
                                           self.render_execution_quality(desk), Text(""),
                                           self.render_benchmark(as_dict(desk.get("benchmark")))),
                                     "BOOK · EXECUTION · BENCHMARK"))

    def render_rebalance(self, rb: dict[str, Any]) -> Any:
        if not rb:
            return Text("No basket session: the running engine's config has no basket_replay_path "
                        "(or no engine is running).", style="grey50")
        c = as_dict(rb.get("counts"))
        legs = rb.get("legs") or []
        target, held = num(rb.get("target_inr")), num(rb.get("held_inr"))
        head = Text(f"Decision {rb.get('decision_date', NA)} · {len(legs)} legs: ", style="grey62")
        for label, key, style in (("filled", "FILLED", "green"), ("partial", "PARTIAL", "yellow"), ("working", "WORKING", "cyan"),
                                  ("rejected", "REJECTED", "bold red"), ("not started", "NOT STARTED", "white"),
                                  ("unaffordable", "UNAFFORDABLE", "grey50")):
            head.append(f"{safe_int(c.get(key))} {label}  ", style=style)
        used = held / target * 100 if target and held is not None else 0.0
        deployed = Text("Deployed ", style="grey62")
        deployed.append(f"{pct_bar(min(used, 100.0))} {inr(held)} of {inr(target)} ({used:.1f}%)",
                        style="green" if used >= 97 else "white")  # MFT-142: 97% invested floor
        paced = as_dict(as_dict(self.fetcher.data.get("risk")).get("portfolio")).get("paced_intents")
        extra = Text(f"Queued in the pacer: {safe_int(paced) if paced is not None else NA} · "
                     f"exits pending: {len(rb.get('exits_pending') or [])} · out of scope: {safe_int(rb.get('out_of_scope'))}",
                     style="grey62")
        order = ("REJECTED", "PARTIAL", "WORKING", "NOT STARTED", "UNAFFORDABLE", "FILLED")  # what needs attention first
        rank = {s: i for i, s in enumerate(order)}
        kind = lambda r: next((s for s in order if str(r["status"]).startswith(s)), "")  # noqa: E731
        rows = sorted(legs, key=lambda r: (rank.get(kind(r), len(order)), safe_float(r.get("pct_of_target"))))
        table = data_table("SYMBOL", {"TARGET": 10, "QTY": 6, "VALUE": 10, "% TGT": 6}, ("STATUS",))
        colour = {"FILLED": "green", "PARTIAL": "yellow", "WORKING": "cyan", "REJECTED": "bold red", "UNAFFORDABLE": "grey50"}
        for i, r in enumerate(rows):
            pct = num(r.get("pct_of_target"))
            table.add_row(short_symbol(r["key"]), Text(str(r["status"]), style=colour.get(kind(r), "white")),
                          inr(num(r.get("target_inr"))), f"{safe_int(r.get('qty')):,}", inr(num(r.get("value_inr"))),
                          f"{pct:.0f}%" if pct is not None else NA,
                          style="bold black on cyan" if i == self.selected else None)
        return Group(head, deployed, extra, table)

    def render_concentration(self, conc: dict[str, Any]) -> Any:
        grid = self.kv_grid()
        grid.add_row(Text("BOOK", style="bold grey70"), "")
        if not conc or not conc.get("names"):
            grid.add_row("Delivery names", Text("none held", style="grey50"))
            return grid
        grid.add_row("Delivery names", f"{safe_int(conc.get('names'))}"
                     + (f" ({safe_int(conc.get('unmarked'))} without a mark)" if conc.get("unmarked") else ""))
        cash = num(conc.get("cash_inr"))
        grid.add_row("Invested / cash", f"{inr(num(conc.get('invested_inr')))} / {inr(cash) if cash is not None else NA}")
        eff = num(conc.get("effective_names"))
        grid.add_row("Effective names (1/HHI)", f"{eff:.0f}" if eff else NA)
        top = conc.get("top") or []
        grid.add_row("Top weights", ", ".join(f"{short_symbol(k)} {w:.1%}" for k, w in top) or NA)
        sectors = conc.get("sector") or []
        grid.add_row("Top industries", Text(", ".join(f"{s} {w:.1%}" for s, w in sectors[:5]) or NA))
        unmapped = conc.get("sector_unmapped")
        unmapped_weight = num(conc.get("sector_unmapped_weight"))
        grid.add_row("Unmapped names", Text(str(unmapped) if unmapped is not None else NA,
                                             style="yellow" if unmapped else "grey70"))
        grid.add_row("Unmapped weight", f"{unmapped_weight:.1%}" if unmapped_weight is not None else NA)
        grid.add_row("Industry map", Text(
            f"{conc.get('sector_map_date') or NA} · display only, not PIT"
            if conc.get("sector_map_available") else f"{NA}: map missing or invalid", style="grey50"))
        return grid

    @staticmethod
    def render_corporate_actions(desk: dict[str, Any]) -> Any:
        """MFT-176: the engine cannot adjust a held name for a bonus/split, so a passed
        ex-date means that name's mark and share count are wrong until it is resolved."""
        head = Text("CORPORATE ACTIONS · held names", style="bold grey70")
        if "corporate_actions" not in desk:
            return Group(head, Text("N/A: no campaign journal in this engine's config", style="grey50"))
        ca = desk.get("corporate_actions")
        if not ca:
            return Group(head, Text("NOT CHECKED: run basket_replay.py actions --campaign-dir <campaign> "
                                    "(prepare runs it before each session)", style="bold yellow"))
        hits = ca.get("hits") or []
        head.append(f"  checked {str(ca.get('checked_at', NA))[:16]} through {(ca.get('window') or [NA, NA])[-1]}",
                    style="grey62")
        if not hits:
            return Group(head, Text(f"None announced for the {safe_int(ca.get('held'))} held names.", style="green"))
        table = data_table("SYMBOL", {}, ("EX-DATE", "KIND"))
        table.add_column("SUBJECT", overflow="ellipsis", no_wrap=True, ratio=1)
        for h in hits:
            style = "bold white on red3" if h.get("blocking") else ("grey62" if h.get("kind") == "dividend" else "yellow")
            table.add_row(str(h.get("symbol") or short_symbol(h.get("instrument_key"))), str(h.get("ex_date")),
                          str(h.get("kind")), str(h.get("subject")), style=style)
        note = ("PASSED: this name's mark and qty are wrong (no engine adjustment); the next prepare refuses."
                if any(h.get("blocking") for h in hits) else
                "Yellow: upcoming; the next prepare after the ex-date refuses. Dividends are not credited in paper.")
        return Group(head, table, Text(note, style="bold red" if "PASSED" in note else "grey50"))

    def render_execution_quality(self, desk: dict[str, Any]) -> Any:
        grid = self.kv_grid(3)
        grid.add_row(Text("EXECUTION QUALITY", style="bold grey70"), Text("today", style="grey62"), Text("campaign", style="grey62"))
        today, camp = as_dict(desk.get("execution_today")), as_dict(desk.get("execution_campaign"))

        def both(fn: Any) -> tuple[str, str]:
            return fn(today) if today else NA, fn(camp) if camp else NA

        def slip(e: dict[str, Any]) -> str:
            w, worst = num(e.get("slippage_bps_wavg")), num(e.get("slippage_bps_worst"))
            return f"{w:+.1f} bps (worst {worst:+.1f})" if w is not None else NA

        def fees(e: dict[str, Any]) -> str:
            bps = num(e.get("fees_bps"))
            return f"{inr(num(e.get('fees_inr')))} = {bps:.1f} bps" if bps is not None else NA

        def model(e: dict[str, Any]) -> str:
            exp, got = num(e.get("expected_fees_inr")), num(e.get("fees_inr"))
            return f"{inr(exp)} ({(got - exp) / exp:+.1%})" if exp and got is not None else NA

        grid.add_row("Orders filled", *both(lambda e: f"{safe_int(e.get('orders'))} ({inr(num(e.get('notional_inr')))})"))
        grid.add_row("Slippage vs decision", *both(slip))
        grid.add_row("Fees charged", *both(fees))
        grid.add_row("Fees per india_costs", *both(model))
        note = Text("Decision price = the touch each order was sized on (ask for buys, bid for sells), so the half-spread is "
                    "NOT in these bps; the cost model assumes 2.0 bps slippage. Paper fills walk the live book: depth, not impact.",
                    style="grey50")
        return Group(grid, note)

    def render_benchmark(self, bm: dict[str, Any]) -> Any:
        grid = self.kv_grid()
        grid.add_row(Text("FORWARD TEST vs OWN UNIVERSE", style="bold grey70"), "")
        if not bm:
            grid.add_row("Forward holdout", Text(f"{NA}: no pilot candidate names one", style="grey50"))
            return grid
        decisions = safe_int(bm.get("decisions"))
        grid.add_row("Decisions since cutoff", f"{decisions} (cutoff {bm.get('cutoff', NA)}, panel {bm.get('latest_panel_date', NA)})")
        if not decisions:
            grid.add_row("Book / universe / excess", Text("N/A: no completed forward month yet", style="grey50"))
        else:
            b, u, x = num(bm.get("book")), num(bm.get("universe")), num(bm.get("excess"))
            grid.add_row("Book / universe / excess", " / ".join(f"{v:+.2%}" if v is not None else NA for v in (b, u, x)))
        t, stop = num(bm.get("trailing_excess")), num(bm.get("stop_level"))
        grid.add_row("Relative stop (MFT-157)", str(bm.get("stop_status") or NA))
        grid.add_row("  trailing excess / stop", f"{f'{t:+.1%}' if t is not None else NA} / "
                     f"{f'{stop:+.1%}' if stop is not None else NA}")
        grid.add_row("As of", str(bm.get("generated_at") or NA)[:16])
        return grid

    @staticmethod
    def kv_grid(columns: int = 2) -> Table:
        grid = Table.grid(padding=(0, 2), expand=True)
        grid.add_column(style="grey62", no_wrap=True, min_width=24)  # labels never ellipsise
        for _ in range(columns - 1):
            # values wrap: with no_wrap one long value (Top weights) set the column wider than the
            # pane, and the crop cut every short right-justified value ("105") off the screen
            grid.add_column(justify="right")
        return grid

    # ── view 7: desk (MFT-163) ──
    def render_desk(self) -> Any:
        d = self.fetcher.data
        desk = as_dict(d.get("desk"))
        left = Group(self.render_campaign(as_dict(desk.get("campaign")), "COUNTING (MFT-102)"),
                     Text(""), self.render_campaign(as_dict(desk.get("rehearsal")), "REHEARSAL (does not count)"),
                     Text(""), self.render_reconciliation())
        return self.split(self.panel(left, "CAMPAIGN · RECONCILIATION"),
                          self.panel(Group(self.render_controls(desk.get("controls") or []), Text(""), self.render_alerts()),
                                     "CONTROL ACTIONS · ALERTS"))

    def render_campaign(self, camp: dict[str, Any], title: str) -> Any:
        head = Text(f"{title}: ", style="bold grey70")
        if not camp:
            head.append("no manifest", style="grey50")
            return head
        head.append(f"{safe_int(camp.get('clean'))}/{safe_int(camp.get('required'))} clean, "
                    f"{safe_int(camp.get('recorded'))} recorded", style="white")
        parts: list[Any] = [head]
        if not camp.get("broker_ack_limit_set"):
            parts.append(Text("paper_validation_broker_ack_us is unset (MFT-140): no session can pass the broker-ack check.",
                              style="yellow"))
        sessions = camp.get("sessions") or []
        if sessions:
            table = data_table("SESSION", {}, ("RESULT",))
            table.add_column("FAILED CHECKS", overflow="fold", ratio=1)
            for s in sessions[-8:]:
                table.add_row(str(s.get("session_id")), Text("CLEAN" if s.get("clean") else "not clean",
                                                             style="green" if s.get("clean") else "yellow"),
                              ", ".join(s.get("failed") or []) or "-")
            parts.append(table)
        parts.append(Text(f"{camp.get('path')} · a display mirror; the decision is "
                          "trading_firm --validate-upstox-paper-manifest", style="grey50"))
        return Group(*parts)

    def render_reconciliation(self) -> Any:
        grid = self.kv_grid()
        grid.add_row(Text("RECONCILIATION", style="bold grey70"), "")
        grid.add_row("P&L (paper)", "per session, in the manifest's P&L reconciled check")
        grid.add_row("Broker holdings", Text(f"{NA}: MFT-155 not built (live only; paper has no broker book)", style="grey50"))
        grid.add_row("Broker funds / margin", Text(f"{NA}: no broker call from this console; needed before live", style="grey50"))
        return grid

    def render_controls(self, rows: list[Any]) -> Any:
        parts: list[Any] = [Text("CONTROL ACTIONS · risk.log + system.log, newest first", style="bold grey70")]
        rows = sorted((r for r in rows if isinstance(r, dict)), key=lambda r: -safe_float(r.get("ts_wall_ns")))[:12]
        if not rows:
            parts.append(Text("None in this session's logs.", style="grey50"))
            return Group(*parts)
        table = data_table("EVENT", {}, ("TIME",))
        table.add_column("SOURCE / REASON", overflow="ellipsis", no_wrap=True, ratio=1)
        for r in rows:
            detail = " ".join(f"{k}={r[k]}" for k in ("source", "reason", "count", "symbol", "cause") if r.get(k) not in (None, ""))
            level = str(r.get("level") or "").upper()
            table.add_row(Text(str(r.get("event")), style="red" if level == "CRITICAL" else None), wall_time(r), detail or "-")
        parts.append(table)
        return Group(*parts)

    def render_alerts(self) -> Any:
        d = self.fetcher.data
        acks = as_dict(d.get("desk")).get("acks") or set()
        alerts = [a for a in (d.get("alerts") or []) if isinstance(a, dict)]
        parts: list[Any] = [Text("ALERTS · a acknowledges every one shown (kept in runtime/, never sent to the engine)",
                                 style="bold grey70")]
        if not alerts:
            parts.append(Text("None.", style="grey50"))
            return Group(*parts)
        table = data_table("MESSAGE", {}, ("STATE", "LEVEL"))
        for a in alerts:
            new = desk_book.alert_id(a) not in acks
            level = str(a.get("level") or "INFO").upper()
            table.add_row(str(a.get("message") or a.get("event") or "")[:80],
                          Text("NEW" if new else "acked", style="bold yellow" if new else "grey50"),
                          Text(level, style="red" if level in {"CRITICAL", "ERROR"} else None))
        parts.append(table)
        return Group(*parts)

    def acknowledge_alerts(self) -> None:
        unacked = self.unacked_alerts()
        if not unacked:
            return
        desk = as_dict(self.fetcher.data.get("desk"))
        acks = set(desk.get("acks") or set()) | {desk_book.alert_id(a) for a in unacked}
        try:
            desk_book.save_acks(ROOT / ALERT_ACKS, acks)
        except OSError as exc:
            self.events.appendleft(f"{datetime.now(IST):%H:%M:%S} alert ack NOT saved: {exc}")
            return
        self.fetcher.data = {**self.fetcher.data, "desk": {**desk, "acks": acks}}  # swap, never mutate
        self.events.appendleft(f"{datetime.now(IST):%H:%M:%S} acknowledged {len(unacked)} alert(s)")
        try:
            log_agent(AGENT, "INFO", "operator console: alerts acknowledged", count=len(unacked))
        except Exception:
            pass

    # ── status bar / footer ──
    def render_status(self, compact: bool = False) -> Panel:
        d = self.fetcher.data
        rates, agents = as_dict(d.get("rates")), as_dict(d.get("agent_health"))
        latency = as_dict(as_dict(as_dict(d.get("health")).get("latency")).get("end_to_end"))
        flat = as_dict(d.get("latency"))  # replay shape
        line = Text(" ")

        def item(label: str, value: str) -> None:
            line.append(f"{label} ", style="grey62")
            line.append(f"{value}  ", style="grey50" if value.startswith(NA) else "white")

        mps, ops = num(rates.get("msg_per_s")), num(rates.get("ord_per_s"))
        item("msg/s", f"{mps:,.0f}" if mps is not None else NA)
        item("ord/s", f"{ops:,.2f}" if ops is not None else NA)
        if safe_int(latency.get("count")) > 0:
            item("e2e p50/p99", f"{safe_int(latency.get('p50_us')):,}/{safe_int(latency.get('p99_us')):,} µs")
        elif has_value(flat.get("end_to_end_p99_us")):
            item("e2e p99", f"{safe_float(flat['end_to_end_p99_us']):,.0f} µs (replay)")
        else:
            item("e2e p50/p99", f"{NA} (no samples)")
        metrics = as_dict(d.get("metrics"))
        drops, reconnects = num(metrics.get("void_systems_dropped_messages_total")), num(metrics.get("void_systems_reconnects_total"))
        item("drops/reconnects", f"{drops:,.0f}/{reconnects:,.0f}" if drops is not None and reconnects is not None else f"{NA} (no /metrics)")
        queue = as_dict(as_dict(d.get("health")).get("market_data_queue"))
        depth, cap = num(queue.get("depth")), num(queue.get("capacity"))
        item("md queue", f"{depth:,.0f}/{cap:,.0f}" if depth is not None and cap else NA)
        if agents:
            item("agents ok/idle/warn/fail", f"{agents['healthy']}/{agents['idle']}/{agents['degraded']}/{agents['failed']}")
        engine = as_dict(d.get("engine_proc"))
        if engine:
            extra = f" ({engine['count']} engines running: showing the newest)" if safe_int(engine.get("count")) > 1 else ""
            item("engine", f"pid {engine.get('pid')} port {self.fetcher.base_url.rsplit(':', 1)[-1]}{extra}")
        else:
            item("engine", f"{NA} (no process)")
        errors = [f"{k}: {v}" for k, v in self.fetcher.errors.items() if v]
        engine_alerts = filter_logs(d.get("engine_logs") or [], 1)
        n_errors = len(filter_logs(engine_alerts, 2))
        err = Text(" engine WARN/ERROR ", style="grey62")
        err.append(f"{len(engine_alerts) - n_errors}/{n_errors} (session log tail)",
                   style="red" if n_errors else "yellow" if engine_alerts else "grey50")
        err.append("  poll error: ", style="grey62")
        err.append(errors[0][:150] if errors else "-", style="red" if errors else "grey50")
        lines = [line, err]
        alerts = engine_alerts + [a for a in (d.get("alerts") or []) if isinstance(a, dict)]
        alerts.sort(key=lambda a: safe_int(a.get("ts_wall_ns") if a.get("_log") else a.get("ts_ns"))
                    or safe_float(a.get("_source_mtime_s")) * 1e9, reverse=True)
        if as_dict(d.get("health")).get("paused") is True:
            pause_events = {"trading_paused", "feed_staleness_pause", "write_ahead_journal_open_failed"}
            pause = next((a for a in engine_alerts if a.get("event") in pause_events), None)
            if pause:
                alerts.remove(pause)
                alerts.insert(0, pause)
            else:
                lines.append(Text(" PAUSED: reason unavailable in session log tail", style="yellow"))
        lines.extend(Text(f" {e}", style="cyan") for e in list(self.events)[:2])
        for alert in alerts:
            if len(lines) >= (2 if compact else 5):
                break
            level = str(alert.get("level") or "INFO").upper()
            engine = bool(alert.get("_log"))
            age = ns_age_seconds(alert.get("ts_wall_ns") if engine else alert.get("ts_ns"))
            if age is None and alert.get("_source_mtime_s"):
                age = max(0.0, time.time() - safe_float(alert["_source_mtime_s"]))
            style = "red" if level in {"CRITICAL", "ERROR"} else ("yellow" if level.startswith("WARN") else "grey62")
            source = f"engine/{alert['_log']}" if engine else "agent"
            detail = f"{alert.get('event', '')} {log_detail(alert)}" if engine else str(alert.get("message") or alert.get("event") or "")
            lines.append(Text(f" {age_label(age):>6} ago {level:<8} {source} {' '.join(detail.split())}", style=style))
        for row in lines:
            row.no_wrap, row.overflow = True, "ellipsis"
        if compact:
            lines = lines[:2]
        return Panel(Group(*lines), title="STATUS · EVENTS", title_align="left", style=PANEL, border_style="grey35", box=box.SQUARE)

    @staticmethod
    def render_footer(command: str | None = None) -> Text:
        if command is not None:
            text = Text(f" :{command}", style="bold white", no_wrap=True, overflow="ellipsis")
            text.append("█  enter run · esc cancel · navigation only (CHAIN, LADDER, LIQ, VIEW, HELP)", style="grey62")
            return text
        return Text(" READ-ONLY · p/s/c/x/K disabled | q quit 1-9 views j/k [ ] h/l ⏎ : cmd f a r ? help",
                    style="grey62", no_wrap=True, overflow="ellipsis")

    def render_help(self) -> Any:
        table = Table(box=box.SIMPLE_HEAD, header_style="grey62", style=PANEL)
        table.add_column("KEY")
        table.add_column("ACTION")
        for key, action in [("1 2 3 4 5", "market / execution / risk / logs / research views"),
                            ("6 7", "book (rebalance, execution quality, benchmark) / desk (campaign, controls, alerts)"),
                            ("a", "acknowledge the alerts shown (the console's own file; nothing reaches the engine)"),
                            ("j k ↑ ↓", "move selection"), ("[ ]", "previous / next symbol in the depth ladder"),
                            ("8 9", "option CHAIN with its 30-level ladder / LIQUIDITY: recorder, ATM cost now, today, distribution"),
                            ("[ ] (8-9)", "previous / next option chain (NIFTY weekly, monthlies, then the 30 stocks)"),
                            ("j k (8)", "move along the strikes (the ladder follows); h l ← →: call / put side"),
                            ("⏎ / esc", "full-screen ladder (8) or distribution (9) on small terminals / back"),
                            (":", "navigation line: CHAIN BANKNIFTY · CHAIN NIFTY M · LADDER NIFTY 22500 CE · LIQ · VIEW 3"),
                            ("f", "logs view: cycle filter ALL / WARN+ / ERROR"), ("r", "refresh now"), ("?", "toggle this help"),
                            ("q", "quit (press twice within 3 s when the engine reports LIVE)")]:
            table.add_row(key, action)
        for key, action in DISABLED_ACTIONS.items():
            table.add_row(Text(key, style="grey50"), Text(f"{action}: DISABLED (read-only, audited)", style="grey50"))
        return self.panel(table, "HELP")

    def chain_view(self) -> Any:
        width, height = self.console.size
        wide = width >= 170
        body_h = height - self.layout["header"].size - self.layout["status"].size - 1
        md, errors = self.md.data, self.md.errors
        if self.full_panel and not wide:
            body, title = md_views.render_ladder(md, max(3, body_h - 12))   # the facts wrap to 3 lines here
            return self.panel(body, md_views.source_title(title, md, errors, "ladder"))
        # Extra columns only when the CHAIN PANEL itself is wide (3/5 of the row beside the ladder).
        chain_w = width * 3 // 5 if wide else width
        chain, title = md_views.render_chain(md, errors, self.chain_sel, self.side, chain_w >= 140, max(3, body_h - 7))
        left = self.panel(chain, md_views.source_title(title, md, errors, "chain"))
        if not wide:
            return left
        ladder, ltitle = md_views.render_ladder(md, max(3, body_h - 10))
        layout = Layout()
        layout.split_row(Layout(left, ratio=3), Layout(self.panel(ladder, md_views.source_title(ltitle, md, errors, "ladder")), ratio=2))
        return layout

    def liquidity_view(self) -> Any:
        width, height = self.console.size
        body_h = height - self.layout["header"].size - self.layout["status"].size - 1
        md, errors = self.md.data, self.md.errors
        compact = height < COMPACT_H
        if self.full_panel and compact:
            dist, dtitle = md_views.render_distribution(md, max(1, body_h - 7))
            return self.panel(dist, dtitle)
        left = self.panel(Group(md_views.render_recorder(md, errors), md_views.render_atm_now(md),
                                md_views.render_spark(md, compact), md_views.banner(md)),
                          md_views.source_title("RECORDER · ATM NOW (buy/sell cost, bps of mid) · TODAY", md, errors, "atm"))
        if compact:
            return left
        top = 18   # recorder 2 + ATM table 8 + today 4 + banner 1 + border 2 (+1)
        dist, dtitle = md_views.render_distribution(md, max(1, body_h - top - 7))
        layout = Layout()
        layout.split_column(Layout(left, size=top), Layout(self.panel(dist, dtitle)))
        return layout

    def update_layout(self) -> None:
        width, height = self.console.size
        compact = height < COMPACT_H
        self.layout["header"].size = 4 if compact else 5
        self.layout["status"].size = 4 if compact else 7
        self.layout["header"].update(self.render_header(compact))
        self.layout["status"].update(self.render_status(compact))
        self.layout["footer"].update(self.render_footer(self.command))
        if width < MIN_W or height < MIN_H:
            body: Any = self.panel(Text(f"Terminal is {width}x{height}; the console needs {MIN_W}x{MIN_H}. "
                                        "Header and status stay live; enlarge the window for panels.", style="yellow"), "SIZE")
        elif self.show_help:
            body = self.render_help()
        elif self.view == 1:
            body = self.render_market()
        elif self.view == 2:
            body = self.render_execution()
        elif self.view == 3:
            body = self.render_risk_view()
        elif self.view == 4:
            body = self.render_logs()
        elif self.view == 6:
            body = self.render_book()
        elif self.view == 7:
            body = self.render_desk()
        elif self.view == 8:
            body = self.chain_view()
        elif self.view == 9:
            body = self.liquidity_view()
        else:
            body = self.render_research()
        self.layout["body"].update(body)

    # ── input ──
    def audit(self, key: str, action: str) -> None:
        self.events.appendleft(f"{datetime.now(IST):%H:%M:%S} '{key}' {action}: DISABLED, read-only console, nothing sent")
        try:
            log_agent(AGENT, "INFO", "operator console: disabled action requested",
                      key=key, action=action, executed=False, read_only=True)
        except Exception:
            pass  # a failed audit write must not take the console down

    def row_count(self) -> int:
        d = self.fetcher.data
        if self.view == 1:
            return len(orders_list(d.get("orders")))
        if self.view == 3:
            return len(positions_map(d.get("positions")))
        if self.view == 5:
            return len(d.get("ranked") or []) if isinstance(d.get("ranked"), list) else 0
        if self.view == 6:
            return len(as_dict(as_dict(d.get("desk")).get("rebalance")).get("legs") or [])
        if self.view == 8:
            return len(as_dict(self.md.data.get("chain")).get("rows") or [])
        return 0

    def ladder_focus(self) -> None:
        """The ladder follows the selected strike and side; None follows the live ATM."""
        rows = as_dict(self.md.data.get("chain")).get("rows") or []
        if self.chain_sel is None or not rows:
            self.md.focus["strike"] = None
            self.md.focus["ladder_key"] = None
        else:
            row = rows[min(self.chain_sel, len(rows) - 1)]
            self.md.focus["strike"] = row["strike"]
            self.md.focus["ladder_key"] = row["ce_key"] if self.side == "CE" else row["pe_key"]
        self.md.focus.update({"side": self.side, "chain": self.chain_index})

    def run_command(self, text: str) -> None:
        """Navigation only. Action words are audited and refused like the disabled keys."""
        words = text.upper().split()
        if not words:
            return
        if words[0] in ACTION_WORDS:
            self.audit(f":{text}", f"command '{words[0]}'")
            return
        chains = self.md.data.get("chains") or []
        if words[0] in {"CHAIN", "LADDER"} and len(words) >= 2:
            target = words[1]
            kind = {"W": "weekly", "WEEKLY": "weekly", "M": "monthly", "MONTHLY": "monthly"}.get(words[2] if len(words) > 2 and words[0] == "CHAIN" else "", "")
            match = [i for i, (set_name, underlying, _) in enumerate(chains)
                     if underlying == target and (not kind or kind in set_name)]
            if not match:
                self.events.appendleft(f"{datetime.now(IST):%H:%M:%S} :{text}: no chain for {target} in today's subscriptions")
                return
            contract = None
            if words[0] == "LADDER" and len(words) >= 4:
                try:
                    strike = float(words[2])
                except ValueError:
                    strike = None
                side = "PE" if words[3].startswith("P") else "CE"
                set_name, _, expiry = chains[match[0]]
                contract = next((s for s in self.md.data.get("subs", [])
                                 if s["set_name"] == set_name and s["underlying"] == target
                                 and s["expiry"] == expiry and s["strike"] == strike
                                 and s["option_type"] == side), None)
                if contract is None:
                    self.events.appendleft(f"{datetime.now(IST):%H:%M:%S} :{text}: strike not subscribed")
                    return
            self.view, self.chain_index, self.chain_sel, self.full_panel = 8, match[0], None, False
            if contract is None:
                self.ladder_focus()
            else:
                self.side = side
                self.md.focus.update({"view": 8, "chain": self.chain_index, "side": self.side,
                                      "strike": strike, "ladder_key": contract["instrument_key"]})
        elif words[0] in {"LIQ", "LIQUIDITY"}:
            self.view, self.full_panel = 9, False
        elif words[0] == "VIEW" and len(words) == 2 and words[1].isdigit() and int(words[1]) in VIEWS:
            self.view, self.selected, self.full_panel = int(words[1]), 0, False
        elif words[0] == "HELP":
            self.show_help = True
        else:
            self.events.appendleft(f"{datetime.now(IST):%H:%M:%S} :{text}: unknown (navigation only: CHAIN, LADDER, LIQ, VIEW, HELP)")

    def handle_key(self, key: str) -> None:
        if self.command is not None:   # typing a ':' line: keys are text, not navigation
            if key == "enter":
                text, self.command = self.command, None
                self.run_command(text)
            elif key == "esc":
                self.command = None
            elif key == "backspace":
                self.command = self.command[:-1]
            elif len(key) == 1 and key.isprintable():
                self.command += key
            return
        if key == ":":
            self.command = ""
        elif self.view in (8, 9) and key in {"[", "]"}:
            count = max(1, len(self.md.data.get("chains") or []))
            self.chain_index = (self.chain_index + (1 if key == "]" else -1)) % count
            self.chain_sel = None
            self.ladder_focus()
        elif self.view == 8 and key in {"j", "down", "k", "up"}:
            rows = self.row_count()
            if rows:
                atm = next((i for i, r in enumerate(as_dict(self.md.data.get("chain")).get("rows") or []) if r["atm"]), 0)
                current = atm if self.chain_sel is None else self.chain_sel
                self.chain_sel = max(0, min(rows - 1, current + (1 if key in {"j", "down"} else -1)))
                self.ladder_focus()
        elif self.view == 8 and key in {"h", "l", "left", "right"}:
            self.side = "CE" if key in {"h", "left"} else "PE"
            self.ladder_focus()
        elif self.view in (8, 9) and key == "enter":
            self.full_panel = not self.full_panel
        elif key == "esc":
            self.full_panel, self.show_help = False, False
        elif key in DISABLED_ACTIONS:
            self.audit(key, DISABLED_ACTIONS[key])
        elif key.isdigit() and int(key) in VIEWS:
            self.view, self.selected, self.show_help, self.full_panel = int(key), 0, False, False
        elif key in {"j", "down"}:
            self.selected = min(self.selected + 1, max(0, self.row_count() - 1))
        elif key in {"k", "up"}:
            self.selected = max(0, self.selected - 1)
        elif key in {"[", "]"}:
            self.symbol_index += 1 if key == "]" else -1
        elif key == "f":
            self.log_filter = (self.log_filter + 1) % len(LOG_FILTERS)
        elif key == "a":
            self.acknowledge_alerts()
        elif key == "?":
            self.show_help = not self.show_help
        elif key == "r" and self._refresh_now is not None:
            self._refresh_now.set()
        elif key == "q":
            if self.engine_mode()[0] == "LIVE" and time.monotonic() - self._quit_armed_at > 3:
                self._quit_armed_at = time.monotonic()
                self.events.appendleft("Engine reports LIVE: press q again within 3 s to close the console (trading continues).")
            else:
                self.running = False

    def stop(self) -> None:
        self.running = False

    # ── loops ──
    async def poll_loop(self) -> None:
        while self.running:
            try:
                await self.fetcher.refresh_once()
            except Exception as exc:  # a poller bug must show up, not freeze the screen
                self.fetcher.errors = {**self.fetcher.errors, "poller": f"{type(exc).__name__}: {exc}"[:120]}
            assert self._refresh_now is not None
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._refresh_now.wait(), timeout=1.0)
            self._refresh_now.clear()

    async def md_poll_loop(self) -> None:
        """Views 8-9: ClickHouse only, on its own thread and cadences, so the engine
        snapshot can never age behind a slow query."""
        while self.running:
            self.md.focus["view"] = self.view
            try:
                await asyncio.to_thread(self.md.refresh_sync)
                chain = as_dict(self.md.data.get("chain"))
                if (self.view == 8 and chain.get("position") == self.chain_index
                        and self.md.focus.get("strike") is not None):
                    self.chain_sel = next((i for i, row in enumerate(chain.get("rows") or [])
                                           if row["strike"] == self.md.focus["strike"]), None)
            except Exception as exc:
                self.md.errors = {**self.md.errors, "md_poller": f"{type(exc).__name__}: {exc}"[:120]}
            await asyncio.sleep(0.25)

    async def keyboard_loop(self, fd: int | None) -> None:
        pending = ""
        pending_at = 0.0
        while self.running:
            if fd is not None and select.select([fd], [], [], 0)[0]:
                keys, pending = split_keys(pending + os.read(fd, 64).decode("utf-8", errors="ignore"))
                pending_at = time.monotonic()
                for key in keys:
                    self.handle_key(key)
            elif pending and time.monotonic() - pending_at >= 0.1:
                self.handle_key("esc")
                if pending == "\x1b[":
                    self.handle_key("[")
                pending = ""
            await asyncio.sleep(0.05)

    async def render_loop(self, live: Live) -> None:
        size = None
        while self.running:
            # A resize leaves the old, wider frame's right-hand part on screen (Live only
            # overwrites what the new frame covers): clear once whenever the size changes.
            if self.console.size != size:
                size = self.console.size
                self.console.clear()
            try:
                self.update_layout()
            except Exception as exc:
                self.layout["body"].update(Panel(Text(f"render error: {exc!r}", style="bold red")))
            live.update(self.layout, refresh=True)
            await asyncio.sleep(1 / RENDER_HZ)

    async def run(self) -> None:
        self._refresh_now = asyncio.Event()
        with contextlib.suppress(NotImplementedError, RuntimeError):
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, self.stop)
        fd = sys.stdin.fileno() if sys.stdin.isatty() else None
        with raw_terminal(fd), Live(self.layout, console=self.console, auto_refresh=False, screen=True) as live:
            await asyncio.gather(self.poll_loop(), self.md_poll_loop(), self.keyboard_loop(fd), self.render_loop(live))


async def _test(mode: str) -> int:
    os.environ["AGENT_TEST_MODE"] = "true"
    dashboard = LiveDashboard(mode=mode)
    await dashboard.fetcher.refresh_once()
    for view in VIEWS:
        dashboard.view = view
        dashboard.update_layout()
    print(json.dumps({"ok": True, "panels": layout_child_names(dashboard.layout)}, separators=(",", ":")))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only terminal operations console for VOID SYSTEMS.")
    parser.add_argument("--mode", default="paper", help="mode you expect; the engine-reported mode is what is displayed")
    parser.add_argument("--view", default=1, type=int)
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        return asyncio.run(_test(args.mode))
    try:
        asyncio.run(LiveDashboard(mode=args.mode, view=args.view).run())
    except KeyboardInterrupt:
        pass
    print("Dashboard closed. Trading continues.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
