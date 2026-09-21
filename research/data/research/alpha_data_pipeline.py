from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data.research.collectors import (
    AlternativeResearchCollector,
    HistoricalOHLCCollector,
    InstrumentSnapshotCollector,
    OptionChainCollector,
    UpstoxResearchClient,
)
from data.research.coverage import build_coverage_report
from data.research.data_lake import DataLakeWriter
from data.research.source_registry import write_registry
from data.research.universe_manager import UniverseManager


IST = ZoneInfo("Asia/Kolkata")


DEFAULT_RESEARCH_CONFIG = {
    "enabled": True,
    "lake_root": "research/data/lake",
    "universe_output_dir": "research/data/universe",
    "max_tier_a": 500,
    "max_tier_b": 5000,
    "per_category_limit": 100,
    "network_collectors_enabled": True,
    "historical_enabled": True,
    "historical_interval": "day",
    "historical_days": 365,
    "historical_max_instruments": 500,
    "historical_concurrency": 4,
    "alternative_enabled": True,
    "option_static_enabled": True,
}


def read_config(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_json(path: str | Path, payload: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


def merge_research_config(config: dict[str, Any]) -> dict[str, Any]:
    merged = dict(DEFAULT_RESEARCH_CONFIG)
    user = config.get("research_data", {}) if isinstance(config, dict) else {}
    if isinstance(user, dict):
        merged.update(user)
    return merged


def keys_for_historical_collection(report: dict[str, Any], limit: int) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()
    top = report.get("top_by_category", {})
    priority_categories = [
        "nse_cash",
        "etf",
        "index_futures",
        "index_options",
        "stock_futures",
        "stock_options",
        "bse_cash",
        "currency_derivatives",
        "commodity_derivatives",
    ]
    for category in priority_categories:
        for item in top.get(category, []):
            key = str(item.get("instrument_key") or "")
            if key and key not in seen:
                keys.append(key)
                seen.add(key)
            if len(keys) >= limit:
                return keys
    for key in report.get("tier_a_instrument_keys", []):
        key = str(key)
        if key and key not in seen:
            keys.append(key)
            seen.add(key)
        if len(keys) >= limit:
            break
    return keys


async def run_pipeline(config_path: str, *, offline: bool = False) -> dict[str, Any]:
    config = read_config(config_path)
    rcfg = merge_research_config(config)
    started_ns = time.time_ns()
    now = datetime.now(IST)
    date_key = now.strftime("%Y%m%d")
    lake = DataLakeWriter(rcfg["lake_root"])
    universe = UniverseManager(
        "research/data/reference_data/instruments.json",
        rcfg["universe_output_dir"],
        rcfg["lake_root"],
    )

    universe_result = universe.build(
        max_tier_a=int(rcfg["max_tier_a"]),
        max_tier_b=int(rcfg["max_tier_b"]),
        per_category_limit=int(rcfg["per_category_limit"]),
    )
    report = read_config(universe_result.report_path)
    collectors = []
    collectors.append(await InstrumentSnapshotCollector(universe, lake).collect())
    if bool(rcfg["option_static_enabled"]):
        collectors.append(await OptionChainCollector(universe, lake).collect_static_chains())

    network_enabled = bool(rcfg["network_collectors_enabled"]) and not offline
    if network_enabled and bool(rcfg["historical_enabled"]):
        client = UpstoxResearchClient()
        keys = keys_for_historical_collection(report, int(rcfg["historical_max_instruments"]))
        collectors.append(
            await HistoricalOHLCCollector(client, lake).collect(
                keys,
                interval=str(rcfg["historical_interval"]),
                days=int(rcfg["historical_days"]),
                concurrency=int(rcfg["historical_concurrency"]),
            )
        )
    elif bool(rcfg["historical_enabled"]):
        collectors.append(
            type("OfflineResult", (), {
                "name": "historical_ohlc",
                "status": "SKIPPED",
                "rows": 0,
                "path": "",
                "reason": "offline_mode",
            })()
        )

    if network_enabled and bool(rcfg["alternative_enabled"]):
        collectors.extend(
            await AlternativeResearchCollector(
                lake,
                index_option_symbols=[str(x).upper() for x in rcfg.get("option_chain_indices", [])],
                equity_option_symbols=[str(x).upper() for x in rcfg.get("option_chain_equities", [])],
                fii_dii_enabled=bool(rcfg.get("fii_dii_enabled", True)),
                news_enabled=bool(rcfg.get("news_enabled", True)),
            ).collect()
        )
    elif bool(rcfg["alternative_enabled"]):
        collectors.append(
            type("OfflineResult", (), {
                "name": "alternative_collectors",
                "status": "SKIPPED",
                "rows": 0,
                "path": "",
                "reason": "offline_mode",
            })()
        )

    status = {
        "ts_ns": time.time_ns(),
        "ts_ist": datetime.now(IST).isoformat(),
        "offline": offline,
        "duration_ms": round((time.time_ns() - started_ns) / 1_000_000.0, 3),
        "universe": {
            "report_path": str(universe_result.report_path),
            "signal_path": str(universe_result.signal_path),
            "sqlite_path": str(universe_result.sqlite_path),
            "total_instruments": universe_result.total_instruments,
            "category_counts": universe_result.category_counts,
            "tier_counts": universe_result.tier_counts,
        },
        "collectors": [
            {
                "name": item.name,
                "status": item.status,
                "rows": item.rows,
                "path": item.path,
                "reason": item.reason,
            }
            for item in collectors
        ],
        "next_actions": [
            "Run during pre-market with network enabled to refresh OHLC, news, macro, and NSE alternative datasets.",
            "Use tier A for live tick/L2 recording and paper candidates; keep tier B/C for research only.",
            "Join option static chains with tick recorder and OHLC data before alpha backtests.",
        ],
    }
    registry_path = write_registry()
    coverage = build_coverage_report()
    status["data_requirements"] = {
        "registry_path": str(registry_path),
        "coverage_path": "research/data/analytics/research/data_coverage_latest.json",
        "dataset_count": coverage["dataset_count"],
        "status_counts": coverage["status_counts"],
        "category_status": coverage["category_status"],
    }
    out_path = Path("research/data/analytics/research") / f"research_data_pipeline_{date_key}.json"
    write_json(out_path, status)
    write_json("intelligence/agents/signals/research_data_status.json", status)
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description="Build broad alpha-research data universe and data-lake snapshots.")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--offline", action="store_true", help="Do not call external APIs; build from local reference data only.")
    parser.add_argument("--json", action="store_true", help="Print compact JSON summary.")
    args = parser.parse_args()
    status = asyncio.run(run_pipeline(args.config, offline=args.offline))
    if args.json:
        print(json.dumps(status, separators=(",", ":")))
    else:
        print(
            "research_data_pipeline "
            f"offline={status['offline']} "
            f"instruments={status['universe']['total_instruments']} "
            f"tiers={status['universe']['tier_counts']} "
            f"report={status['universe']['report_path']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
