#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, safe_float  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
IST = ZoneInfo("Asia/Kolkata")
AGENT = "pnl_chart_generator"


def _jsonl(path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    if limit:
        lines = lines[-limit:]
    out = []
    for line in lines:
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
        except Exception:
            continue
    return out


def _ts(row: dict[str, Any], fallback_idx: int = 0) -> datetime:
    for key in ("ts_ist", "timestamp", "created_at"):
        if row.get(key):
            try:
                return datetime.fromisoformat(str(row[key]).replace("Z", "+00:00")).astimezone(IST)
            except Exception:
                pass
    ns = safe_float(row.get("ts_ns"))
    if ns > 1e15:
        return datetime.fromtimestamp(ns / 1e9, IST)
    return datetime.now(IST) - timedelta(minutes=max(0, fallback_idx))


def _load_intraday_points(date: str) -> tuple[list[datetime], list[float]]:
    paths = [ROOT / "logs/trades.log", ROOT / f"void-systems/research/data/analytics/session_tests/{date}/latency_realtime.jsonl"]
    points: list[tuple[datetime, float]] = []
    running = 0.0
    for row in _jsonl(paths[0], 100_000):
        msg = str(row.get("event") or row.get("message") or "").lower()
        if "pnl" in row:
            running = safe_float(row.get("pnl"), running)
        elif "fill" in msg:
            running += safe_float(row.get("pnl_paise")) / 100.0
        points.append((_ts(row, len(points)), running))
    if not points:
        report = ROOT / f"void-systems/intelligence/agents/reports/daily_{date}.json"
        try:
            data = json.loads(report.read_text())
        except Exception:
            data = {}
        pnl = safe_float(data.get("net_pnl") or data.get("pnl_today_net_inr") or data.get("pnl"))
        now = datetime.now(IST)
        points = [(now - timedelta(hours=6), 0.0), (now, pnl)]
    points.sort(key=lambda x: x[0])
    return [p[0] for p in points], [p[1] for p in points]


def _load_strategy_pnl(date: str) -> dict[str, float]:
    for path in [ROOT / f"void-systems/intelligence/agents/reports/daily_{date}.json", ROOT / f"void-systems/research/data/analytics/eod/eod_{date}.json"]:
        try:
            data = json.loads(path.read_text())
        except Exception:
            continue
        by_strategy = data.get("by_strategy") or data.get("strategy_pnl") or data.get("strategy_metrics") or {}
        if isinstance(by_strategy, dict) and by_strategy:
            return {str(k): safe_float(v.get("pnl") if isinstance(v, dict) else v) for k, v in by_strategy.items()}
    return {"market_making": 0.0, "stat_arb": 0.0, "momentum": 0.0}


def _plot_base(title: str, output: Path) -> Any:
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/void-systems-mpl")
    import matplotlib.pyplot as plt

    output.parent.mkdir(parents=True, exist_ok=True)
    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(11, 5.8), dpi=150)
    fig.patch.set_facecolor("#020617")
    ax.set_facecolor("#07111f")
    ax.set_title(title, loc="left", fontsize=14, fontweight="bold")
    ax.grid(True, color="#334155", alpha=0.28)
    ax.text(0.99, 0.02, "VOID SYSTEMS", transform=ax.transAxes, ha="right", va="bottom", color="#64748b", fontsize=8)
    return fig, ax


def generate_chart(chart_type: str = "intraday_pnl", period: str = "1d", date: str | None = None, output_dir: str | Path = "void-systems/research/data/analytics/charts") -> Path:
    date = date or datetime.now(IST).strftime("%Y%m%d")
    output = ROOT / output_dir / f"{chart_type}_{period}_{date}.png"
    fig, ax = _plot_base(f"{chart_type.replace('_', ' ').title()} - {date}", output)
    try:
        if chart_type == "strategy_pnl":
            data = _load_strategy_pnl(date)
            names = list(data)
            values = [data[k] for k in names]
            colors = ["#22c55e" if v >= 0 else "#ef4444" for v in values]
            ax.bar(names, values, color=colors)
            ax.set_ylabel("INR")
            ax.tick_params(axis="x", rotation=25)
        elif chart_type == "drawdown":
            xs, ys = _load_intraday_points(date)
            peak = -math.inf
            drawdown = []
            for y in ys:
                peak = max(peak, y)
                drawdown.append(0.0 if peak <= 0 else (y - peak) / peak * 100.0)
            ax.fill_between(xs, drawdown, 0, color="#ef4444", alpha=0.32)
            ax.plot(xs, drawdown, color="#fb7185")
            ax.set_ylabel("Drawdown %")
        elif chart_type == "equity_curve":
            reports = sorted((ROOT / "void-systems/intelligence/agents/reports").glob("daily_*.json"))
            xs, ys, total = [], [], 0.0
            for report in reports:
                try:
                    data = json.loads(report.read_text())
                except Exception:
                    continue
                total += safe_float(data.get("net_pnl") or data.get("pnl_today_net_inr") or data.get("pnl"))
                xs.append(report.stem.replace("daily_", ""))
                ys.append(total)
            ax.plot(xs or [date], ys or [0.0], color="#38bdf8", linewidth=2)
            ax.set_ylabel("Cumulative INR")
            ax.tick_params(axis="x", rotation=35)
        elif chart_type == "sharpe_rolling":
            strategy = _load_strategy_pnl(date)
            names = list(strategy)
            values = [0.0 for _ in names]
            ax.bar(names, values, color="#a78bfa")
            ax.set_ylabel("Sharpe")
        else:
            xs, ys = _load_intraday_points(date)
            ax.plot(xs, ys, color="#22c55e" if (ys[-1] if ys else 0) >= 0 else "#ef4444", linewidth=2)
            ax.fill_between(xs, ys, 0, color="#22c55e", alpha=0.18)
            ax.set_ylabel("INR")
        fig.tight_layout()
        fig.savefig(output)
        log_agent(AGENT, "INFO", "chart_generated", chart_type=chart_type, output=str(output))
        return output
    finally:
        import matplotlib.pyplot as plt

        plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate VOID SYSTEMS PnL/research charts.")
    parser.add_argument("--chart", default="intraday_pnl", choices=["intraday_pnl", "strategy_pnl", "equity_curve", "drawdown", "sharpe_rolling"])
    parser.add_argument("--period", default="1d")
    parser.add_argument("--date", default=None)
    parser.add_argument("--output-dir", default="void-systems/research/data/analytics/charts")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    path = generate_chart(args.chart, args.period, args.date, args.output_dir)
    print(json.dumps({"ok": path.exists(), "path": str(path)}, separators=(",", ":")))
    return 0 if path.exists() else 1


if __name__ == "__main__":
    raise SystemExit(main())
