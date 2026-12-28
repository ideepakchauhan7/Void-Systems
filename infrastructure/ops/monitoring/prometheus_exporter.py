#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, safe_float, safe_int  # noqa: E402
from agents.shared.internal_api_client import InternalAPIClient  # noqa: E402
from agents.shared.utils import read_json  # noqa: E402


AGENT = "prometheus_exporter"
ROOT = Path(__file__).resolve().parents[3]
LATENCY_PATHS = [ROOT / "logs/latency.log"]
ALERT_PATHS = [ROOT / "intelligence/agents/logs/alerts.jsonl", ROOT / "logs/alerts.log"]
METRIC_DEFS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "pnl_today_gross_inr": ("gauge", "Gross intraday PnL in INR", ()),
    "pnl_today_net_inr": ("gauge", "Net intraday PnL in INR", ()),
    "pnl_today_costs_inr": ("gauge", "Intraday costs in INR", ()),
    "pnl_unrealized_inr": ("gauge", "Unrealized PnL in INR", ()),
    "pnl_week_inr": ("gauge", "Weekly PnL in INR", ()),
    "trades_total_today": ("gauge", "Total trades today", ()),
    "wins_total_today": ("gauge", "Winning trades today", ()),
    "losses_total_today": ("gauge", "Losing trades today", ()),
    "win_rate_pct_today": ("gauge", "Win rate today", ()),
    "fill_rate_pct": ("gauge", "Fill rate by strategy", ("strategy",)),
    "pnl_by_strategy": ("gauge", "PnL by strategy", ("strategy",)),
    "dll_used_pct": ("gauge", "Daily loss limit used percent", ()),
    "dll_limit_inr": ("gauge", "Daily loss limit in INR", ()),
    "position_limit_used_pct": ("gauge", "Position limit used percent", ()),
    "open_positions_count": ("gauge", "Number of currently open positions", ()),
    "gross_exposure_inr": ("gauge", "Gross exposure in INR", ()),
    "margin_used_pct": ("gauge", "Margin used percent", ()),
    "margin_available_inr": ("gauge", "Available margin in INR", ()),
    "drawdown_from_peak_pct": ("gauge", "Drawdown from peak percent", ()),
    "var_95_pct": ("gauge", "VaR 95 percent", ()),
    "var_99_pct": ("gauge", "VaR 99 percent", ()),
    "kill_switch_count_total": ("counter", "Kill switch events", ()),
    "risk_breach_count_total": ("counter", "Risk breach events", ()),
    "tick_to_signal_us_p50": ("gauge", "Tick to signal p50 latency in microseconds", ()),
    "tick_to_signal_us_p95": ("gauge", "Tick to signal p95 latency in microseconds", ()),
    "tick_to_signal_us_p99": ("gauge", "Tick to signal p99 latency in microseconds", ()),
    "tick_to_signal_us_p999": ("gauge", "Tick to signal p99.9 latency in microseconds", ()),
    "feed_to_signal_us_p50": ("gauge", "Feed to signal p50 latency in microseconds", ()),
    "feed_to_signal_us_p95": ("gauge", "Feed to signal p95 latency in microseconds", ()),
    "feed_to_signal_us_p99": ("gauge", "Feed to signal p99 latency in microseconds", ()),
    "signal_stage_us_p50": ("gauge", "Signal calculation p50 latency in microseconds", ()),
    "signal_stage_us_p95": ("gauge", "Signal calculation p95 latency in microseconds", ()),
    "signal_stage_us_p99": ("gauge", "Signal calculation p99 latency in microseconds", ()),
    "risk_stage_us_p50": ("gauge", "Risk check p50 latency in microseconds", ()),
    "risk_stage_us_p95": ("gauge", "Risk check p95 latency in microseconds", ()),
    "risk_stage_us_p99": ("gauge", "Risk check p99 latency in microseconds", ()),
    "gateway_stage_us_p50": ("gauge", "Gateway/order path p50 latency in microseconds", ()),
    "gateway_stage_us_p95": ("gauge", "Gateway/order path p95 latency in microseconds", ()),
    "gateway_stage_us_p99": ("gauge", "Gateway/order path p99 latency in microseconds", ()),
    "fill_stage_us_p50": ("gauge", "Fill path p50 latency in microseconds", ()),
    "fill_stage_us_p95": ("gauge", "Fill path p95 latency in microseconds", ()),
    "fill_stage_us_p99": ("gauge", "Fill path p99 latency in microseconds", ()),
    "end_to_end_us_p50": ("gauge", "End-to-end p50 latency in microseconds", ()),
    "end_to_end_us_p95": ("gauge", "End-to-end p95 latency in microseconds", ()),
    "end_to_end_us_p99": ("gauge", "End-to-end p99 latency in microseconds", ()),
    "signal_to_order_us_p99": ("gauge", "Signal to order p99 latency in microseconds", ()),
    "order_to_ack_us_p99": ("gauge", "Order to ack p99 latency in microseconds", ()),
    "tick_to_trade_us_p99": ("gauge", "Tick to trade p99 latency in microseconds", ()),
    "feed_staleness_ms": ("gauge", "Feed staleness in milliseconds", ()),
    "latency_sample_age_seconds": ("gauge", "Age of latest latency sample in seconds", ()),
    "hft_orders_count": ("gauge", "HFT path orders seen this session", ()),
    "hft_fills_count": ("gauge", "HFT path fills seen this session", ()),
    "hft_cancels_count": ("gauge", "HFT path cancels seen this session", ()),
    "hft_rejects_count": ("gauge", "HFT path rejects seen this session", ()),
    "hft_fill_rate_pct": ("gauge", "HFT path fill rate percent", ()),
    "hft_reject_rate_pct": ("gauge", "HFT path reject rate percent", ()),
    "hft_book_gaps_count": ("gauge", "Market data book gaps seen by HFT path", ()),
    "hft_stale_feed_events_count": ("gauge", "Stale feed events seen by HFT path", ()),
    "trading_paused": ("gauge", "Trading paused flag, one or zero", ()),
    "risk_locked": ("gauge", "Risk locked flag, one or zero", ()),
    "agents_healthy_count": ("gauge", "Healthy agents", ()),
    "agents_degraded_count": ("gauge", "Degraded agents", ()),
    "agents_failed_count": ("gauge", "Failed agents", ()),
    "hermes_calls_total": ("counter", "Hermes learning calls observed since exporter start", ()),
    "hermes_latency_seconds": ("histogram", "Hermes call latency", ()),
    "hermes_timeouts_total": ("counter", "Hermes timeouts observed since exporter start", ()),
    "cache_hit_rate_pct": ("gauge", "Model cache hit rate percent", ()),
    "cache_hits_total": ("counter", "Model cache hits", ()),
    "cache_misses_total": ("counter", "Model cache misses", ()),
    "cpu_usage_pct": ("gauge", "CPU usage percent by core", ("core",)),
    "ram_used_gb": ("gauge", "RAM used in GB", ()),
    "disk_free_gb": ("gauge", "Disk free in GB", ()),
    "gpu_memory_used_gb": ("gauge", "GPU memory used in GB", ()),
    "gpu_memory_total_gb": ("gauge", "GPU memory total in GB", ()),
    "ntp_offset_ms": ("gauge", "NTP offset in milliseconds", ()),
    "heartbeat_age_seconds": ("gauge", "Trading heartbeat age in seconds", ()),
    "vix_level": ("gauge", "India VIX level", ()),
    "fii_net_inr_today": ("gauge", "FII net flow INR today", ()),
    "dii_net_inr_today": ("gauge", "DII net flow INR today", ()),
    "pcr_nifty": ("gauge", "NIFTY put-call ratio", ()),
    "feed_connected": ("gauge", "Feed connected, one or zero", ()),
    "alpha_proposals_pending": ("gauge", "Pending alpha proposals", ()),
    "alphas_in_paper_trade": ("gauge", "Alphas currently in paper trade", ()),
    "strategy_sharpe_30d": ("gauge", "Rolling 30 day strategy Sharpe", ("strategy",)),
    "backtest_count_week": ("gauge", "Backtests this week", ()),
}


def _tail_jsonl(path: Path, limit: int = 500) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 2_000_000))
            lines = fh.read().decode("utf-8", errors="ignore").splitlines()[-limit:]
    except Exception:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
        except Exception:
            continue
    return rows


def _latest_row(paths: list[Path]) -> dict[str, Any]:
    candidates = [p for p in paths if p.exists()]
    if not candidates:
        return {}
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    rows = _tail_jsonl(latest, 20)
    return rows[-1] if rows else {}


def _first(data: dict[str, Any], *keys: str, default: float = 0.0) -> float:
    for key in keys:
        cur: Any = data
        ok = True
        for part in key.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                ok = False
                break
        if ok:
            return safe_float(cur, default)
    return default


def _stage_value(row: dict[str, Any], stage: str, percentile: str, *aliases: str) -> float:
    prefixes = (stage, *aliases)
    for prefix in prefixes:
        value = _first(row, f"{prefix}_{percentile}_us", default=float("nan"))
        if math.isfinite(value):
            return value
    if percentile == "p99":
        return _stage_value(row, stage, "p95", *aliases)
    if percentile == "p95":
        return _stage_value(row, stage, "p50", *aliases)
    return 0.0


def _copy_health_latency(row: dict[str, Any], health: dict[str, Any]) -> dict[str, Any]:
    merged = dict(row)
    latency = health.get("latency") if isinstance(health.get("latency"), dict) else {}
    stage_aliases = {
        "feed_to_signal": ("feed_to_signal", "tick_to_signal"),
        "signal": ("signal", "signal_to_order"),
        "risk": ("risk", "risk_check"),
        "gateway": ("gateway", "order_to_ack"),
        "fill": ("fill",),
        "end_to_end": ("end_to_end", "tick_to_trade"),
    }
    for source, aliases in stage_aliases.items():
        source_row = latency.get(source)
        if not isinstance(source_row, dict):
            continue
        for percentile in ("p50_us", "p95_us", "p99_us"):
            if source_row.get(percentile) is None:
                continue
            for alias in aliases:
                merged.setdefault(f"{alias}_{percentile}", source_row.get(percentile))
    if health.get("order_ack_delay_ms") is not None:
        merged.setdefault("gateway_p99_us", safe_float(health.get("order_ack_delay_ms")) * 1000.0)
        merged.setdefault("order_to_ack_p99_us", safe_float(health.get("order_ack_delay_ms")) * 1000.0)
    return merged


def discover_internal_api_url(default: str = "http://127.0.0.1:8080") -> str:
    configured = os.getenv("INTERNAL_API_URL")
    if configured:
        return configured.rstrip("/")
    for candidate in ("http://127.0.0.1:18081", "http://127.0.0.1:8080", "http://localhost:8080"):
        try:
            with urllib.request.urlopen(candidate + "/internal/health", timeout=0.2) as response:
                if response.status == 200:
                    return candidate
        except Exception:
            continue
    return default.rstrip("/")


class MetricSink:
    def __init__(self, registry: Any | None = None) -> None:
        self.registry = registry
        self.values: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._prom: dict[str, Any] = {}
        self._counter_seen: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        try:
            from prometheus_client import REGISTRY, Counter as PCounter
            from prometheus_client import Gauge, Histogram

            # MFT-080: registry=None (the old unconditional value) tells prometheus_client
            # to register nowhere at all -- start_http_server() serves the global REGISTRY,
            # so every metric built that way was silently absent from /metrics in production
            # (confirmed empirically: only python_gc_*/process_* built-ins were ever served).
            # Default to the real global registry unless a caller explicitly supplies its own
            # (e.g. an isolated registry for a test), which still works exactly as before.
            target_registry = registry if registry is not None else REGISTRY
            for name, (kind, help_text, labels) in METRIC_DEFS.items():
                if kind == "counter":
                    self._prom[name] = PCounter(name, help_text, labels, registry=target_registry)
                elif kind == "histogram":
                    self._prom[name] = Histogram(name, help_text, labels, registry=target_registry)
                else:
                    self._prom[name] = Gauge(name, help_text, labels, registry=target_registry)
        except Exception:
            self._prom = {}

    def set(self, name: str, value: float, **labels: Any) -> None:
        kind = METRIC_DEFS.get(name, ("gauge", "", ()))[0]
        if not math.isfinite(float(value)):
            value = math.nan if kind == "gauge" else 0.0
        label_tuple = tuple(sorted((str(k), str(v)) for k, v in labels.items()))
        self.values[(name, label_tuple)] = float(value)
        metric = self._prom.get(name)
        if metric is None:
            return
        try:
            handle = metric.labels(**labels) if labels else metric
            if kind == "counter":
                seen_key = (name, label_tuple)
                prev = self._counter_seen.get(seen_key, 0.0)
                delta = max(0.0, float(value) - prev)
                if delta:
                    handle.inc(delta)
                self._counter_seen[seen_key] = max(prev, float(value))
            elif kind == "histogram":
                handle.observe(float(value))
            else:
                handle.set(float(value))
        except Exception:
            return

    def render_text(self) -> bytes:
        lines: list[str] = []
        for name, (kind, help_text, labels) in sorted(METRIC_DEFS.items()):
            rows = [(label_tuple, value) for (metric, label_tuple), value in self.values.items() if metric == name]
            if not rows and labels:
                continue
            if not rows:
                rows = [((), 0.0)]
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {kind}")
            for label_tuple, value in rows:
                sample = "NaN" if math.isnan(value) else f"{value:.10g}"
                if label_tuple:
                    label_text = ",".join(f'{k}="{v}"' for k, v in label_tuple)
                    lines.append(f"{name}{{{label_text}}} {sample}")
                else:
                    lines.append(f"{name} {sample}")
        return ("\n".join(lines) + "\n").encode("utf-8")


class PrometheusExporter:
    def __init__(self, api_url: str | None = None) -> None:
        self.api_url = discover_internal_api_url(api_url or "http://127.0.0.1:8080")
        self.api = InternalAPIClient(base_url=self.api_url, timeout=0.5)
        self.sink = MetricSink()
        self._hermes_cursor: tuple[int, int, int] | None = None
        self._hermes_calls = 0
        self._hermes_timeouts = 0

    async def close(self) -> None:
        await self.api.close()

    async def collect_and_export(self, once: bool = False, interval: float = 15.0) -> None:
        while True:
            try:
                await asyncio.gather(
                    self._collect_trading(),
                    self._collect_risk(),
                    self._collect_latency(),
                    self._collect_agents(),
                    self._collect_system(),
                    self._collect_market(),
                    self._collect_research(),
                )
                log_agent(AGENT, "DEBUG", "metrics_collected", count=len(self.sink.values))
            except Exception as exc:
                log_agent(AGENT, "ERROR", "prometheus_collection_failed", error=str(exc))
            if once:
                return
            await asyncio.sleep(interval)

    async def _collect_trading(self) -> None:
        pnl, positions = await asyncio.gather(self.api.get_pnl(), self.api.get_positions(), return_exceptions=True)
        pnl = pnl if isinstance(pnl, dict) else {}
        positions = positions if isinstance(positions, dict) else {}
        rows = positions.get("positions")
        self.sink.set("open_positions_count", float(len(rows)) if isinstance(rows, (dict, list)) else math.nan)
        net = _first(pnl, "pnl_today_net_inr", "net_pnl", default=math.nan)
        gross = _first(pnl, "pnl_today_gross_inr", "gross_pnl", default=math.nan)
        costs = _first(pnl, "pnl_today_costs_inr", "costs", "total_costs", default=math.nan)
        trades = _first(pnl, "trade_count_today", default=math.nan)
        wins = _first(pnl, "win_count_today", default=math.nan)
        losses = _first(pnl, "loss_count_today", default=math.nan)
        self.sink.set("pnl_today_net_inr", net)
        self.sink.set("pnl_today_gross_inr", gross)
        self.sink.set("pnl_today_costs_inr", costs)
        unrealized = _first(pnl, "unrealized_pnl_paise", default=math.nan) / 100
        weekly = _first(pnl, "weekly_pnl_paise", default=math.nan) / 100
        self.sink.set("pnl_unrealized_inr", _first(pnl, "pnl_unrealized_inr", "unrealized_pnl", default=unrealized))
        self.sink.set("pnl_week_inr", _first(pnl, "pnl_week_inr", "weekly_pnl", default=weekly))
        self.sink.set("trades_total_today", trades)
        self.sink.set("wins_total_today", wins)
        self.sink.set("losses_total_today", losses)
        self.sink.set("win_rate_pct_today", _first(pnl, "win_rate_pct_today", default=(wins / trades * 100.0 if trades > 0 else math.nan)))
        by_strategy = pnl.get("by_strategy") if isinstance(pnl.get("by_strategy"), dict) else {}
        for strategy, row in by_strategy.items():
            row = row if isinstance(row, dict) else {"pnl": row}
            self.sink.set("pnl_by_strategy", safe_float(row.get("pnl") or row.get("net_pnl")), strategy=strategy)
            self.sink.set("fill_rate_pct", safe_float(row.get("fill_rate_pct")), strategy=strategy)

    async def _collect_risk(self) -> None:
        risk = await self.api.get_risk_metrics()
        risk = risk if isinstance(risk, dict) else {}
        self.sink.set("dll_used_pct", _first(risk, "dll_used_pct", "daily_loss_used_pct"))
        self.sink.set("dll_limit_inr", _first(risk, "daily_loss_limit_paise", default=math.nan) / 100)
        self.sink.set("position_limit_used_pct", _first(risk, "position_limit_used_pct", "position_used_pct"))
        self.sink.set("gross_exposure_inr", _first(risk, "gross_exposure_paise", default=math.nan) / 100)
        self.sink.set("margin_used_pct", _first(risk, "margin_used_pct", "margin_utilization"))
        self.sink.set("margin_available_inr", _first(risk, "margin_available_inr", "available_margin"))
        self.sink.set("drawdown_from_peak_pct", _first(risk, "drawdown_from_peak_pct", "drawdown_pct"))
        self.sink.set("hft_orders_count", _first(risk, "orders", "total_orders"))
        self.sink.set("hft_fills_count", _first(risk, "fills", "total_fills"))
        self.sink.set("hft_cancels_count", _first(risk, "cancels", "cancelled", "canceled"))
        self.sink.set("hft_rejects_count", _first(risk, "rejects", "rejections", "rejected"))
        self.sink.set("hft_fill_rate_pct", _first(risk, "fill_rate_pct", "fill_rate"))
        self.sink.set("hft_reject_rate_pct", _first(risk, "reject_rate_pct", "reject_rate", "rejection_rate"))
        self.sink.set("hft_book_gaps_count", _first(risk, "book_gaps", "market_data_gaps"))
        self.sink.set("hft_stale_feed_events_count", _first(risk, "stale_feed_events"))
        self.sink.set("trading_paused", 1.0 if risk.get("paused") else 0.0)
        self.sink.set("risk_locked", 1.0 if risk.get("risk_locked") or risk.get("kill_switch_active") else 0.0)
        var_report = read_json(ROOT / f"intelligence/agents/reports/var_{time.strftime('%Y%m%d')}.json", {}) or {}
        self.sink.set("var_95_pct", _first(var_report, "var_95_pct", "historical_var_95_pct"))
        self.sink.set("var_99_pct", _first(var_report, "var_99_pct", "historical_var_99_pct"))
        alerts = []
        for path in ALERT_PATHS:
            alerts.extend(_tail_jsonl(path, 5000))
        self.sink.set("kill_switch_count_total", float(sum(1 for r in alerts if "kill" in str(r).lower())))
        self.sink.set("risk_breach_count_total", float(sum(1 for r in alerts if "breach" in str(r).lower() or "dll" in str(r).lower())))

    async def _collect_latency(self) -> None:
        row = _latest_row(LATENCY_PATHS)
        try:
            health = await self.api.get_health()
            health = health if isinstance(health, dict) else {}
        except Exception:
            health = {}
        row = _copy_health_latency(row, health)
        source_mtime = max((p.stat().st_mtime for p in LATENCY_PATHS if p.exists()), default=0.0)
        self.sink.set("latency_sample_age_seconds", max(0.0, time.time() - source_mtime) if source_mtime else 0.0)

        feed_p50 = _stage_value(row, "feed_to_signal", "p50", "tick_to_signal")
        feed_p95 = _stage_value(row, "feed_to_signal", "p95", "tick_to_signal")
        feed_p99 = _stage_value(row, "feed_to_signal", "p99", "tick_to_signal")
        signal_p50 = _stage_value(row, "signal", "p50", "signal_to_order")
        signal_p95 = _stage_value(row, "signal", "p95", "signal_to_order")
        signal_p99 = _stage_value(row, "signal", "p99", "signal_to_order")
        risk_p50 = _stage_value(row, "risk", "p50", "risk_check")
        risk_p95 = _stage_value(row, "risk", "p95", "risk_check")
        risk_p99 = _stage_value(row, "risk", "p99", "risk_check")
        gateway_p50 = _stage_value(row, "gateway", "p50", "order_to_ack", "order_to_exchange")
        gateway_p95 = _stage_value(row, "gateway", "p95", "order_to_ack", "order_to_exchange")
        gateway_p99 = _stage_value(row, "gateway", "p99", "order_to_ack", "order_to_exchange")
        fill_p50 = _stage_value(row, "fill", "p50", "fill_ack")
        fill_p95 = _stage_value(row, "fill", "p95", "fill_ack")
        fill_p99 = _stage_value(row, "fill", "p99", "fill_ack")
        e2e_p50 = _stage_value(row, "end_to_end", "p50", "tick_to_trade")
        e2e_p95 = _stage_value(row, "end_to_end", "p95", "tick_to_trade")
        e2e_p99 = _stage_value(row, "end_to_end", "p99", "tick_to_trade")

        self.sink.set("tick_to_signal_us_p50", feed_p50)
        self.sink.set("tick_to_signal_us_p95", feed_p95)
        self.sink.set("tick_to_signal_us_p99", feed_p99)
        self.sink.set("tick_to_signal_us_p999", _first(row, "tick_to_signal_p999_us", "feed_to_signal_p999_us", "p999", default=feed_p99))
        self.sink.set("feed_to_signal_us_p50", feed_p50)
        self.sink.set("feed_to_signal_us_p95", feed_p95)
        self.sink.set("feed_to_signal_us_p99", feed_p99)
        self.sink.set("signal_stage_us_p50", signal_p50)
        self.sink.set("signal_stage_us_p95", signal_p95)
        self.sink.set("signal_stage_us_p99", signal_p99)
        self.sink.set("risk_stage_us_p50", risk_p50)
        self.sink.set("risk_stage_us_p95", risk_p95)
        self.sink.set("risk_stage_us_p99", risk_p99)
        self.sink.set("gateway_stage_us_p50", gateway_p50)
        self.sink.set("gateway_stage_us_p95", gateway_p95)
        self.sink.set("gateway_stage_us_p99", gateway_p99)
        self.sink.set("fill_stage_us_p50", fill_p50)
        self.sink.set("fill_stage_us_p95", fill_p95)
        self.sink.set("fill_stage_us_p99", fill_p99)
        self.sink.set("end_to_end_us_p50", e2e_p50)
        self.sink.set("end_to_end_us_p95", e2e_p95)
        self.sink.set("end_to_end_us_p99", e2e_p99)
        self.sink.set("signal_to_order_us_p99", signal_p99)
        self.sink.set("order_to_ack_us_p99", gateway_p99)
        self.sink.set("tick_to_trade_us_p99", e2e_p99)

        staleness = _first(row, "feed_staleness_ms", default=float("nan"))
        last_tick_ns = _first(health, "last_tick_timestamp", default=0.0)
        if not math.isfinite(staleness) and last_tick_ns > 100_000_000_000_000_000:
            staleness = max(0.0, (time.time_ns() - last_tick_ns) / 1_000_000.0)
        self.sink.set("feed_staleness_ms", staleness if math.isfinite(staleness) else 0.0)
        self.sink.set("feed_connected", 1.0 if health.get("ok") and safe_int(health.get("tick_count_per_minute")) > 0 else 0.0)
        self.sink.set("trading_paused", 1.0 if health.get("paused") else self.sink.values.get(("trading_paused", ()), 0.0))
        self.sink.set("risk_locked", 1.0 if health.get("risk_locked") else self.sink.values.get(("risk_locked", ()), 0.0))

    async def _collect_agents(self) -> None:
        now = time.time()
        healthy = degraded = failed = 0
        for path in (ROOT / "intelligence/agents/logs").glob("*.jsonl"):
            if path.name in {"agents.jsonl", "alerts.jsonl"}:
                continue
            age = now - path.stat().st_mtime
            rows = _tail_jsonl(path, 1)
            level = str(rows[-1].get("level", "")).upper() if rows else ""
            if "ERROR" in level or "CRITICAL" in level:
                failed += 1
            elif age > 3600 or "WARN" in level:
                degraded += 1
            else:
                healthy += 1
        self.sink.set("agents_healthy_count", healthy)
        self.sink.set("agents_degraded_count", degraded)
        self.sink.set("agents_failed_count", failed)
        orchestrator_path = ROOT / "intelligence/agents/logs/orchestrator.jsonl"
        try:
            with orchestrator_path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                cursor = self._hermes_cursor
                stream.seek(cursor[2] if cursor and cursor[:2] == (stat.st_dev, stat.st_ino)
                            and stat.st_size >= cursor[2] else stat.st_size if cursor is None else 0)
                while line := stream.readline():
                    if not line.endswith(b"\n"):
                        stream.seek(-len(line), 1)  # retry an unfinished JSONL row next poll
                        break
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict) and "hermes" in str(row.get("message", "")).lower():
                        self._hermes_calls += 1
                        self._hermes_timeouts += 1 if "timeout" in str(row).lower() else 0
                        latency = safe_float(row.get("duration_s") or row.get("latency_s"))
                        if latency > 0:
                            self.sink.set("hermes_latency_seconds", latency)
                self._hermes_cursor = (stat.st_dev, stat.st_ino, stream.tell())
        except FileNotFoundError:
            pass
        self.sink.set("hermes_calls_total", float(self._hermes_calls))
        self.sink.set("hermes_timeouts_total", float(self._hermes_timeouts))
        cache_rows = _tail_jsonl(ROOT / "intelligence/agents/logs/cache_stats.jsonl", 1)
        cache = cache_rows[-1] if cache_rows else {}
        self.sink.set("cache_hit_rate_pct", _first(cache, "hit_rate_pct", "hit_rate"))
        self.sink.set("cache_hits_total", _first(cache, "hits"))
        self.sink.set("cache_misses_total", _first(cache, "misses"))

    async def _collect_system(self) -> None:
        try:
            import psutil

            for i, pct in enumerate(psutil.cpu_percent(percpu=True)):
                self.sink.set("cpu_usage_pct", float(pct), core=str(i))
            self.sink.set("ram_used_gb", psutil.virtual_memory().used / 1e9)
            self.sink.set("disk_free_gb", psutil.disk_usage(str(ROOT)).free / 1e9)
        except Exception:
            pass
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                used, total = [safe_float(x.strip()) / 1024.0 for x in result.stdout.strip().splitlines()[0].split(",")[:2]]
                self.sink.set("gpu_memory_used_gb", used)
                self.sink.set("gpu_memory_total_gb", total)
        except Exception:
            self.sink.set("gpu_memory_used_gb", 0)
            self.sink.set("gpu_memory_total_gb", 0)
        health = await self.api.get_health()
        heartbeat_ns = _first(health if isinstance(health, dict) else {}, "last_tick_timestamp", "heartbeat_ns")
        self.sink.set("heartbeat_age_seconds", max(0.0, (time.time_ns() - heartbeat_ns) / 1e9) if heartbeat_ns else 0.0)
        self.sink.set("ntp_offset_ms", _first(health if isinstance(health, dict) else {}, "ntp_offset_ms"))

    async def _collect_market(self) -> None:
        regime = read_json(ROOT / "intelligence/agents/signals/market_regime.json", {}) or {}
        alt = read_json(ROOT / "intelligence/agents/signals/alternative_data.json", {}) or {}
        broker = read_json(ROOT / "intelligence/agents/signals/broker_health.json", {}) or {}
        self.sink.set("vix_level", _first(regime, "vix", "vix_level", default=_first(alt, "vix", "vix_level")))
        self.sink.set("fii_net_inr_today", _first(alt, "fii_net_inr_today", "fii_net"))
        self.sink.set("dii_net_inr_today", _first(alt, "dii_net_inr_today", "dii_net"))
        self.sink.set("pcr_nifty", _first(alt, "pcr_nifty", "pcr"))
        connected = broker.get("feed_connected")
        if connected is not None:
            self.sink.set("feed_connected", 1.0 if connected is True or str(connected).lower() == "true" else 0.0)

    async def _collect_research(self) -> None:
        proposals = list((ROOT / "intelligence/agents/proposals").glob("*.json")) if (ROOT / "intelligence/agents/proposals").exists() else []
        self.sink.set("alpha_proposals_pending", float(len(proposals)))
        scope = read_json(ROOT / "intelligence/agents/signals/paper_strategy_scope.json", {}) or {}
        scope_count = scope.get("instrument_count")
        if scope_count is None and isinstance(scope.get("instrument_keys"), list):
            scope_count = len(scope["instrument_keys"])
        self.sink.set("alphas_in_paper_trade", safe_float(scope_count))
        for path in (ROOT / "intelligence/agents/reports").glob("daily_*.json"):
            report = read_json(path, {}) or {}
            by_strategy = report.get("strategy_metrics") if isinstance(report.get("strategy_metrics"), dict) else {}
            for strategy, metrics in by_strategy.items():
                self.sink.set("strategy_sharpe_30d", safe_float((metrics or {}).get("sharpe_30d")), strategy=strategy)
        week_ago = time.time() - 7 * 86400
        backtests = [p for p in (ROOT / "research/data/analytics").glob("backtest_*.json") if p.stat().st_mtime >= week_ago]
        self.sink.set("backtest_count_week", float(len(backtests)))


class FallbackHandler(BaseHTTPRequestHandler):
    exporter: PrometheusExporter | None = None

    def do_GET(self) -> None:  # noqa: N802
        if self.path in {"/-/healthy", "/healthz"}:
            body = b"ok\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path not in {"/", "/metrics"}:
            self.send_response(404)
            self.end_headers()
            return
        body = self.exporter.sink.render_text() if self.exporter else b""
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: Any) -> None:
        return


async def _collector_task(exporter: PrometheusExporter, interval: float) -> None:
    await exporter.collect_and_export(once=False, interval=interval)


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only VOID SYSTEMS Prometheus exporter.")
    parser.add_argument("--port", type=int, default=safe_int(os.getenv("VOID_SYSTEMS_EXPORTER_PORT"), 9090))
    parser.add_argument("--interval", type=float, default=15.0)
    parser.add_argument("--api-url", default=None)
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    exporter = PrometheusExporter(api_url=args.api_url)
    asyncio.run(exporter.collect_and_export(once=True, interval=args.interval))
    if args.test or args.run_once:
        print(json.dumps({"ok": True, "metrics": len(exporter.sink.values), "sample": sorted({k[0] for k in exporter.sink.values})[:12]}, separators=(",", ":")))
        return 0
    try:
        from prometheus_client import start_http_server

        start_http_server(args.port)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        log_agent(AGENT, "INFO", "prometheus_exporter_started", port=args.port, backend="prometheus_client")
        loop.run_until_complete(_collector_task(exporter, args.interval))
    except ImportError:
        FallbackHandler.exporter = exporter
        server = ThreadingHTTPServer(("0.0.0.0", args.port), FallbackHandler)
        loop = asyncio.new_event_loop()
        import threading

        threading.Thread(target=lambda: loop.run_until_complete(_collector_task(exporter, args.interval)), daemon=True).start()
        log_agent(AGENT, "INFO", "prometheus_exporter_started", port=args.port, backend="fallback_http")
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
