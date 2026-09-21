#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import api_snapshot, log_agent, read_json, read_jsonl, safe_float  # noqa: E402


AGENT = "prometheus_metrics"
METRICS: dict[str, float] = {}


def set_metric(name: str, value: float) -> None:
    METRICS[name] = value


def _latest_latency() -> dict[str, float]:
    rows = read_jsonl("logs/latency.log", limit=500)
    out: dict[str, float] = {}
    for row in rows:
        metric = str(row.get("metric") or row.get("name") or "")
        if metric:
            out[f"{metric}_p99"] = safe_float(row.get("p99") or row.get("p99_us") or row.get("p99_ms"))
    return out


async def collect_metrics() -> dict[str, Any]:
    snapshot = await api_snapshot()
    health = snapshot.get("health", {})
    pnl = snapshot.get("pnl", {})
    risk = snapshot.get("risk", {})
    positions = snapshot.get("positions", {})
    position_rows = positions.get("positions", positions if isinstance(positions, list) else [])
    if not isinstance(position_rows, list):
        position_rows = []
    latency = health.get("latency", {}) if isinstance(health, dict) else {}
    set_metric("pnl_today_inr", safe_float(pnl.get("daily_pnl") or pnl.get("pnl") or pnl.get("realized_pnl")))
    set_metric("positions_count", float(len(position_rows)))
    set_metric("dll_used_pct", safe_float(risk.get("dll_used_pct")))
    set_metric("margin_used_pct", safe_float(risk.get("margin_used_pct") or risk.get("margin_utilization")))
    set_metric("tick_to_signal_us_p99", safe_float((latency.get("feed_to_signal") or {}).get("p99_us")))
    # MFT-074: order_ack_delay_ms removed from health as a static 0 literal.
    # Derive from measured gateway stage latency if present, or explicit field.
    order_ack_ms = None
    if health.get("order_ack_delay_ms") is not None:
        order_ack_ms = safe_float(health.get("order_ack_delay_ms"))
    elif isinstance(latency.get("gateway"), dict) and latency["gateway"].get("p99_us") is not None:
        order_ack_ms = safe_float(latency["gateway"]["p99_us"]) / 1000.0
    if order_ack_ms is not None:
        set_metric("order_ack_ms_p99", order_ack_ms)
    last_tick = safe_float(health.get("last_tick_timestamp"))
    now_ns = time.time_ns()
    staleness_ms = max(0.0, (now_ns - last_tick) / 1_000_000.0) if last_tick else 0.0
    set_metric("feed_staleness_ms", staleness_ms)
    set_metric("kill_switch_count", float(len([r for r in read_jsonl("void-systems/intelligence/agents/logs/kill_events.jsonl", limit=1000)])))
    set_metric("risk_breach_count", float(len([r for r in read_jsonl("logs/risk.log", limit=10000) if "breach" in str(r).lower() or r.get("event") == "order_rejected"])))
    var_report = read_json(f"void-systems/intelligence/agents/reports/var_{time.strftime('%Y%m%d')}.json", {})
    set_metric("var_99_pct", safe_float(var_report.get("historical_var_99_pct") or var_report.get("var_99_pct")))
    hermes_rows = read_jsonl("void-systems/intelligence/agents/logs/orchestrator.jsonl", limit=2000)
    set_metric("hermes_calls_total", float(len([r for r in hermes_rows if "hermes" in str(r.get("message", "")).lower()])))
    set_metric("hermes_latency_s", 0.0)
    cache = read_jsonl("void-systems/intelligence/agents/logs/cache_stats.jsonl", limit=1)
    set_metric("cache_hit_rate", safe_float(cache[-1].get("hit_rate")) if cache else 0.0)
    for key, value in _latest_latency().items():
        set_metric(key, value)
    log_agent(AGENT, "DEBUG", "metrics_collected", count=len(METRICS))
    return dict(METRICS)


def render_prometheus() -> bytes:
    lines = []
    for name, value in sorted(METRICS.items()):
        safe_name = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name)
        lines.append(f"# TYPE {safe_name} gauge")
        lines.append(f"{safe_name} {float(value):.10g}")
    return ("\n".join(lines) + "\n").encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path not in {"/", "/metrics"}:
            self.send_response(404)
            self.end_headers()
            return
        body = render_prometheus()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: Any) -> None:
        return


async def loop_collect(interval: int) -> None:
    while True:
        await collect_metrics()
        await asyncio.sleep(interval)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.getenv("VOID_SYSTEMS_PROMETHEUS_EXPORTER_PORT", "9091")))
    parser.add_argument("--interval", type=int, default=15)
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    asyncio.run(collect_metrics())
    if args.test or args.run_once:
        print(json.dumps({"ok": True, "metrics": len(METRICS)}))
        return 0
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    loop = asyncio.new_event_loop()
    import threading

    threading.Thread(target=lambda: loop.run_until_complete(loop_collect(args.interval)), daemon=True).start()
    log_agent(AGENT, "INFO", "prometheus_exporter_started", port=args.port)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
