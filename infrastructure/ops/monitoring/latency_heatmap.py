#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, safe_float  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
IST = ZoneInfo("Asia/Kolkata")
AGENT = "latency_heatmap"
PCTS = ["p50", "p75", "p95", "p99", "p999"]


def _read_latency_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
        except Exception:
            continue
    return rows


def _row_time(row: dict[str, Any], fallback: int) -> datetime:
    if row.get("ts_ist"):
        try:
            return datetime.fromisoformat(str(row["ts_ist"])).astimezone(IST)
        except Exception:
            pass
    ns = safe_float(row.get("ts_ns"))
    if ns > 1e15:
        return datetime.fromtimestamp(ns / 1e9, IST)
    now = datetime.now(IST)
    return now.replace(hour=9, minute=15, second=0, microsecond=0) if fallback == 0 else now


def _latency_value(row: dict[str, Any], pct: str) -> float:
    keys = [
        f"tick_to_trade_{pct}_us",
        f"end_to_end_{pct}_us",
        f"feed_to_signal_{pct}_us",
        pct,
        f"{pct}_us",
    ]
    if pct == "p999":
        keys += ["p99_9", "p99.9", "p999_us"]
    for key in keys:
        if key in row:
            return safe_float(row.get(key))
    if pct == "p75":
        return max(_latency_value(row, "p50"), (_latency_value(row, "p95") + _latency_value(row, "p50")) / 2.0)
    if pct == "p99":
        return max(_latency_value(row, "p95"), safe_float(row.get("end_to_end_p95_us")))
    if pct == "p999":
        return _latency_value(row, "p99")
    return 0.0


def generate_heatmap(date: str | None = None, input_path: str | Path | None = None, output_dir: str | Path = "void-systems/research/data/analytics") -> Path:
    date = date or datetime.now(IST).strftime("%Y%m%d")
    latency_path = Path(input_path) if input_path else ROOT / "logs/latency.log"
    rows = _read_latency_rows(latency_path)
    buckets: dict[str, list[dict[str, float]]] = defaultdict(list)
    for i, row in enumerate(rows):
        ts = _row_time(row, i)
        key = ts.strftime("%H:%M")
        buckets[key].append({pct: _latency_value(row, pct) for pct in PCTS})
    times = sorted(buckets)
    if not times:
        times = ["09:15"]
        matrix = [[0.0] for _ in PCTS]
    else:
        matrix = []
        for pct in PCTS:
            matrix.append([
                sum(item[pct] for item in buckets[t]) / max(1, len(buckets[t]))
                for t in times
            ])
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/void-systems-mpl")
    import matplotlib.pyplot as plt
    import seaborn as sns

    out = ROOT / output_dir / f"latency_heatmap_{date}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(14, 5.4), dpi=150)
    fig.patch.set_facecolor("#020617")
    sns.heatmap(matrix, ax=ax, cmap="RdYlGn_r", yticklabels=PCTS, xticklabels=max(1, len(times) // 16), cbar_kws={"label": "microseconds"})
    ax.set_title(f"Latency Heatmap {date}", loc="left", fontsize=14, fontweight="bold")
    ax.set_xlabel("IST minute bucket")
    ax.set_ylabel("Percentile")
    if len(times) > 1:
        ax.set_xticks(range(0, len(times), max(1, len(times) // 12)))
        ax.set_xticklabels([times[i] for i in range(0, len(times), max(1, len(times) // 12))], rotation=35)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)
    spikes = []
    baseline = matrix[PCTS.index("p99")][0] if matrix and matrix[PCTS.index("p99")] else 0
    if baseline:
        for idx, value in enumerate(matrix[PCTS.index("p99")]):
            if value > baseline * 2:
                spikes.append({"time": times[idx], "p99_us": value, "baseline_us": baseline})
    summary = {
        "date": date,
        "input": str(latency_path),
        "output": str(out),
        "rows": len(rows),
        "buckets": len(times),
        "worst_spikes": sorted(spikes, key=lambda x: x["p99_us"], reverse=True)[:10],
    }
    (ROOT / output_dir / f"latency_heatmap_{date}.json").write_text(json.dumps(summary, indent=2) + "\n")
    log_agent(AGENT, "INFO", "latency_heatmap_generated", output=str(out), rows=len(rows))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate post-market latency heatmap.")
    parser.add_argument("--date", default=None)
    parser.add_argument("--input", default=None)
    parser.add_argument("--output-dir", default="void-systems/research/data/analytics")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    path = generate_heatmap(args.date, args.input, args.output_dir)
    print(json.dumps({"ok": path.exists(), "path": str(path)}, separators=(",", ":")))
    return 0 if path.exists() else 1


if __name__ == "__main__":
    raise SystemExit(main())
