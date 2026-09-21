#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, safe_float, safe_int  # noqa: E402
from agents.shared.internal_api_client import InternalAPIClient  # noqa: E402
from agents.shared.telegram_bot import TelegramBot  # noqa: E402
from agents.shared.utils import read_json, write_json  # noqa: E402
from ops.monitoring.pnl_chart_generator import generate_chart  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
IST = ZoneInfo("Asia/Kolkata")
AGENT = "telegram_monitor"
ALERT_CONFIG = ROOT / "runtime/monitoring_alert_thresholds.json"


def money(value: Any) -> str:
    v = safe_float(value)
    sign = "-" if v < 0 else ""
    return f"{sign}₹{abs(v):,.0f}"


def arrow(value: Any) -> str:
    return "▲" if safe_float(value) > 0 else ("▼" if safe_float(value) < 0 else "•")


def bar(pct: Any, width: int = 10) -> str:
    v = max(0.0, min(100.0, safe_float(pct)))
    filled = int(round(v / 100 * width))
    return "█" * filled + "░" * (width - filled)


def now_label() -> str:
    return datetime.now(IST).strftime("%H:%M IST")


def _positions_rows(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        rows = data.get("positions") or data.get("data") or []
        return rows if isinstance(rows, list) else []
    return []


def _read_jsonl_tail(path: Path, limit: int = 500) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 1_000_000))
            lines = fh.read().decode("utf-8", errors="ignore").splitlines()[-limit:]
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


class MonitoringTelegramFormatter:
    @staticmethod
    def pnl(pnl: dict[str, Any]) -> str:
        net = safe_float(pnl.get("pnl_today_net_inr") or pnl.get("net_pnl") or pnl.get("daily_pnl") or pnl.get("pnl"))
        gross = safe_float(pnl.get("pnl_today_gross_inr") or pnl.get("gross_pnl") or net)
        costs = safe_float(pnl.get("pnl_today_costs_inr") or pnl.get("costs"))
        unreal = safe_float(pnl.get("pnl_unrealized_inr") or pnl.get("unrealized_pnl"))
        trades = safe_int(pnl.get("trade_count_today") or pnl.get("trades"))
        wins = safe_int(pnl.get("win_count_today") or pnl.get("wins"))
        losses = safe_int(pnl.get("loss_count_today") or pnl.get("losses"))
        win_rate = (wins / trades * 100.0) if trades else safe_float(pnl.get("win_rate_pct_today"))
        return (
            f"PNL - {now_label()}\n"
            f"Net:    {money(net)} {arrow(net)}\n"
            f"Gross:  {money(gross)}\n"
            f"Costs:  {money(costs)}\n"
            f"Unreal: {money(unreal)}\n"
            "----------------\n"
            f"Trades: {trades} | Win: {win_rate:.0f}%\n"
            f"Best:   {pnl.get('best_trade', '-')}\n"
            f"Worst:  {pnl.get('worst_trade', '-')}"
        )

    @staticmethod
    def positions(positions: Any) -> str:
        rows = sorted(_positions_rows(positions), key=lambda r: abs(safe_float(r.get("pnl") or r.get("pnl_inr"))), reverse=True)[:10]
        lines = [f"POSITIONS - {now_label()}", "INSTRUMENT       SIDE   QTY      PNL"]
        total = 0.0
        if not rows:
            lines.append("No open positions")
        for row in rows:
            inst = str(row.get("instrument") or row.get("symbol") or row.get("instrument_key") or "-")[:15]
            side = str(row.get("side") or row.get("position_side") or "-").upper()[:5]
            qty = safe_int(row.get("qty") or row.get("quantity"))
            pnl = safe_float(row.get("pnl") or row.get("pnl_inr"))
            total += safe_float(row.get("exposure") or row.get("exposure_inr"))
            lines.append(f"{inst:<15} {side:<5} {qty:>5} {money(pnl):>9}")
        lines.append(f"Total exposure: {money(total)}")
        return "```\n" + "\n".join(lines) + "\n```"

    @staticmethod
    def risk(risk: dict[str, Any]) -> str:
        dll = safe_float(risk.get("dll_used_pct"))
        pos = safe_float(risk.get("position_limit_used_pct"))
        margin = safe_float(risk.get("margin_used_pct") or risk.get("margin_utilization"))
        kill = bool(risk.get("kill_switch_active"))
        return (
            f"RISK METRICS - {now_label()}\n"
            f"DLL Used:  {dll:.0f}% {bar(dll)}\n"
            f"Positions: {pos:.0f}% {bar(pos)}\n"
            f"Margin:    {margin:.0f}% {bar(margin)}\n"
            "----------------\n"
            f"VIX: {safe_float(risk.get('vix_level') or risk.get('vix')):.1f}\n"
            f"Regime: {risk.get('regime', '-')}\n"
            f"Kill Switch: {'TRIGGERED' if kill else 'ARMED'}"
        )

    @staticmethod
    def latency(latency: dict[str, Any]) -> str:
        tts = safe_float(latency.get("tick_to_signal_p99_us") or latency.get("feed_to_signal_p95_us"))
        sto = safe_float(latency.get("signal_to_order_p99_us") or latency.get("signal_p95_us"))
        ota = safe_float(latency.get("order_to_ack_p99_us") or latency.get("gateway_p95_us"))
        ttt = safe_float(latency.get("tick_to_trade_p99_us") or latency.get("end_to_end_p95_us"))
        feed = safe_float(latency.get("feed_staleness_ms"))
        return (
            f"LATENCY p99 - {now_label()}\n"
            f"Tick->Signal:  {tts:.0f}us  {'OK' if tts < 50 else 'WARN'}\n"
            f"Signal->Order: {sto:.0f}us  {'OK' if sto < 50 else 'WARN'}\n"
            f"Order->Ack:    {ota:.0f}us  {'OK' if ota < 500 else 'WARN'}\n"
            f"Tick->Trade:   {ttt:.0f}us  {'OK' if ttt < 100 else 'WARN'}\n"
            f"Feed lag:      {feed:.1f}ms {'OK' if feed < 5 else 'WARN'}\n"
            f"Feed: {'CONNECTED' if latency.get('feed_connected', True) else 'DISCONNECTED'}"
        )

    @staticmethod
    def agents() -> str:
        healthy = degraded = failed = 0
        bad: list[str] = []
        now = time.time()
        for path in (ROOT / "void-systems/intelligence/agents/logs").glob("*.jsonl"):
            if path.name in {"agents.jsonl", "alerts.jsonl"}:
                continue
            age = now - path.stat().st_mtime
            rows = _read_jsonl_tail(path, 1)
            level = str(rows[-1].get("level", "")).upper() if rows else ""
            if level in {"ERROR", "CRITICAL"}:
                failed += 1
                bad.append(path.stem)
            elif age > 3600 or level in {"WARN", "WARNING"}:
                degraded += 1
                bad.append(path.stem)
            else:
                healthy += 1
        lines = [f"AGENT STATUS - {now_label()}", f"{healthy} operational | {degraded} degraded | {failed} failed"]
        if bad:
            lines.append("Degraded/failed:")
            lines.extend(f"- {name}" for name in bad[:10])
        return "\n".join(lines)

    @staticmethod
    def strategies() -> str:
        state = read_json(ROOT / "void-systems/intelligence/agents/signals/intraday_state.json", {}) or {}
        lifecycle = read_json(ROOT / "void-systems/intelligence/agents/signals/strategy_lifecycle.json", {}) or {}
        strategies = state.get("strategies") or lifecycle.get("strategies") or {}
        lines = [f"STRATEGIES - {now_label()}"]
        if isinstance(strategies, dict) and strategies:
            for name, row in strategies.items():
                row = row if isinstance(row, dict) else {}
                status = str(row.get("status") or ("ON" if row.get("enabled", False) else "OFF")).upper()
                lines.append(f"{status:<6} {name:<18} {money(row.get('pnl', 0))} {row.get('reason', '')}")
        else:
            lines.append("No strategy state available")
        return "\n".join(lines)

    @staticmethod
    def signals() -> str:
        regime = read_json(ROOT / "void-systems/intelligence/agents/signals/market_regime.json", {}) or {}
        alt = read_json(ROOT / "void-systems/intelligence/agents/signals/alternative_data.json", {}) or {}
        news = read_json(ROOT / "void-systems/intelligence/agents/signals/news_events.json", {}) or {}
        events = news.get("events") if isinstance(news, dict) else []
        if not isinstance(events, list):
            events = []
        lines = [
            f"SIGNALS - {now_label()}",
            f"Regime: {regime.get('regime', regime.get('market_regime', '-'))}",
            f"VIX:    {safe_float(regime.get('vix') or alt.get('vix')):.1f}",
            f"PCR:    {safe_float(alt.get('pcr') or alt.get('pcr_nifty')):.2f}",
            f"FII:    {money(alt.get('fii_net') or alt.get('fii_net_inr_today'))}",
            f"DII:    {money(alt.get('dii_net') or alt.get('dii_net_inr_today'))}",
            "----------------",
        ]
        lines.extend(str(e.get("headline") if isinstance(e, dict) else e)[:80] for e in events[:3])
        return "\n".join(lines)

    @staticmethod
    def health(health: dict[str, Any]) -> str:
        return (
            f"SYSTEM HEALTH - {now_label()}\n"
            f"Mode: {health.get('mode', '-')}\n"
            f"Feed: {health.get('feed_status', health.get('feed_connected', '-'))}\n"
            f"Heartbeat age: {safe_float(health.get('heartbeat_age_seconds')):.1f}s\n"
            f"Messages: {safe_int(health.get('messages'))}\n"
            f"Orders: {safe_int(health.get('orders'))}"
        )


class TelegramMonitor:
    def __init__(self) -> None:
        self.api = InternalAPIClient(timeout=0.75)
        self.bot = TelegramBot()
        self.thresholds = read_json(ALERT_CONFIG, {}) or {"dll": 80.0, "latency": 200.0, "pnl": -3000.0}
        self._alerted: set[str] = set()

    async def close(self) -> None:
        await self.api.close()

    async def command(self, text: str) -> str:
        parts = text.strip().split()
        cmd = parts[0].lstrip("/").lower() if parts else "today"
        if cmd == "pnl":
            return MonitoringTelegramFormatter.pnl(await self.api.get_pnl())
        if cmd == "positions":
            return MonitoringTelegramFormatter.positions(await self.api.get_positions())
        if cmd == "risk":
            return MonitoringTelegramFormatter.risk(await self.api.get_risk_metrics())
        if cmd == "latency":
            return MonitoringTelegramFormatter.latency(self.latest_latency())
        if cmd == "agents":
            return MonitoringTelegramFormatter.agents()
        if cmd == "strategies":
            return MonitoringTelegramFormatter.strategies()
        if cmd == "signals":
            return MonitoringTelegramFormatter.signals()
        if cmd == "health":
            return MonitoringTelegramFormatter.health(await self.api.get_health())
        if cmd == "today":
            return await self.today()
        if cmd == "chart":
            chart = parts[1] if len(parts) > 1 else "pnl"
            period = parts[2] if len(parts) > 2 else "1d"
            mapping = {"pnl": "intraday_pnl", "latency": "intraday_pnl", "vix": "intraday_pnl"}
            path = generate_chart(mapping.get(chart, chart), period)
            return f"Chart generated: {path}"
        if cmd == "alert" and len(parts) >= 3:
            self.thresholds[parts[1]] = safe_float(parts[2])
            write_json(ALERT_CONFIG, self.thresholds)
            return f"Alert threshold updated: {parts[1]}={self.thresholds[parts[1]]}"
        if cmd in {"killswitch", "kill"}:
            return "Read-only monitoring interface: kill switch is not executed from this service."
        return "Commands: /pnl /positions /risk /latency /agents /strategies /signals /health /today /chart {metric} {period} /alert {level} {value}"

    async def today(self) -> str:
        pnl, positions, risk, health = await asyncio.gather(self.api.get_pnl(), self.api.get_positions(), self.api.get_risk_metrics(), self.api.get_health())
        sections = [
            MonitoringTelegramFormatter.pnl(pnl),
            MonitoringTelegramFormatter.risk(risk),
            MonitoringTelegramFormatter.latency(self.latest_latency()),
            MonitoringTelegramFormatter.positions(positions),
            MonitoringTelegramFormatter.health(health),
        ]
        return "\n\n".join(sections)[:4096]

    def latest_latency(self) -> dict[str, Any]:
        for path in [ROOT / "void-systems/core/logs/latency.log", ROOT / "logs/latency.log"]:
            rows = _read_jsonl_tail(path, 10)
            if rows:
                return rows[-1]
        return {}

    async def check_proactive_alerts(self) -> list[str]:
        alerts: list[str] = []
        pnl, risk = await asyncio.gather(self.api.get_pnl(), self.api.get_risk_metrics())
        latency = self.latest_latency()
        dll = safe_float(risk.get("dll_used_pct"))
        if dll >= safe_float(self.thresholds.get("dll", 80)) and "dll" not in self._alerted:
            alerts.append(f"DLL ALERT - {now_label()}\nDLL at {dll:.0f}% - threshold {self.thresholds.get('dll')}%")
            self._alerted.add("dll")
        net = safe_float(pnl.get("pnl_today_net_inr") or pnl.get("daily_pnl") or pnl.get("pnl"))
        if net <= safe_float(self.thresholds.get("pnl", -3000)) and "pnl" not in self._alerted:
            alerts.append(f"PNL ALERT - {now_label()}\nNet PnL {money(net)} breached threshold {money(self.thresholds.get('pnl'))}")
            self._alerted.add("pnl")
        ttt = safe_float(latency.get("tick_to_trade_p99_us") or latency.get("end_to_end_p95_us"))
        if ttt >= safe_float(self.thresholds.get("latency", 200)) and "latency" not in self._alerted:
            alerts.append(f"LATENCY SPIKE - {now_label()}\nTick-to-trade p99 {ttt:.0f}us")
            self._alerted.add("latency")
        for message in alerts:
            await self.bot.send(message, "WARNING")
        return alerts

    async def run_polling_bot(self) -> None:
        try:
            from telegram import Update
            from telegram.ext import Application, CommandHandler, ContextTypes
        except Exception:
            while True:
                await self.check_proactive_alerts()
                await asyncio.sleep(15)

        async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            text = update.message.text if update.message else "/today"
            response = await self.command(text)
            if update.message:
                await update.message.reply_text(response[:4096], parse_mode=None)

        app = Application.builder().token(os.getenv("TELEGRAM_BOT_TOKEN", "")).build()
        for name in ["pnl", "positions", "risk", "latency", "agents", "strategies", "signals", "health", "today", "chart", "alert", "killswitch"]:
            app.add_handler(CommandHandler(name, handler))
        await app.initialize()
        await app.start()
        await app.updater.start_polling()
        log_agent(AGENT, "INFO", "telegram_monitor_started")
        try:
            while True:
                await self.check_proactive_alerts()
                await asyncio.sleep(15)
        finally:
            await app.updater.stop()
            await app.stop()
            await app.shutdown()


async def _test() -> int:
    os.environ["AGENT_TEST_MODE"] = "true"
    monitor = TelegramMonitor()
    try:
        outputs = {cmd: await monitor.command(cmd) for cmd in ["/pnl", "/positions", "/risk", "/latency", "/agents", "/strategies", "/signals", "/health", "/today"]}
        print(json.dumps({"ok": all(isinstance(v, str) and v for v in outputs.values()), "commands": sorted(outputs)}, separators=(",", ":")))
        return 0
    finally:
        await monitor.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Telegram monitoring interface.")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--command", default="")
    args = parser.parse_args()
    if args.test:
        return asyncio.run(_test())
    monitor = TelegramMonitor()
    if args.command:
        async def once() -> int:
            try:
                print(await monitor.command(args.command))
                return 0
            finally:
                await monitor.close()
        return asyncio.run(once())
    try:
        asyncio.run(monitor.run_polling_bot())
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
