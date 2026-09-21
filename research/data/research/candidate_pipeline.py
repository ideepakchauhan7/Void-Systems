from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data.research.backfill import write_atomic_json
from data.research.data_lake import DataLakeWriter, LakeWriteResult
from data.research.data_quality_gate import (
    quality_allows_alpha,
    quality_gate_summary,
    load_quality_report,
)


IST = ZoneInfo("Asia/Kolkata")

DEFAULT_FEATURE_STORE = Path("research/data/analytics/research")
DEFAULT_REPLAY = "research/data/market_data/prod_replay.jsonl"
DEFAULT_CATEGORIES = {
    "event_driven": ("deal_activity", "capital_action", "management", "regulatory"),
    "earnings_attention": ("earnings", "investor_event"),
    "broad_attention": (),
}


@dataclass(frozen=True)
class CandidatePipelineWriteResult:
    candidates_path: Path
    experiments_path: Path
    promotion_gate_path: Path
    signal_path: Path
    candidates_write: LakeWriteResult
    experiments_write: LakeWriteResult
    promotion_write: LakeWriteResult


def load_latest_feature_store(root: Path = DEFAULT_FEATURE_STORE) -> dict[str, Any]:
    files = sorted(root.glob("alpha_feature_store_*.json"))
    if not files:
        return {}
    latest = max(files, key=lambda path: path.stat().st_mtime_ns)
    try:
        payload = json.loads(latest.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def build_candidate_pipeline(feature_store: dict[str, Any], *, max_per_bucket: int = 25) -> dict[str, Any]:
    asof = str(feature_store.get("asof_date") or datetime.now(IST).date().isoformat())
    symbol_rows = [row for row in feature_store.get("symbol_features", []) if isinstance(row, dict)]
    market = feature_store.get("market_features", {}) if isinstance(feature_store.get("market_features"), dict) else {}
    candidates = build_candidate_baskets(symbol_rows, market, max_per_bucket=max_per_bucket)
    experiments = build_experiment_plan(candidates, market, asof=asof)
    promotion = build_promotion_gate(candidates, experiments, market, asof=asof)
    return {
        "asof_date": asof,
        "ts_ns": time.time_ns(),
        "source_feature_store_date": feature_store.get("asof_date", ""),
        "market_context": market,
        "candidate_baskets": candidates,
        "experiment_plan": experiments,
        "promotion_gate": promotion,
    }


def build_candidate_baskets(
    symbol_rows: list[dict[str, Any]],
    market: dict[str, Any],
    *,
    max_per_bucket: int,
) -> list[dict[str, Any]]:
    baskets: list[dict[str, Any]] = []
    for category, theme_keys in DEFAULT_CATEGORIES.items():
        ranked = rank_candidates(symbol_rows, theme_keys=theme_keys)
        selections = []
        for row in ranked[:max_per_bucket]:
            selections.append(
                {
                    "symbol": row["symbol"],
                    "score": row["score"],
                    "event_score": row["event_score"],
                    "theme_score": row["theme_score"],
                    "themes": row["themes"],
                    "research_tags": row["research_tags"],
                    "latest_headline": row["latest_headline"],
                }
            )
        baskets.append(
            {
                "basket_id": category,
                "objective": basket_objective(category, market),
                "symbol_count": len(selections),
                "symbols": selections,
                "selection_rule": selection_rule_text(category, theme_keys),
            }
        )
    return baskets


def rank_candidates(symbol_rows: list[dict[str, Any]], *, theme_keys: tuple[str, ...]) -> list[dict[str, Any]]:
    ranked = []
    for row in symbol_rows:
        symbol = str(row.get("symbol", "")).strip().upper()
        if not symbol:
            continue
        theme_counts = row.get("theme_counts", {}) if isinstance(row.get("theme_counts"), dict) else {}
        selected_theme_count = sum(int(theme_counts.get(theme, 0) or 0) for theme in theme_keys)
        if theme_keys and selected_theme_count == 0:
            continue
        event_score = _as_float(row.get("event_score")) or 0.0
        theme_score = _as_float(row.get("theme_score")) or 0.0
        concentration_bonus = 0.6 * selected_theme_count
        earnings_bonus = 0.25 * int(theme_counts.get("earnings", 0) or 0)
        score = round(event_score + 0.5 * theme_score + concentration_bonus + earnings_bonus, 4)
        ranked.append(
            {
                "symbol": symbol,
                "score": score,
                "event_score": round(event_score, 4),
                "theme_score": round(theme_score, 4),
                "themes": {theme: int(theme_counts.get(theme, 0) or 0) for theme in theme_keys if int(theme_counts.get(theme, 0) or 0) > 0},
                "research_tags": list(row.get("research_tags", [])) if isinstance(row.get("research_tags"), list) else [],
                "latest_headline": str(row.get("latest_headline", ""))[:240],
            }
        )
    ranked.sort(key=lambda item: (-item["score"], item["symbol"]))
    return ranked


def build_experiment_plan(candidates: list[dict[str, Any]], market: dict[str, Any], *, asof: str) -> list[dict[str, Any]]:
    strategies = strategy_templates_for_market(market)
    experiments: list[dict[str, Any]] = []
    for basket in candidates:
        symbols = [row["symbol"] for row in basket.get("symbols", []) if row.get("symbol")]
        if not symbols:
            continue
        for strategy in strategies:
            experiment_id = f"{asof.replace('-', '')}_{basket['basket_id']}_{strategy['strategy']}"
            runner_strategy = strategy.get("runner_strategy", strategy["strategy"])
            experiments.append(
                {
                    "experiment_id": experiment_id,
                    "status": "READY_FOR_BACKTEST",
                    "basket_id": basket["basket_id"],
                    "strategy": strategy["strategy"],
                    "runner_strategy": runner_strategy,
                    "rationale": strategy["rationale"],
                    "symbols": symbols,
                    "command": [
                        "./build/backtest_runner",
                        "--config=config.yaml",
                        f"--strategy={runner_strategy}",
                        f"--replay={DEFAULT_REPLAY}",
                        f"--out-dir=data/analytics/backtests/{experiment_id}",
                    ],
                    "acceptance": strategy["acceptance"],
                }
            )
    return experiments


def build_promotion_gate(
    candidates: list[dict[str, Any]],
    experiments: list[dict[str, Any]],
    market: dict[str, Any],
    *,
    asof: str,
) -> dict[str, Any]:
    candidate_count = sum(int(basket.get("symbol_count", 0) or 0) for basket in candidates)
    ready_experiments = sum(1 for experiment in experiments if experiment.get("status") == "READY_FOR_BACKTEST")
    return {
        "asof_date": asof,
        "status": "RESEARCH_ONLY",
        "paper_enable_allowed": False,
        "candidate_count": candidate_count,
        "ready_experiment_count": ready_experiments,
        "market_context": {
            "flow_bias": market.get("flow_bias", ""),
            "macro_bias": market.get("macro_bias", ""),
        },
        "promotion_requirements": [
            "Run all generated experiment plans on approved replay datasets.",
            "Require positive net PnL after costs, Sharpe >= 1.0, and max drawdown within configured tolerance.",
            "Require repeatability across at least 3 non-overlapping replay windows before paper consideration.",
            "Human review required before any config.yaml or paper-mode promotion.",
        ],
        "review_note": "This file is advisory only. It does not mutate execution config or activate strategies.",
    }


def build_quality_blocked_payload(feature_store: dict[str, Any], quality_report: dict[str, Any] | None) -> dict[str, Any]:
    asof = str(feature_store.get("asof_date") or datetime.now(IST).date().isoformat())
    market = feature_store.get("market_features", {}) if isinstance(feature_store.get("market_features"), dict) else {}
    gate = quality_gate_summary(quality_report)
    return {
        "asof_date": asof,
        "ts_ns": time.time_ns(),
        "source_feature_store_date": feature_store.get("asof_date", ""),
        "market_context": market,
        "candidate_baskets": [],
        "experiment_plan": [],
        "promotion_gate": {
            "asof_date": asof,
            "status": "BLOCKED_DATA_QUALITY",
            "paper_enable_allowed": False,
            "candidate_count": 0,
            "ready_experiment_count": 0,
            "market_context": {
                "flow_bias": market.get("flow_bias", ""),
                "macro_bias": market.get("macro_bias", ""),
            },
            "data_quality_gate": gate,
            "promotion_requirements": [
                "Collect a full uninterrupted market session before alpha generation.",
                "Require data_quality classification RESEARCH_CLEAN.",
                "Do not use OPS_ONLY, PARTIAL, or REJECTED sessions for alpha training or promotion.",
                "Human review required before any paper-mode promotion.",
            ],
            "review_note": "Alpha candidate generation was blocked because the input session failed the data-quality gate.",
        },
    }


def strategy_templates_for_market(market: dict[str, Any]) -> list[dict[str, Any]]:
    flow_bias = str(market.get("flow_bias", "")).upper()
    macro_bias = str(market.get("macro_bias", "")).upper()
    templates = [
        {
            "strategy": "momentum_intraday",
            "rationale": "Evaluate event-heavy names for intraday continuation after filings and attention spikes.",
            "acceptance": {"sharpe_min": 1.0, "win_rate_min": 0.45, "max_drawdown_paise_max": 500000},
        },
        {
            "strategy": "statistical_arbitrage_pairs",
            "runner_strategy": "stat_arb_pairs",
            "rationale": "Screen ranked symbols for mean-reversion and co-movement dislocations after information shocks.",
            "acceptance": {"sharpe_min": 1.0, "win_rate_min": 0.5, "max_drawdown_paise_max": 400000},
        },
    ]
    if flow_bias in {"ACCUMULATION", "DISTRIBUTION"}:
        templates.append(
                {
                    "strategy": "cash_futures_arbitrage",
                    "runner_strategy": "cash_futures_arbitrage",
                    "rationale": f"Test basis behavior under institutional flow regime {flow_bias}.",
                    "acceptance": {"sharpe_min": 0.8, "win_rate_min": 0.55, "max_drawdown_paise_max": 300000},
                }
        )
    if macro_bias in {"WATCH", "RISK_OFF"}:
        templates.append(
                {
                    "strategy": "nifty_banknifty_options_market_making",
                    "runner_strategy": "options_market_making",
                    "rationale": f"Stress option research ideas under macro regime {macro_bias} before any paper-mode discussion.",
                    "acceptance": {"sharpe_min": 0.7, "win_rate_min": 0.5, "max_drawdown_paise_max": 250000},
                }
        )
    return templates


def basket_objective(category: str, market: dict[str, Any]) -> str:
    flow = market.get("flow_bias", "UNKNOWN")
    macro = market.get("macro_bias", "UNKNOWN")
    if category == "event_driven":
        return f"Capture high-impact corporate-event candidates under flow={flow}, macro={macro}."
    if category == "earnings_attention":
        return "Focus earnings and investor-attention names that may support continuation or post-event reversal tests."
    return "Maintain a broad benchmark basket for cross-sectional comparison and false-positive control."


def selection_rule_text(category: str, themes: tuple[str, ...]) -> str:
    if not themes:
        return f"Top-ranked symbols by event-score composite for {category}."
    return f"Top-ranked symbols with at least one of: {', '.join(themes)}."


def write_candidate_pipeline(
    payload: dict[str, Any],
    *,
    lake: DataLakeWriter | None = None,
    analytics_root: Path = Path("research/data/analytics/research"),
    proposal_root: Path = Path("intelligence/agents/proposals/alpha_candidates"),
    signal_path: Path = Path("intelligence/agents/signals/research_alpha_candidates.json"),
) -> CandidatePipelineWriteResult:
    lake = lake or DataLakeWriter()
    date_key = str(payload.get("asof_date", "")).replace("-", "") or datetime.now(IST).strftime("%Y%m%d")
    candidates_path = analytics_root / f"alpha_candidates_{date_key}.json"
    experiments_path = analytics_root / f"alpha_experiment_plan_{date_key}.json"
    promotion_gate_path = proposal_root / f"promotion_gate_{date_key}.json"
    write_atomic_json(candidates_path, {"asof_date": payload["asof_date"], "candidate_baskets": payload["candidate_baskets"], "market_context": payload["market_context"]})
    write_atomic_json(experiments_path, {"asof_date": payload["asof_date"], "experiment_plan": payload["experiment_plan"]})
    write_atomic_json(promotion_gate_path, payload["promotion_gate"])
    write_atomic_json(signal_path, payload)
    candidates_write = lake.write_json("features/alpha_candidate_baskets", payload["candidate_baskets"], name=f"snapshot_{date_key}")
    experiments_write = lake.write_json("features/alpha_experiment_plan", payload["experiment_plan"], name=f"snapshot_{date_key}")
    promotion_write = lake.write_json("features/alpha_promotion_gate", payload["promotion_gate"], name=f"snapshot_{date_key}")
    return CandidatePipelineWriteResult(
        candidates_path=candidates_path,
        experiments_path=experiments_path,
        promotion_gate_path=promotion_gate_path,
        signal_path=signal_path,
        candidates_write=candidates_write,
        experiments_write=experiments_write,
        promotion_write=promotion_write,
    )


def build_from_latest_feature_store(
    *,
    max_per_bucket: int = 25,
    require_clean_data: bool = True,
) -> tuple[dict[str, Any], CandidatePipelineWriteResult]:
    feature_store = load_latest_feature_store()
    if not feature_store:
        raise FileNotFoundError("No alpha feature store artifact found under research/data/analytics/research.")
    quality_report = load_quality_report(str(feature_store.get("asof_date", "")))
    if require_clean_data and not quality_allows_alpha(quality_report):
        payload = build_quality_blocked_payload(feature_store, quality_report)
        return payload, write_candidate_pipeline(payload)
    payload = build_candidate_pipeline(feature_store, max_per_bucket=max_per_bucket)
    return payload, write_candidate_pipeline(payload)


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).strip().replace(",", ""))
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate review-only alpha candidates and backtest experiment plans.")
    parser.add_argument("--max-per-bucket", type=int, default=25)
    parser.add_argument("--allow-dirty-data", action="store_true", help="Bypass the session data-quality gate for diagnostics only.")
    args = parser.parse_args(argv)
    payload, writes = build_from_latest_feature_store(
        max_per_bucket=max(1, args.max_per_bucket),
        require_clean_data=not args.allow_dirty_data,
    )
    status = "OK" if payload.get("promotion_gate", {}).get("status") != "BLOCKED_DATA_QUALITY" else "BLOCKED_DATA_QUALITY"
    print(
        json.dumps(
            {
                "status": status,
                "asof_date": payload["asof_date"],
                "candidate_baskets": len(payload["candidate_baskets"]),
                "experiments": len(payload["experiment_plan"]),
                "candidates_path": str(writes.candidates_path),
                "experiments_path": str(writes.experiments_path),
                "promotion_gate_path": str(writes.promotion_gate_path),
                "signal_path": str(writes.signal_path),
            },
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
