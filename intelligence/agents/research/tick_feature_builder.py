#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Any
from zoneinfo import ZoneInfo
from datetime import datetime

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, pctile, safe_float, today_ist, write_report  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
AGENT = "tick_feature_builder"


@dataclass
class TickAgg:
    symbol: str
    segment: str = ""
    ticks: int = 0
    snapshots: int = 0
    heartbeats: int = 0
    stale_ticks: int = 0
    first_capture_ns: int | None = None
    last_capture_ns: int | None = None
    last_ts_ns: int | None = None
    ltp_values: list[float] = field(default_factory=list)
    spreads: list[float] = field(default_factory=list)
    spread_bps: list[float] = field(default_factory=list)
    top_depth: list[float] = field(default_factory=list)
    book_depth: list[float] = field(default_factory=list)
    volumes: list[float] = field(default_factory=list)

    def add(self, row: dict[str, Any]) -> None:
        self.ticks += 1
        typ = str(row.get("type") or "")
        if typ == "heartbeat":
            self.heartbeats += 1
        else:
            self.snapshots += 1
        capture_ns = int(safe_float(row.get("capture_ns") or row.get("ts_ns") or time.time_ns()))
        self.first_capture_ns = capture_ns if self.first_capture_ns is None else min(self.first_capture_ns, capture_ns)
        self.last_capture_ns = capture_ns if self.last_capture_ns is None else max(self.last_capture_ns, capture_ns)
        ts_ns = int(safe_float(row.get("ts_ns") or 0))
        if self.last_ts_ns is not None and ts_ns and ts_ns <= self.last_ts_ns:
            self.stale_ticks += 1
        if ts_ns:
            self.last_ts_ns = ts_ns
        ltp = safe_float(row.get("ltp") or (safe_float(row.get("ltp_paise")) / 100.0 if row.get("ltp_paise") is not None else 0))
        if ltp > 0:
            self.ltp_values.append(ltp)
        bids = row.get("bids") if isinstance(row.get("bids"), list) else []
        asks = row.get("asks") if isinstance(row.get("asks"), list) else []
        if bids and asks:
            bid = safe_float(bids[0][0] if isinstance(bids[0], list) and bids[0] else 0)
            ask = safe_float(asks[0][0] if isinstance(asks[0], list) and asks[0] else 0)
            if bid > 0 and ask > 0 and ask >= bid:
                spread = ask - bid
                mid = (ask + bid) / 2.0
                self.spreads.append(spread)
                self.spread_bps.append(spread / mid * 10000.0 if mid else 0.0)
            best_depth = 0.0
            total_depth = 0.0
            if isinstance(bids[0], list) and len(bids[0]) > 1:
                best_depth += safe_float(bids[0][1])
            if isinstance(asks[0], list) and len(asks[0]) > 1:
                best_depth += safe_float(asks[0][1])
            for level in bids[:5] + asks[:5]:
                if isinstance(level, list) and len(level) > 1:
                    total_depth += safe_float(level[1])
            if best_depth:
                self.top_depth.append(best_depth)
            if total_depth:
                self.book_depth.append(total_depth)
        volume = safe_float(row.get("volume") or row.get("v") or row.get("qty") or row.get("quantity"))
        if volume:
            self.volumes.append(volume)

    def features(self) -> dict[str, Any]:
        minutes = self.active_seconds() / 60.0
        returns = []
        for prev, cur in zip(self.ltp_values, self.ltp_values[1:]):
            if prev > 0 and cur > 0:
                returns.append(math.log(cur / prev))
        volatility_bps = math.sqrt(sum(r * r for r in returns) / len(returns)) * 10000 if returns else 0.0
        avg_spread_bps = mean(self.spread_bps) if self.spread_bps else 999999.0
        avg_top_depth = mean(self.top_depth) if self.top_depth else 0.0
        tick_frequency_per_min = self.ticks / max(1.0, minutes)
        stale_rate = self.stale_ticks / max(1, self.ticks)
        activity_score = (
            math.log1p(self.ticks) * 4.0
            + math.log1p(avg_top_depth) * 2.0
            + max(0.0, 200.0 - min(avg_spread_bps, 200.0)) / 20.0
            + min(volatility_bps, 300.0) / 30.0
            - stale_rate * 10.0
        )
        return {
            "instrument_key": self.symbol,
            "segment": self.segment,
            "tick_count": self.ticks,
            "snapshot_count": self.snapshots,
            "heartbeat_count": self.heartbeats,
            "active_seconds": round(self.active_seconds(), 3),
            "tick_frequency_per_min": round(tick_frequency_per_min, 6),
            "ltp_first": self.ltp_values[0] if self.ltp_values else 0.0,
            "ltp_last": self.ltp_values[-1] if self.ltp_values else 0.0,
            "ltp_min": min(self.ltp_values) if self.ltp_values else 0.0,
            "ltp_max": max(self.ltp_values) if self.ltp_values else 0.0,
            "volatility_bps": round(volatility_bps, 6),
            "avg_spread": round(mean(self.spreads), 6) if self.spreads else 0.0,
            "avg_spread_bps": round(avg_spread_bps, 6) if self.spread_bps else 0.0,
            "p95_spread_bps": round(pctile(self.spread_bps, 0.95), 6) if self.spread_bps else 0.0,
            "avg_top_depth_qty": round(avg_top_depth, 6),
            "avg_book_depth_qty": round(mean(self.book_depth), 6) if self.book_depth else 0.0,
            "volume_observed": round(sum(self.volumes), 6),
            "stale_rate": round(stale_rate, 6),
            "activity_score": round(activity_score, 6),
        }

    def active_seconds(self) -> float:
        if self.first_capture_ns is None or self.last_capture_ns is None:
            return 0.0
        return max(0.0, (self.last_capture_ns - self.first_capture_ns) / 1_000_000_000.0)


def iter_tick_paths(date_key: str, root: Path) -> list[Path]:
    day_root = root / date_key
    candidates: set[Path] = set()
    if day_root.exists():
        direct = day_root / "ticks.jsonl"
        if direct.exists():
            candidates.add(direct)
        candidates.update(day_root.glob(f"**/{date_key}/ticks.jsonl"))
    if root.exists():
        candidates.update(root.glob(f"*/{date_key}/ticks.jsonl"))
    return sorted(candidates)


def build_features(date_key: str, root: Path, max_lines: int = 0) -> dict[str, Any]:
    aggs: dict[str, TickAgg] = {}
    paths = iter_tick_paths(date_key, root)
    lines_read = 0
    for path in paths:
        with path.open(encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                if max_lines and lines_read >= max_lines:
                    break
                lines_read += 1
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                symbol = str(row.get("symbol") or row.get("instrument_key") or "")
                if not symbol:
                    continue
                agg = aggs.get(symbol)
                if agg is None:
                    agg = TickAgg(symbol=symbol, segment=symbol.split("|", 1)[0] if "|" in symbol else "")
                    aggs[symbol] = agg
                agg.add(row)
            if max_lines and lines_read >= max_lines:
                break
    features = [agg.features() for agg in aggs.values()]
    features.sort(key=lambda row: row["activity_score"], reverse=True)
    for idx, row in enumerate(features, start=1):
        row["activity_rank"] = idx
    return {
        "date": date_key,
        "generated_at": datetime.now(IST).isoformat(),
        "source_root": str(root / date_key),
        "tick_files": len(paths),
        "lines_read": lines_read,
        "instrument_count": len(features),
        "features": features,
    }


def write_outputs(payload: dict[str, Any], *, update_ranking: bool = True) -> dict[str, str]:
    date_key = str(payload["date"])
    out_dir = Path("research/data/analytics/research")
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"tick_features_{date_key}.json"
    csv_path = out_dir / f"tick_features_{date_key}.csv"
    parquet_path = out_dir / f"tick_features_{date_key}.parquet"
    write_report(json_path, payload)
    rows = payload.get("features", [])
    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        try:
            import pandas as pd

            pd.DataFrame(rows).to_parquet(parquet_path)
        except Exception as exc:
            log_agent(AGENT, "WARNING", "tick_feature_parquet_failed", error=str(exc))
    ranking = {
        "date": date_key,
        "generated_at": payload["generated_at"],
        "source": str(json_path),
        "ranked": rows[:5000],
        "selection_policy": {
            "tomorrow_paper_top_n_default": 500,
            "exclude_if_tick_count_lt": 3,
            "prefer_low_spread_and_high_depth": True,
        },
    }
    ranking_path = Path("intelligence/agents/signals/active_instrument_ranking.json" if update_ranking else "intelligence/agents/signals/active_instrument_ranking_test.json")
    write_report(ranking_path, ranking)
    return {"json": str(json_path), "csv": str(csv_path), "parquet": str(parquet_path) if parquet_path.exists() else "", "ranking": str(ranking_path)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=today_ist(compact=True))
    parser.add_argument("--root", type=Path, default=Path("research/data/market_data/full_universe_live_ticks"))
    parser.add_argument("--max-lines", type=int, default=0)
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
        if args.max_lines == 0:
            args.max_lines = 10000
    payload = build_features(args.date, args.root, max_lines=max(0, args.max_lines))
    if args.test:
        payload["date"] = f"{args.date}_test"
    paths = write_outputs(payload, update_ranking=not args.test)
    log_agent(AGENT, "INFO", "tick_features_built", instruments=payload["instrument_count"], lines=payload["lines_read"], json_path=paths["json"])
    print(json.dumps({"ok": True, "instruments": payload["instrument_count"], "lines_read": payload["lines_read"], "paths": paths}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
