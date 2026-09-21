from __future__ import annotations

import argparse
import json
import math
import sqlite3
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data.research.backfill import write_atomic_json


IST = ZoneInfo("Asia/Kolkata")
DEFAULT_CATALOG = Path("research/data/universe/instrument_catalog.sqlite")
DEFAULT_BATCH_SIZE = 500
SAFE_DIRECT_SCOPES = {"tier_a", "tier_b", "tier_a_b"}


@dataclass(frozen=True)
class AllMarketUniverseWriteResult:
    full_path: Path
    latest_path: Path
    signal_path: Path
    batch_dir: Path
    config_path: Path | None = None
    active_key_count: int = 0


def load_catalog_records(catalog_path: Path = DEFAULT_CATALOG) -> list[dict[str, Any]]:
    if not catalog_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with sqlite3.connect(catalog_path) as conn:
        conn.row_factory = sqlite3.Row
        for row in conn.execute("SELECT payload FROM instruments ORDER BY score DESC, instrument_key ASC"):
            try:
                payload = json.loads(row["payload"])
            except Exception:
                continue
            if isinstance(payload, dict) and payload.get("instrument_key"):
                rows.append(payload)
    return rows


def build_all_market_plan(
    records: list[dict[str, Any]],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    requested_scope: str = "all",
) -> dict[str, Any]:
    clean = [normalize_record(row) for row in records if row.get("instrument_key")]
    activity_rank = load_activity_rank()
    clean.sort(key=lambda row: universe_priority(row, activity_rank), reverse=True)
    category_counts = dict(Counter(row["research_category"] for row in clean))
    tier_counts = dict(Counter(row["research_tier"] for row in clean))
    segment_counts = dict(Counter(row["segment"] for row in clean))
    category_paths = group_keys(clean, "research_category")
    tier_paths = group_keys(clean, "research_tier")
    segment_paths = group_keys(clean, "segment")
    all_keys = [row["instrument_key"] for row in clean]
    tier_a_keys = [row["instrument_key"] for row in clean if row["research_tier"] == "A"]
    tier_b_keys = [row["instrument_key"] for row in clean if row["research_tier"] == "B"]
    tier_a_b_keys = tier_a_keys + tier_b_keys
    return {
        "ts_ns": time.time_ns(),
        "ts_ist": datetime.now(IST).isoformat(),
        "requested_scope": requested_scope,
        "total_instruments": len(clean),
        "category_counts": dict(sorted(category_counts.items())),
        "tier_counts": dict(sorted(tier_counts.items())),
        "segment_counts": dict(sorted(segment_counts.items())),
        "batch_size": batch_size,
        "batch_counts": {
            "all": batch_count(len(all_keys), batch_size),
            "tier_a": batch_count(len(tier_a_keys), batch_size),
            "tier_b": batch_count(len(tier_b_keys), batch_size),
            "tier_a_b": batch_count(len(tier_a_b_keys), batch_size),
        },
        "keys": {
            "all": all_keys,
            "tier_a": tier_a_keys,
            "tier_b": tier_b_keys,
            "tier_a_b": tier_a_b_keys,
        },
        "keys_by_category": category_paths,
        "keys_by_tier": tier_paths,
        "keys_by_segment": segment_paths,
        "instrument_index": {
            row["instrument_key"]: {
                "symbol": row["symbol"],
                "segment": row["segment"],
                "category": row["research_category"],
                "tier": row["research_tier"],
                "score": row["research_score"],
            }
            for row in clean
        },
        "live_recording_policy": {
            "direct_all_subscription": False,
            "reason": "Full-market universe is batched to avoid one oversized Upstox subscription frame and broker/feed limit failures.",
            "safe_active_scope": "tier_a",
            "full_scope_collection": "batch_queue",
            "priority_order": "active_instrument_ranking_then_research_score",
            "broad_recording_start": "09:16 IST in paper startup when VOID_SYSTEMS_START_FULL_UNIVERSE_RECORDER=true",
        },
        "active_ranked_instruments": len(activity_rank),
    }


def load_activity_rank(path: Path = Path("intelligence/agents/signals/active_instrument_ranking.json")) -> dict[str, float]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    rows = payload.get("ranked") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return {}
    scores: dict[str, float] = {}
    total = max(1, len(rows))
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        key = str(row.get("instrument_key") or row.get("symbol") or "")
        if not key:
            continue
        score = row.get("activity_score")
        try:
            value = float(score)
        except Exception:
            value = float(total - idx)
        scores[key] = value
    return scores


def universe_priority(row: dict[str, Any], activity_rank: dict[str, float]) -> tuple[float, float, float]:
    key = str(row.get("instrument_key") or "")
    active = float(activity_rank.get(key, 0.0))
    tier_bonus = {"A": 3.0, "B": 2.0, "C": 1.0}.get(str(row.get("research_tier") or "C"), 0.0)
    score = float(row.get("research_score") or 0.0)
    return active, tier_bonus, score


def write_all_market_plan(
    plan: dict[str, Any],
    *,
    output_dir: Path = Path("research/data/universe"),
    signal_path: Path = Path("intelligence/agents/signals/research_all_market_universe.json"),
    batch_root: Path = Path("research/data/market_data/recording_batches"),
) -> AllMarketUniverseWriteResult:
    date_key = datetime.now(IST).strftime("%Y%m%d")
    full_path = output_dir / f"all_market_universe_{date_key}.json"
    latest_path = output_dir / "all_market_universe_latest.json"
    batch_dir = batch_root / date_key
    batch_dir.mkdir(parents=True, exist_ok=True)
    write_atomic_json(full_path, plan)
    write_atomic_json(latest_path, plan)
    batch_summary = write_batches(plan, batch_dir)
    signal = {
        "ts_ns": plan["ts_ns"],
        "ts_ist": plan["ts_ist"],
        "total_instruments": plan["total_instruments"],
        "category_counts": plan["category_counts"],
        "tier_counts": plan["tier_counts"],
        "batch_size": plan["batch_size"],
        "batch_counts": plan["batch_counts"],
        "full_universe_path": str(latest_path),
        "batch_dir": str(batch_dir),
        "batch_summary": batch_summary,
        "live_recording_policy": plan["live_recording_policy"],
        "active_ranked_instruments": plan.get("active_ranked_instruments", 0),
    }
    write_atomic_json(signal_path, signal)
    return AllMarketUniverseWriteResult(full_path, latest_path, signal_path, batch_dir)


def write_batches(plan: dict[str, Any], batch_dir: Path) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for scope, keys in plan["keys"].items():
        scope_dir = batch_dir / scope
        scope_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for index, batch in enumerate(chunks(keys, int(plan["batch_size"])), start=1):
            path = scope_dir / f"batch_{index:04d}.json"
            write_atomic_json(
                path,
                {
                    "scope": scope,
                    "batch_index": index,
                    "batch_count": batch_count(len(keys), int(plan["batch_size"])),
                    "instrument_count": len(batch),
                    "instrument_keys": batch,
                },
            )
            paths.append(str(path))
        summary[scope] = {"batches": len(paths), "sample_paths": paths[:3]}
    return summary


def apply_config_scope(
    plan: dict[str, Any],
    *,
    config_path: Path = Path("config.yaml"),
    scope: str = "tier_a",
    requested_scope: str = "all",
) -> tuple[Path, int]:
    if scope not in SAFE_DIRECT_SCOPES:
        raise ValueError(f"Refusing direct config scope {scope!r}; use one of {sorted(SAFE_DIRECT_SCOPES)}.")
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    keys = list(dict.fromkeys(str(key) for key in plan["keys"].get(scope, []) if key))
    category_groups = {}
    segment_groups = {}
    selected = set(keys)
    for category, category_keys in plan["keys_by_category"].items():
        filtered = [key for key in category_keys if key in selected]
        if filtered:
            category_groups[category] = filtered
    for segment, segment_keys in plan.get("keys_by_segment", {}).items():
        filtered = [key for key in segment_keys if key in selected]
        if filtered:
            segment_groups[segment] = filtered
    cfg["instrument_keys"] = keys
    cfg["expanded_segment_universe"] = category_groups
    cfg["expanded_exchange_segment_universe"] = segment_groups
    cfg["enabled_market_segments"] = enabled_market_segments(plan, selected)
    cfg["segment_execution_policy"] = {
        segment: "market_data_enabled_research_recording_paper_only"
        for segment in cfg["enabled_market_segments"]
    }
    cfg["recording_universe_policy"] = {
        "requested_scope": requested_scope,
        "active_config_scope": scope,
        "active_config_instruments": len(keys),
        "full_universe_instruments": plan["total_instruments"],
        "full_universe_path": "research/data/universe/all_market_universe_latest.json",
        "batch_root": "research/data/market_data/recording_batches",
        "direct_all_subscription": False,
        "reason": plan["live_recording_policy"]["reason"],
        "updated_ns": time.time_ns(),
    }
    write_atomic_json(config_path, cfg)
    return config_path, len(keys)


def enabled_market_segments(plan: dict[str, Any], selected: set[str]) -> list[str]:
    index = plan.get("instrument_index", {}) if isinstance(plan.get("instrument_index"), dict) else {}
    labels: set[str] = set()
    for key in selected:
        meta = index.get(key, {}) if isinstance(index.get(key), dict) else {}
        segment = str(meta.get("segment") or "")
        category = str(meta.get("category") or "")
        if segment in {"NSE_EQ", "BSE_EQ"}:
            labels.add(segment)
        elif category == "etf":
            labels.add("ETF_INDEX_ARB")
        elif category == "index":
            labels.add("INDEX")
        elif category == "index_futures":
            labels.add(f"{segment}_INDEX_FUTURES")
        elif category == "index_options":
            labels.add(f"{segment}_INDEX_OPTIONS")
        elif category == "stock_futures":
            labels.add(f"{segment}_STOCK_FUTURES")
        elif category == "stock_options":
            labels.add(f"{segment}_STOCK_OPTIONS")
        elif category == "currency_derivatives":
            labels.add("CURRENCY_DERIVATIVES")
        elif category == "commodity_derivatives":
            labels.add("COMMODITY_DERIVATIVES")
        elif segment:
            labels.add(segment)
    return sorted(label for label in labels if label and not label.startswith("_"))


def normalize_record(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "instrument_key": str(row.get("instrument_key") or ""),
        "symbol": str(row.get("symbol") or ""),
        "segment": str(row.get("segment") or ""),
        "research_category": str(row.get("research_category") or "other"),
        "research_tier": str(row.get("research_tier") or "C"),
        "research_score": row.get("research_score", 0),
        "underlying": str(row.get("underlying") or ""),
        "expiry": str(row.get("expiry") or ""),
        "strike": row.get("strike", 0),
    }


def group_keys(records: list[dict[str, Any]], field: str) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = defaultdict(list)
    for row in records:
        grouped[str(row.get(field) or "unknown")].append(str(row["instrument_key"]))
    return dict(sorted(grouped.items()))


def batch_count(items: int, batch_size: int) -> int:
    if items <= 0:
        return 0
    return int(math.ceil(items / max(1, batch_size)))


def chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[index:index + size] for index in range(0, len(items), max(1, size))]


def build_and_write(
    *,
    catalog_path: Path = DEFAULT_CATALOG,
    batch_size: int = DEFAULT_BATCH_SIZE,
    requested_scope: str = "all",
    write_config_scope: str = "",
    config_path: Path = Path("config.yaml"),
) -> tuple[dict[str, Any], AllMarketUniverseWriteResult]:
    records = load_catalog_records(catalog_path)
    if not records:
        raise FileNotFoundError(f"No instrument catalog records found at {catalog_path}")
    plan = build_all_market_plan(records, batch_size=batch_size, requested_scope=requested_scope)
    result = write_all_market_plan(plan)
    if write_config_scope:
        updated_path, active_count = apply_config_scope(plan, config_path=config_path, scope=write_config_scope, requested_scope=requested_scope)
        result = AllMarketUniverseWriteResult(result.full_path, result.latest_path, result.signal_path, result.batch_dir, updated_path, active_count)
    return plan, result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build full-market research/recording universe and safe recording batches.")
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--requested-scope", default="all", choices=["all", "tier_a", "tier_b", "tier_a_b"])
    parser.add_argument("--write-config-scope", default="", choices=["", "tier_a", "tier_b", "tier_a_b"])
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args(argv)
    plan, result = build_and_write(
        catalog_path=args.catalog,
        batch_size=max(1, args.batch_size),
        requested_scope=args.requested_scope,
        write_config_scope=args.write_config_scope,
        config_path=args.config,
    )
    print(
        json.dumps(
            {
                "status": "OK",
                "total_instruments": plan["total_instruments"],
                "tier_counts": plan["tier_counts"],
                "batch_counts": plan["batch_counts"],
                "full_path": str(result.full_path),
                "signal_path": str(result.signal_path),
                "batch_dir": str(result.batch_dir),
                "config_path": str(result.config_path) if result.config_path else "",
                "active_key_count": result.active_key_count,
            },
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
