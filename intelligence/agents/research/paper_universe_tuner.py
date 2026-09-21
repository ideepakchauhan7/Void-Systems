#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.config_manager import ConfigManager  # noqa: E402
from agents.shared.firm_management import log_agent, safe_float, today_ist, write_report  # noqa: E402
from agents.shared.utils import read_json  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
AGENT = "paper_universe_tuner"
APPROVED_UNIVERSE_PATH = Path("research/data/universe/approved_trading_universe_latest.json")
DATA_QUALITY_PATH = Path("intelligence/agents/signals/research_data_quality.json")
REAL_SEGMENT_PREFIXES = ("NSE_", "BSE_", "NCD_", "MCX_")
SYNTHETIC_KEY_PREFIXES = ("SIM_", "TEST_", "REPLAY_")


def load_ranked(path: Path = Path("intelligence/agents/signals/active_instrument_ranking.json")) -> list[dict[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("ranked", []) if isinstance(payload, dict) else []
    return rows if isinstance(rows, list) else []


def load_approved_universe(path: Path = APPROVED_UNIVERSE_PATH) -> dict[str, Any]:
    payload = read_json(path, {})
    return payload if isinstance(payload, dict) else {}


def load_current_data_quality(path: Path = DATA_QUALITY_PATH) -> dict[str, Any]:
    payload = read_json(path, {})
    return payload if isinstance(payload, dict) else {}


def is_real_market_row(row: dict[str, Any]) -> bool:
    key = str(row.get("instrument_key") or "")
    segment = str(row.get("segment") or "")
    if not key or key.startswith(SYNTHETIC_KEY_PREFIXES):
        return False
    if "|" not in key:
        return False
    return segment.startswith(REAL_SEGMENT_PREFIXES) or key.startswith(REAL_SEGMENT_PREFIXES)


def select_universe(rows: list[dict[str, Any]], *, top_n: int, min_ticks: int, max_spread_bps: float) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    real_rows = [row for row in rows if isinstance(row, dict) and is_real_market_row(row)]

    def eligible(row: dict[str, Any], *, allow_high_stale: bool) -> bool:
        key = str(row.get("instrument_key") or "")
        ticks = int(safe_float(row.get("tick_count")))
        spread = safe_float(row.get("avg_spread_bps"))
        segment = str(row.get("segment") or "")
        if not key or key in seen:
            return False
        if ticks < min_ticks:
            return False
        if spread > max_spread_bps and segment not in {"NSE_INDEX", "BSE_INDEX"}:
            return False
        if not allow_high_stale and row.get("stale_rate") is not None and safe_float(row.get("stale_rate")) > 0.35:
            return False
        return True

    for row in real_rows:
        if not isinstance(row, dict):
            continue
        key = str(row.get("instrument_key") or "")
        if not eligible(row, allow_high_stale=False):
            continue
        selected.append(row)
        seen.add(key)
        if len(selected) >= top_n:
            return selected

    # A partial/OPS_ONLY session can still produce a safe paper-only universe for
    # the next recorder validation run. If stale-rate eliminates every real
    # symbol, prefer real exchange keys over synthetic replay rows and keep the
    # generated scope review-gated by data quality.
    for row in real_rows:
        key = str(row.get("instrument_key") or "")
        if not eligible(row, allow_high_stale=True):
            continue
        selected.append(row)
        seen.add(key)
        if len(selected) >= top_n:
            break
    return selected


def select_approved_universe(universe: dict[str, Any], *, top_n: int, include_currency: bool) -> list[dict[str, Any]]:
    approved = universe.get("approved_trading_universe", {}) if isinstance(universe, dict) else {}
    rows: list[dict[str, Any]] = []
    for row in approved.get("tier_a_core", []) or []:
        if isinstance(row, dict):
            rows.append(row)
    if include_currency:
        for row in approved.get("currency", []) or []:
            if isinstance(row, dict):
                rows.append(row)

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    allowed_status = {"APPROVED", "CONDITIONAL", "CONDITIONAL_DATA_QUALITY"}
    for row in rows:
        key = str(row.get("instrument_key") or "")
        status = str(row.get("approval_status") or "").upper()
        if not key or key in seen:
            continue
        if status not in allowed_status:
            continue
        selected.append(row)
        seen.add(key)
        if len(selected) >= top_n:
            break
    return selected


def build_scope(
    top_n: int,
    min_ticks: int,
    max_spread_bps: float,
    *,
    source: str = "approved",
    include_currency: bool = False,
) -> dict[str, Any]:
    universe = load_approved_universe()
    selected: list[dict[str, Any]] = []
    source_path = "intelligence/agents/signals/active_instrument_ranking.json"
    source_mode = "active_instrument_ranking"
    if source in {"approved", "auto"} and universe:
        selected = select_approved_universe(universe, top_n=top_n, include_currency=include_currency)
        source_path = str(APPROVED_UNIVERSE_PATH)
        source_mode = "approved_trading_universe"
    if not selected and source in {"ranking", "auto", "approved"}:
        rows = load_ranked()
        selected = select_universe(rows, top_n=top_n, min_ticks=min_ticks, max_spread_bps=max_spread_bps)
        source_path = "intelligence/agents/signals/active_instrument_ranking.json"
        source_mode = "active_instrument_ranking_fallback"
    keys = [str(row["instrument_key"]) for row in selected]
    by_segment: dict[str, int] = {}
    for row in selected:
        segment = str(row.get("segment") or "UNKNOWN")
        by_segment[segment] = by_segment.get(segment, 0) + 1
    data_quality = load_current_data_quality() or (universe.get("data_quality", {}) if universe else {})
    activation_allowed = bool(data_quality.get("alpha_allowed") or data_quality.get("activation_allowed")) if isinstance(data_quality, dict) else False
    stale_relaxed = any(safe_float(row.get("stale_rate")) > 0.35 for row in selected)
    option_rules = []
    if universe:
        option_rules = universe.get("approved_trading_universe", {}).get("index_options_dynamic_rules", []) or []
    payload = {
        "date": today_ist(),
        "generated_at": datetime.now(IST).isoformat(),
        "source": source_path,
        "policy": {
            "mode": "paper_only",
            "source_mode": source_mode,
            "top_n": top_n,
            "min_ticks": min_ticks,
            "max_spread_bps": max_spread_bps,
            "exclude_high_stale_rate": 0.35,
            "stale_rate_relaxed_for_paper_recorder_validation": stale_relaxed,
            "include_currency": include_currency,
            "approved_universe_policy_version": universe.get("policy_version") if universe else None,
            "data_quality_classification": data_quality.get("classification") if isinstance(data_quality, dict) else "UNKNOWN",
            "data_quality_date": data_quality.get("date_key") or data_quality.get("date") if isinstance(data_quality, dict) else None,
            "data_quality_activation_allowed": activation_allowed,
            "paper_scope_can_use_conditional_data_quality": True,
            "no_live_execution_change": True,
        },
        "instrument_count": len(keys),
        "instrument_keys": keys,
        "by_segment": dict(sorted(by_segment.items())),
        "top_preview": selected[:50],
        "option_rules": option_rules,
        "requires_review": not activation_allowed,
    }
    return payload


def write_scope(payload: dict[str, Any], *, apply_config: bool, test_mode: bool = False) -> dict[str, str]:
    signal_path = Path("intelligence/agents/signals/tomorrow_strategy_universe_test.json" if test_mode else "intelligence/agents/signals/tomorrow_strategy_universe.json")
    scope_path = Path("intelligence/agents/signals/paper_strategy_scope_test.json" if test_mode else "intelligence/agents/signals/paper_strategy_scope.json")
    patch_path = Path("runtime/paper_strategy_universe_config_patch_test.json" if test_mode else "runtime/paper_strategy_universe_config_patch.json")
    write_report(signal_path, payload)
    write_report(scope_path, payload)
    patch = {
        "updated_ns": time.time_ns(),
        "paper_strategy_universe_source": str(signal_path),
        "instrument_keys": payload["instrument_keys"],
        "paper_strategy_scope": {
            "instrument_count": payload["instrument_count"],
            "source": str(signal_path),
            "instrument_keys": payload["instrument_keys"],
            "by_segment": payload["by_segment"],
            "policy": payload["policy"],
            "option_rules": payload.get("option_rules", []),
            "requires_review": payload.get("requires_review", False),
        },
    }
    write_report(patch_path, patch)
    if apply_config and os.getenv("AGENT_TEST_MODE") != "true":
        cfg = ConfigManager()
        cfg.write_param("root", "paper_strategy_universe_source", str(signal_path))
        cfg.write_param("root", "instrument_keys", payload["instrument_keys"])
        cfg.write_param("root", "paper_strategy_scope", patch["paper_strategy_scope"])
    return {"signal": str(signal_path), "scope": str(scope_path), "patch": str(patch_path)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top-n", type=int, default=int(os.getenv("VOID_SYSTEMS_PAPER_STRATEGY_TOP_N", "500")))
    parser.add_argument("--min-ticks", type=int, default=int(os.getenv("VOID_SYSTEMS_PAPER_STRATEGY_MIN_TICKS", "3")))
    parser.add_argument("--max-spread-bps", type=float, default=float(os.getenv("VOID_SYSTEMS_PAPER_STRATEGY_MAX_SPREAD_BPS", "250")))
    parser.add_argument("--source", choices=["approved", "ranking", "auto"], default=os.getenv("VOID_SYSTEMS_PAPER_STRATEGY_SOURCE", "approved"))
    parser.add_argument("--include-currency", action="store_true", default=os.getenv("VOID_SYSTEMS_PAPER_INCLUDE_CURRENCY", "false").lower() == "true")
    parser.add_argument("--apply-config", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
        args.top_n = min(args.top_n, 25)
    payload = build_scope(
        top_n=max(1, args.top_n),
        min_ticks=max(1, args.min_ticks),
        max_spread_bps=max(1.0, args.max_spread_bps),
        source=args.source,
        include_currency=args.include_currency,
    )
    paths = write_scope(payload, apply_config=args.apply_config, test_mode=args.test)
    log_agent(AGENT, "INFO", "paper_strategy_scope_written", count=payload["instrument_count"], paths=paths, apply_config=args.apply_config)
    print(json.dumps({"ok": True, "instrument_count": payload["instrument_count"], "paths": paths}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
