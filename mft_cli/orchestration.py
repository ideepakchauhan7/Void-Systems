"""Bounded Phase 5 workflow, agent and pipeline adapters."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from intelligence.agents.shared.strategy_capability import is_constructible

from .context import Context
from .lifecycle import LifecycleService
from .output import SECRET_VALUE, redact
from .runs import RUN_ID_RE, sha256_file
from .services import SystemService, check


@dataclass(frozen=True)
class AgentSpec:
    name: str
    path: str
    description: str
    test_artifacts: tuple[str, ...]


AGENTS = {
    spec.name: spec for spec in (
        AgentSpec("alpha_candidate_ranker", "intelligence/agents/research/alpha_candidate_ranker.py",
                  "Rank the existing evidence pool in test mode; quality gates remain authoritative.",
                  ("intelligence/agents/proposals/ranked_candidates.json",)),
        AgentSpec("firm_state_agent", "intelligence/agents/governance/firm_state_agent.py",
                  "Build the advisory firm-state briefing from local read-only snapshots.",
                  ("intelligence/agents/governance/morning_briefing.json",)),
        AgentSpec("instrument_universe_agent", "intelligence/agents/research/instrument_universe_agent.py",
                  "Smoke-test structural universe generation; config apply is never passed.",
                  ("research/data/universe/approved_trading_universe_latest.json",
                   "intelligence/agents/proposals/")),
        AgentSpec("paper_universe_tuner", "intelligence/agents/research/paper_universe_tuner.py",
                  "Build a review-only paper-scope artifact; config apply is never passed.",
                  ("intelligence/agents/signals/paper_strategy_scope.json",)),
    )
}

WORKFLOWS = {
    "research_to_paper": {
        "description": "Preflight the research-to-paper path and stop at unavailable or failed evidence gates.",
        "stages": ["config", "data_quality", "research_evidence", "backtest_and_risk", "paper_approval"],
        "terminal_action": "review_only",
    },
    "paper_to_live": {
        "description": "Assemble promotion evidence for human review; never starts live execution.",
        "stages": ["paper_evidence", "risk_and_execution", "human_approval", "live_control"],
        "terminal_action": "review_only",
    },
}

PIPELINES = {
    "research_data": {
        "description": "Legacy research-data pipeline; local and bounded network collector stages are isolated run-locally.",
        "entrypoint": "infrastructure/ops/scripts/research_data_pipeline.sh",
        "adapter": "run_local_stage",
    },
    "candidate_research": {
        "description": "Build review-only candidate baskets and experiment plans in the MFT run directory.",
        "entrypoint": "infrastructure/ops/scripts/research_candidate_pipeline.sh",
        "adapter": "run_local",
    },
}

DEBATE_ROLES = {
    "data-engineer": "alternative_data_agent",
    "quant-researcher": "alpha_research_agent",
    "strategy-reviewer": "alpha_candidate_ranker",
    "risk-manager": "market_risk_agent",
    "execution-engineer": "order_gateway_monitor_agent",
    "market-microstructure-analyst": "fill_analysis_agent",
    "devils-advocate": "anomaly_detection_agent",
}


def _read_json(path: Path) -> dict | None:
    if path.is_symlink() or not path.is_file():
        return None
    def reject_constant(value: str) -> None:
        raise ValueError(f"invalid JSON constant: {value}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    except (OSError, ValueError, UnicodeError):
        return None
    return value if isinstance(value, dict) else None


def _finite_tree(value: object) -> bool:
    if type(value) is float:
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_finite_tree(item) for item in value.values())
    if isinstance(value, list):
        return all(_finite_tree(item) for item in value)
    return True


def _write(ctx: Context, filename: str, payload: dict) -> Path:
    path = ctx.run_dir / filename
    with path.open("x", encoding="utf-8") as handle:
        json.dump(redact(payload), handle, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    return path


class OrchestrationService:
    def __init__(self, system: SystemService, lifecycle: LifecycleService) -> None:
        self.system = system
        self.lifecycle = lifecycle

    def workflows(self, ctx: Context, action: str, args: object) -> dict:
        if action == "list":
            return {"status": "PASS", "data": {"workflows": [
                {"name": name, **spec} for name, spec in WORKFLOWS.items()]}}
        name = getattr(args, "name", None)
        if action in {"show", "plan"}:
            spec = WORKFLOWS.get(name)
            if spec is None:
                return {"status": "UNAVAILABLE", "checks": {"workflow": check("UNAVAILABLE", "unknown workflow")}}
            return {"status": "PASS", "data": {"name": name, **spec,
                "execution": "preflight and review only; deployment controls are not part of a workflow"}}
        if action == "run":
            if ctx.dry_run:
                return self.workflows(ctx, "plan", args)
            if name not in WORKFLOWS:
                return {"status": "UNAVAILABLE", "checks": {"workflow": check("UNAVAILABLE", "unknown workflow")}}
            strategy = getattr(args, "strategy", None)
            if not isinstance(strategy, str) or not re.fullmatch(r"[A-Za-z0-9_]+", strategy):
                return {"status": "BLOCKED", "checks": {"strategy": check("BLOCKED", "a valid --strategy is required")}}
            if name == "paper_to_live":
                review = self.lifecycle.promotion(ctx, "review", strategy)
                stage_rows = [
                    {"name": "promotion_review", "status": review["status"], "detail": "assembled current review checks"},
                    {"name": "live_control", "status": "BLOCKED", "detail": "live controls are never invoked by workflows"},
                ]
                status = "BLOCKED"
            else:
                config = self.system.config.validate(ctx)
                quality = self.system._quality(ctx)
                constructible = is_constructible(strategy, paper_trade=True)
                stage_rows = [
                    {"name": "config", "status": config["status"], "detail": "local config validated"},
                    {"name": "data_quality", **quality},
                    {"name": "research_evidence", "status": "UNAVAILABLE",
                     "detail": "a complete run-local multi-stage adapter is not registered"},
                    {"name": "strategy_factory", "status": "PASS" if constructible else "BLOCKED",
                     "detail": "constructible strategy" if constructible else "strategy is not executable in the current engine factory"},
                    {"name": "paper_control", "status": "BLOCKED", "detail": "paper deployment is a separate operator control"},
                ]
                status = "BLOCKED" if config["status"] != "PASS" or quality["status"] != "PASS" or not constructible else "UNAVAILABLE"
            payload = {"workflow": name, "strategy": strategy, "status": status,
                "decision": "REVIEW_ONLY", "stages": stage_rows,
                "actions_taken": [], "orders_emitted": 0}
            path = _write(ctx, "workflow.json", payload)
            return {"status": status, "checks": {"workflow": check(status, "workflow preflight completed; no deployment controls invoked")},
                "data": payload, "artifacts": [str(path)]}
        return self._run_record(ctx, "workflow", action, args)

    def pipelines(self, ctx: Context, action: str, args: object) -> dict:
        name = getattr(args, "name", None)
        if action == "list":
            return {"status": "PASS", "data": {"pipelines": [
                {"name": key, **value, "mft_run_adapter": value["adapter"] != "unavailable"} for key, value in PIPELINES.items()]}}
        if action == "show":
            value = PIPELINES.get(name)
            if not value:
                return {"status": "UNAVAILABLE", "checks": {"pipeline": check("UNAVAILABLE", "unknown pipeline")}}
            source = ctx.root / value["entrypoint"]
            return {"status": "PASS", "data": {"name": name, **value,
                "entrypoint_exists": source.is_file(),
                "execution": ("in-process run-local adapter; legacy script is not invoked" if value["adapter"] == "run_local" else
                              "only the explicitly selected stage is isolated; legacy script is not invoked" if value["adapter"] == "run_local_stage" else
                              "preview only")}}
        if action == "run":
            value = PIPELINES.get(name)
            if not value:
                return {"status": "UNAVAILABLE", "checks": {"pipeline": check("UNAVAILABLE", "unknown pipeline")}}
            max_per_bucket = getattr(args, "max_per_bucket", 25)
            if name == "candidate_research" and getattr(args, "stage", None) is not None:
                return {"status": "BLOCKED", "checks": {"stage": check("BLOCKED", "--stage is only supported by research_data")}}
            if name == "candidate_research" and not 1 <= max_per_bucket <= 100:
                return {"status": "BLOCKED", "checks": {"max_per_bucket": check("BLOCKED", "--max-per-bucket must be between 1 and 100")}}
            if name == "candidate_research" and not ctx.dry_run:
                return self._run_candidate_pipeline(ctx, args)
            stage = getattr(args, "stage", None)
            research_data_stages = {"universe", "instrument_snapshot", "option_static_chains",
                                    "historical_ohlc", "alternative_research"}
            if name == "research_data" and stage in research_data_stages and not ctx.dry_run:
                return self._run_research_data_stage(ctx, stage, args)
            if name == "research_data" and stage not in (None, *research_data_stages):
                return {"status": "BLOCKED", "checks": {"stage": check("BLOCKED", "unsupported research_data stage")}}
            payload = {"pipeline": name, "entrypoint": value["entrypoint"],
                "status": "PASS" if ctx.dry_run else "UNAVAILABLE",
                "execution": "not_started" if ctx.dry_run else "unavailable",
                "detail": (f"preview only; selected stage={stage}" if ctx.dry_run and stage else
                           "preview only; full pipeline remains unavailable; select an isolated research_data stage" if ctx.dry_run and name == "research_data" else
                           "preview only" if ctx.dry_run else
                           "no stage selected; no run-local adapter for the full legacy pipeline, which writes canonical research artifacts" if name == "research_data" else
                           "no run-local adapter; the legacy pipeline writes canonical research artifacts")}
            path = _write(ctx, "pipeline.json", payload)
            return {"status": payload["status"], "checks": {"pipeline": check(payload["status"], payload["detail"])},
                "data": payload, "artifacts": [str(path)]}
        return self._run_record(ctx, "pipeline", action, args)

    def _snapshot_research_inputs(self, ctx: Context, run_root: Path, *, include_stats: bool) -> dict:
        source = ctx.root / "research/data/reference_data/instruments.json"
        stats_source = ctx.root / "research/data/market_data/stats.json"
        ctx.run_dir.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
        source.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
        if source.is_symlink() or not source.is_file() or source.stat().st_size > 32_000_000:
            raise ValueError("instrument reference is missing, linked, or exceeds 32 MB")
        raw = source.read_bytes()
        def reject_constant(value: str) -> None:
            raise ValueError(f"invalid JSON constant: {value}")
        instruments = json.loads(raw, parse_constant=reject_constant)
        if not _finite_tree(instruments):
            raise ValueError("instrument reference contains non-finite numbers")
        rows = instruments.get("instruments") if isinstance(instruments, dict) else instruments
        if not isinstance(rows, list) or len(rows) > 100_000:
            raise ValueError("instrument reference must contain at most 100,000 rows")
        keys = [row.get("instrument_key") for row in rows if isinstance(row, dict)]
        if len(keys) != len(rows) or any(not isinstance(key, str) or not key.strip() for key in keys):
            raise ValueError("instrument rows must each have an instrument_key")
        if len(set(keys)) != len(keys):
            raise ValueError("instrument reference contains duplicate instrument keys")

        input_dir = run_root / "input"
        input_dir.mkdir(parents=True, exist_ok=False)
        instrument_copy = input_dir / "instruments.json"
        instrument_copy.write_text(json.dumps(redact(instruments), allow_nan=False), encoding="utf-8")
        stats_copy = input_dir / "market_stats.json"
        stats_hash = None
        if include_stats and (stats_source.exists() or stats_source.is_symlink()):
            stats_source.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
            if stats_source.is_symlink() or not stats_source.is_file() or stats_source.stat().st_size > 32_000_000:
                raise ValueError("market stats input is linked or exceeds 32 MB")
            stats_raw = stats_source.read_bytes()
            stats = json.loads(stats_raw, parse_constant=reject_constant)
            if not isinstance(stats, dict) or not _finite_tree(stats):
                raise ValueError("market stats input is invalid")
            stats_copy.write_text(json.dumps(redact(stats), allow_nan=False), encoding="utf-8")
            stats_hash = hashlib.sha256(stats_raw).hexdigest()
        return {"source": source, "instrument_copy": instrument_copy,
                "instrument_hash": hashlib.sha256(raw).hexdigest(),
                "stats_source": stats_source if stats_hash else None,
                "stats_copy": stats_copy, "stats_hash": stats_hash}

    def _run_research_data_stage(self, ctx: Context, stage: str, args: object | None = None) -> dict:
        run_root = ctx.run_dir / "research_data"
        try:
            inputs = self._snapshot_research_inputs(ctx, run_root, include_stats=stage == "universe")

            research_root = str(Path(__file__).resolve().parents[1] / "research")
            if research_root not in sys.path:
                sys.path.insert(0, research_root)
            from data.research.universe_manager import UniverseManager

            manager = UniverseManager(
                inputs["instrument_copy"],
                run_root / "universe",
                run_root / "lake",
                run_root / "signals",
                inputs["stats_copy"],
            )
            stage_status = "PASS"
            network_accessed = False
            if stage == "universe":
                result = manager.build(max_tier_a=500, max_tier_b=5000, per_category_limit=100)
                summary = {"total_instruments": result.total_instruments,
                           "category_counts": result.category_counts, "tier_counts": result.tier_counts}
            elif stage == "instrument_snapshot":
                from data.research.collectors import InstrumentSnapshotCollector
                result = asyncio.run(InstrumentSnapshotCollector(manager, manager.lake).collect())
                summary = {"total_instruments": result.rows, "collector_status": result.status,
                           "dataset_path": Path(result.path).relative_to(ctx.root).as_posix()}
            elif stage == "option_static_chains":
                from data.research.collectors import OptionChainCollector
                result = asyncio.run(OptionChainCollector(manager, manager.lake).collect_static_chains())
                summary = {"chain_count": result.rows, "collector_status": result.status,
                           "dataset_path": Path(result.path).relative_to(ctx.root).as_posix()}
            elif stage == "historical_ohlc":
                from data.research.collectors import HistoricalOHLCCollector, UpstoxResearchClient
                keys = getattr(args, "instrument_key", []) if args is not None else []
                days = getattr(args, "days", 7) if args is not None else 7
                interval = getattr(args, "interval", "day") if args is not None else "day"
                if not isinstance(keys, list) or not 1 <= len(keys) <= 5 or len(set(keys)) != len(keys):
                    raise ValueError("historical_ohlc requires 1–5 unique --instrument-key values")
                if type(days) is not int or not 1 <= days <= 7:
                    raise ValueError("--days must be between 1 and 7")
                if interval not in {"day", "1minute", "30minute"}:
                    raise ValueError("unsupported historical candle interval")
                available_keys = {str(row.get("instrument_key")) for row in manager.load_instruments() if isinstance(row, dict)}
                if any(not isinstance(key, str) or key not in available_keys for key in keys):
                    raise ValueError("each historical instrument key must exist in the snapshotted reference")
                client = UpstoxResearchClient()
                network_accessed = client.available()
                result = asyncio.run(HistoricalOHLCCollector(client, manager.lake).collect(
                    keys, interval=interval, days=days, concurrency=2))
                stage_status = "PASS" if result.status == "OK" else "BLOCKED"
                summary = {"row_count": result.rows, "collector_status": result.status,
                           "dataset_path": Path(result.path).relative_to(ctx.root).as_posix() if result.path else None,
                           "instrument_keys": keys, "interval": interval, "days": days}
            else:
                from data.research.collectors import AlternativeResearchCollector
                include_keys = getattr(args, "instrument_key", []) if args is not None else []
                days = getattr(args, "days", 7) if args is not None else 7
                interval = getattr(args, "interval", "day") if args is not None else "day"
                index_symbol = getattr(args, "index_symbol", "NIFTY") if args is not None else "NIFTY"
                equity_symbol = getattr(args, "equity_symbol", "RELIANCE") if args is not None else "RELIANCE"
                include_news = bool(getattr(args, "include_news", False)) if args is not None else False
                include_fii_dii = bool(getattr(args, "include_fii_dii", False)) if args is not None else False
                if include_keys or days != 7 or interval != "day":
                    raise ValueError("historical-only options cannot be used with alternative_research")
                collectors = AlternativeResearchCollector(
                    manager.lake, index_option_symbols=[index_symbol], equity_option_symbols=[equity_symbol],
                    fii_dii_enabled=include_fii_dii, news_enabled=include_news)
                results = asyncio.run(collectors.collect())
                network_accessed = True
                successful = [item for item in results if item.status in {"OK", "RAW", "EMPTY"}]
                stage_status = "PASS" if len(successful) == len(results) else "WARN" if successful else "BLOCKED"
                summary = {"collector_count": len(results), "successful_collectors": len(successful),
                           "collector_statuses": [{"name": item.name, "status": item.status, "rows": item.rows}
                                                  for item in results],
                           "index_symbol": index_symbol, "equity_symbol": equity_symbol,
                           "include_news": include_news, "include_fii_dii": include_fii_dii}
            generated = [path for path in run_root.rglob("*") if path.is_file() and not path.is_symlink()]
            for path in generated:
                path.resolve(strict=True).relative_to(ctx.run_dir.resolve(strict=True))
            payload = {
                "pipeline": "research_data", "stage": stage, "status": stage_status,
                "execution": "completed", "review_only": True,
                "source_instruments": inputs["source"].relative_to(ctx.root).as_posix(),
                "source_instruments_sha256": inputs["instrument_hash"],
                "source_market_stats": inputs["stats_source"].relative_to(ctx.root).as_posix() if inputs["stats_source"] else None,
                "source_market_stats_sha256": inputs["stats_hash"], **summary,
                "artifact_paths": [path.relative_to(ctx.run_dir).as_posix() for path in generated],
                "network_accessed": network_accessed, "alpha_allowed": False,
                "paper_enable_allowed": False, "orders_emitted": 0,
                "detail": ("run-local instrument universe built; remaining pipeline stages were not run"
                           if stage == "universe" else
                           "run-local instrument snapshot written; remaining pipeline stages were not run"
                           if stage == "instrument_snapshot" else
                           "run-local static option chains written; no network collectors or remaining pipeline stages were run"
                           if stage == "option_static_chains" else
                           "bounded historical collector completed; output is run-local and review-only"
                           if stage == "historical_ohlc" else
                           "bounded alternative-data collectors completed; output is run-local and review-only"),
            }
            record_path = _write(ctx, "pipeline.json", payload)
            artifacts = [str(path) for path in generated] + [str(record_path)]
            return {"status": stage_status, "checks": {"pipeline": check(stage_status, payload["detail"])},
                "data": payload, "artifacts": artifacts}
        except Exception as exc:
            status = "BLOCKED" if isinstance(exc, ValueError) else "FAILED"
            detail = str(exc)[:240] if status == "BLOCKED" else "run-local research-data stage failed"
            payload = {"pipeline": "research_data", "stage": stage, "status": status,
                "execution": "not_completed", "detail": detail, "network_accessed": False,
                "alpha_allowed": False, "paper_enable_allowed": False, "orders_emitted": 0}
            try:
                record_path = _write(ctx, "pipeline.json", payload)
            except OSError:
                record_path = None
            return {"status": status, "checks": {"pipeline": check(status, detail)},
                "data": payload, "artifacts": [str(record_path)] if record_path else []}

    def _run_candidate_pipeline(self, ctx: Context, args: object) -> dict:
        feature_root = ctx.root / "research/data/analytics/research"
        if feature_root.is_symlink() or not feature_root.is_dir():
            return {"status": "UNAVAILABLE", "checks": {"feature_store": check("UNAVAILABLE", "canonical feature-store directory unavailable")}}
        try:
            ctx.run_dir.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
            feature_root.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
        except (OSError, ValueError):
            return {"status": "BLOCKED", "checks": {"paths": check("BLOCKED", "pipeline input or output escapes the repository root")}}
        try:
            feature_files = sorted(
                (path for path in feature_root.glob("alpha_feature_store_*.json") if not path.is_symlink()),
                key=lambda path: path.stat().st_mtime_ns,
            )
            feature_path = feature_files[-1] if feature_files else None
            if feature_path is None or feature_path.stat().st_size > 32_000_000:
                return {"status": "UNAVAILABLE", "checks": {"feature_store": check("UNAVAILABLE", "no bounded feature-store input found")}}
            feature_store = _read_json(feature_path)
        except OSError:
            feature_store = None
            feature_path = None
        if not isinstance(feature_store, dict):
            return {"status": "UNAVAILABLE", "checks": {"feature_store": check("UNAVAILABLE", "latest feature-store input missing or invalid")}}
        if not _finite_tree(feature_store):
            return {"status": "BLOCKED", "checks": {"feature_store": check("BLOCKED", "feature-store contains non-finite numeric values")}}
        asof = feature_store.get("asof_date")
        if not isinstance(asof, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", asof):
            return {"status": "BLOCKED", "checks": {"feature_store": check("BLOCKED", "feature-store date is missing or invalid")}}
        try:
            if date.fromisoformat(asof).isoformat() != asof:
                raise ValueError
        except ValueError:
            return {"status": "BLOCKED", "checks": {"feature_store": check("BLOCKED", "feature-store date is invalid")}}
        if not isinstance(feature_store.get("symbol_features"), list) or not isinstance(feature_store.get("market_features", {}), dict):
            return {"status": "BLOCKED", "checks": {"feature_store": check("BLOCKED", "feature-store schema is invalid")}}
        symbol_rows = feature_store["symbol_features"]
        if len(symbol_rows) > 100_000:
            return {"status": "BLOCKED", "checks": {"feature_store": check("BLOCKED", "feature-store row limit exceeded")}}
        for row in symbol_rows:
            if not isinstance(row, dict):
                continue
            for key in ("event_score", "theme_score"):
                value = row.get(key)
                if value in (None, ""):
                    continue
                try:
                    score = float(str(value).strip().replace(",", ""))
                except ValueError:
                    continue
                if not math.isfinite(score):
                    return {"status": "BLOCKED", "checks": {"feature_store": check("BLOCKED", "feature-store scores must be finite")}}

        # Import the established research functions without changing the working
        # tree's canonical outputs. All destinations below are explicit run paths.
        research_root = str(Path(__file__).resolve().parents[1] / "research")
        if research_root not in sys.path:
            sys.path.insert(0, research_root)
        from data.research.candidate_pipeline import (
            build_candidate_pipeline, build_quality_blocked_payload, write_candidate_pipeline,
        )
        from data.research.data_lake import DataLakeWriter
        from data.research.data_quality_gate import quality_allows_alpha

        quality_root = ctx.root / "research/data/analytics/research"
        quality_path = quality_root / f"data_quality_{asof.replace('-', '')}.json"
        input_quality = _read_json(quality_path)
        signal_paths = (
            ctx.root / "intelligence/agents/signals/research_data_quality.json",
            ctx.root / "intelligence/agents/signals/research_historical_data_quality_days_1.json",
        )
        signals_valid = True
        for path in signal_paths:
            try:
                path.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
            except (OSError, ValueError):
                signals_valid = False
                break
            row = _read_json(path)
            if row is None or not _finite_tree(row):
                signals_valid = False
                break
        governing_quality = (self.system._quality(ctx) if signals_valid else
                             check("UNAVAILABLE", "governing quality signal missing, invalid, non-finite, or outside the repository"))
        if governing_quality["status"] != "PASS":
            quality_report = {
                "classification": "GOVERNING_SIGNAL_UNAVAILABLE" if governing_quality["status"] == "UNAVAILABLE" else "GOVERNING_SIGNAL_BLOCKED",
                "alpha_allowed": False,
                "reason": governing_quality["detail"],
                "notes": ["MFT requires both current governing data-quality signals to permit alpha generation."],
            }
        elif input_quality is not None and not _finite_tree(input_quality):
            quality_report = {
                "classification": "REJECTED", "alpha_allowed": False,
                "reason": "Date-matched data-quality report contains non-finite values.",
                "notes": ["Only a valid RESEARCH_CLEAN report permits candidate generation."],
            }
        elif not quality_allows_alpha(input_quality):
            quality_report = input_quality or {
                "classification": "REJECTED", "alpha_allowed": False,
                "reason": "No data-quality report found for the feature-store date.",
                "notes": ["A date-matched RESEARCH_CLEAN report is required for candidate generation."],
            }
        else:
            quality_report = None

        max_per_bucket = getattr(args, "max_per_bucket", 25)
        if not 1 <= max_per_bucket <= 100:
            return {"status": "BLOCKED", "checks": {"max_per_bucket": check("BLOCKED", "--max-per-bucket must be between 1 and 100")}}
        try:
            if quality_report is not None:
                payload = build_quality_blocked_payload(feature_store, quality_report)
            else:
                payload = build_candidate_pipeline(feature_store, max_per_bucket=max_per_bucket)
                for experiment in payload.get("experiment_plan", []):
                    runner = experiment.get("runner_strategy") or experiment.get("strategy")
                    if not is_constructible(str(runner), paper_trade=True):
                        experiment["status"] = "UNAVAILABLE_ENGINE_FACTORY"
                        experiment.pop("command", None)
                promotion = payload.get("promotion_gate")
                if isinstance(promotion, dict):
                    promotion["ready_experiment_count"] = sum(
                        row.get("status") == "READY_FOR_BACKTEST" for row in payload.get("experiment_plan", []))
            payload = redact(payload)
            lake = DataLakeWriter(ctx.run_dir / "lake")
            writes = write_candidate_pipeline(
                payload,
                lake=lake,
                analytics_root=ctx.run_dir / "analytics",
                proposal_root=ctx.run_dir / "proposals",
                signal_path=ctx.run_dir / "signals/research_alpha_candidates.json",
            )
        except (OSError, ValueError, TypeError, RuntimeError):
            return {"status": "FAILED", "checks": {"pipeline": check("FAILED", "run-local candidate adapter failed")}}

        artifacts = [
            writes.candidates_path, writes.experiments_path, writes.promotion_gate_path, writes.signal_path,
            writes.candidates_write.path, writes.experiments_write.path, writes.promotion_write.path,
            lake.catalog_db, lake.catalog_root / "manifest.jsonl",
        ]
        artifacts = [str(path) for path in artifacts if path.is_file() and not path.is_symlink()]
        blocked = payload.get("promotion_gate", {}).get("status") == "BLOCKED_DATA_QUALITY"
        unsupported = sum(1 for row in payload.get("experiment_plan", []) if row.get("status") == "UNAVAILABLE_ENGINE_FACTORY")
        candidate_count = sum(int(row.get("symbol_count", 0) or 0) for row in payload.get("candidate_baskets", []))
        status = "BLOCKED" if blocked else "WARN" if unsupported or candidate_count == 0 else "PASS"
        detail = ("candidate generation blocked by data quality; blocked report saved run-locally" if blocked else
                  f"review-only outputs saved run-locally; {unsupported} experiment strategies are unsupported by the engine factory" if unsupported else
                  "no candidates were produced from the feature-store input" if candidate_count == 0 else
                  "review-only candidate and experiment artifacts saved run-locally")
        record = {
            "pipeline": "candidate_research", "entrypoint": PIPELINES["candidate_research"]["entrypoint"],
            "status": status, "execution": "completed", "review_only": True,
            "data_quality_status": "BLOCKED" if blocked else "PASS",
            "source_feature_store": feature_path.relative_to(ctx.root).as_posix(),
            "source_feature_store_sha256": sha256_file(feature_path), "asof_date": asof,
            "candidate_baskets": len(payload.get("candidate_baskets", [])),
            "candidate_count": candidate_count,
            "experiment_count": len(payload.get("experiment_plan", [])),
            "unsupported_engine_experiments": unsupported,
            "paper_enable_allowed": False, "orders_emitted": 0,
            "detail": detail,
        }
        record_path = _write(ctx, "pipeline.json", record)
        return {"status": status, "checks": {"pipeline": check(status, detail)},
            "data": record, "artifacts": [str(record_path), *artifacts]}

    def agents(self, ctx: Context, action: str, args: object) -> dict:
        if action == "registry_validate":
            invalid = []
            for spec in AGENTS.values():
                path = ctx.root / spec.path
                if path.is_symlink() or not path.is_file():
                    invalid.append({"agent": spec.name, "reason": "source missing or symlink"})
                    continue
                try:
                    source = path.read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    invalid.append({"agent": spec.name, "reason": "source unreadable"})
                    continue
                if 'add_argument("--test"' not in source:
                    invalid.append({"agent": spec.name, "reason": "no explicit --test option"})
            return {"status": "PASS" if not invalid else "BLOCKED",
                "checks": {"registry": check("PASS" if not invalid else "BLOCKED", f"{len(AGENTS) - len(invalid)}/{len(AGENTS)} test adapters valid")},
                "data": {"registered": len(AGENTS), "invalid": invalid}}
        if action == "debate":
            return self._debate(ctx, args)
        name = getattr(args, "agent", None)
        spec = AGENTS.get(name)
        if action == "list":
            return {"status": "PASS", "data": {"agents": [
                {"name": row.name, "source": row.path, "test_supported": True,
                 "test_artifacts": list(row.test_artifacts), "description": row.description}
                for row in AGENTS.values()]}}
        if not spec:
            return {"status": "UNAVAILABLE", "checks": {"agent": check("UNAVAILABLE", "agent is not in the audited CLI registry")}}
        if action == "show":
            return {"status": "PASS", "data": {"name": spec.name, "source": spec.path,
                "test_supported": True, "test_artifacts": list(spec.test_artifacts),
                "description": spec.description, "real_run_supported": False}}
        if action == "status":
            path = ctx.root / "intelligence/agents/logs" / f"{spec.name}.jsonl"
            return self._agent_log_status(path, spec.name)
        if action == "logs":
            tail = getattr(args, "tail", 50)
            if not 1 <= tail <= 200:
                return {"status": "BLOCKED", "checks": {"tail": check("BLOCKED", "--tail must be between 1 and 200")}}
            path = ctx.root / "intelligence/agents/logs" / f"{spec.name}.jsonl"
            rows = self._agent_log_rows(path, tail)
            if rows is None:
                return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "agent log missing or unreadable")}}
            return {"status": "PASS", "data": {"agent": spec.name, "path": str(path), "rows": rows}}
        if action == "run":
            if not getattr(args, "test", False):
                return {"status": "BLOCKED", "checks": {"mode": check("BLOCKED", "agent execution is test-only; pass --test")}}
            if ctx.dry_run:
                return {"status": "PASS", "data": {"agent": name, "execution": "not_started",
                    "mode": "AGENT_TEST_MODE", "shared_artifacts_may_change": list(spec.test_artifacts)}}
            if not getattr(args, "allow_shared_artifacts", False):
                return {"status": "BLOCKED", "checks": {"artifacts": check("BLOCKED", "pass --allow-shared-artifacts to acknowledge agent-owned output files")}}
            if not 1 <= args.timeout_sec <= 300:
                return {"status": "BLOCKED", "checks": {"timeout": check("BLOCKED", "--timeout-sec must be between 1 and 300")}}
            script = ctx.root / spec.path
            if script.is_symlink() or not script.is_file():
                return {"status": "UNAVAILABLE", "checks": {"agent": check("UNAVAILABLE", "registered entry point missing")}}
            env = {**os.environ, "AGENT_TEST_MODE": "true"}
            paths = [str(ctx.root / "intelligence"), str(ctx.root / "research"), str(ctx.root / "infrastructure")]
            if env.get("PYTHONPATH"):
                paths.append(env["PYTHONPATH"])
            env["PYTHONPATH"] = os.pathsep.join(paths)
            try:
                completed = subprocess.run([str(ctx.root / ".venv/bin/python"), str(script), "--test"],
                    cwd=ctx.root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    check=False, timeout=args.timeout_sec)
                status = "PASS" if completed.returncode == 0 else "FAILED"
                detail = "safe test invocation completed" if status == "PASS" else "agent test returned nonzero"
                returncode = completed.returncode
            except subprocess.TimeoutExpired:
                status, detail, returncode = "FAILED", "agent test timed out and was terminated", None
            except OSError:
                status, detail, returncode = "UNAVAILABLE", "agent test could not start", None
            payload = {"agent": name, "status": status, "mode": "AGENT_TEST_MODE",
                "returncode": returncode, "detail": detail, "orders_emitted": 0,
                "shared_artifacts_may_change": list(spec.test_artifacts)}
            path = _write(ctx, "agent_run.json", payload)
            return {"status": status, "checks": {"agent_test": check(status, detail)},
                "data": payload, "artifacts": [str(path)]}
        return {"status": "UNAVAILABLE", "checks": {"agent": check("UNAVAILABLE", "unsupported agent action")}}

    def _debate(self, ctx: Context, args: object) -> dict:
        topic = getattr(args, "topic", "")
        roles = [item.strip() for item in getattr(args, "agents", "").split(",") if item.strip()]
        if not isinstance(topic, str) or not topic.strip() or len(topic) > 4000:
            return {"status": "BLOCKED", "checks": {"topic": check("BLOCKED", "provide a topic of 1–4000 characters")}}
        if SECRET_VALUE.search(topic):
            return {"status": "BLOCKED", "checks": {"topic": check("BLOCKED", "topic appears to contain a credential; remove it before debate")}}
        if len(roles) < 2 or len(roles) > 5 or len(set(roles)) != len(roles) or any(role not in DEBATE_ROLES for role in roles):
            return {"status": "BLOCKED", "checks": {"agents": check("BLOCKED", "choose 2–5 unique registered roles")}}
        if not 5 <= args.timeout_sec <= 300:
            return {"status": "BLOCKED", "checks": {"timeout": check("BLOCKED", "--timeout-sec must be between 5 and 300")}}
        if ctx.dry_run:
            return {"status": "PASS", "data": {"topic": topic, "agents": roles, "execution": "not_started",
                "model_routes": [DEBATE_ROLES[role] for role in roles], "review_only": True}}
        transcript = {"topic": topic, "agents": roles, "status": "RUNNING", "review_only": True,
            "orders_emitted": 0, "rounds": [], "consensus": None, "unresolved_disagreements": []}
        try:
            rows = asyncio.run(self._run_debate(topic, roles, args.timeout_sec))
            transcript.update(rows)
            status = "PASS"
            detail = "local model debate completed; recommendation is advisory"
        except (asyncio.TimeoutError, OSError, RuntimeError, ValueError):
            status = "UNAVAILABLE"
            detail = "local model debate unavailable or timed out; partial transcript retained"
        transcript["status"] = status
        path = _write(ctx, "debate.json", transcript)
        return {"status": status, "checks": {"debate": check(status, detail)},
            "data": {"topic": topic, "agents": roles, "review_only": True, "recommendation": transcript.get("recommendation")},
            "artifacts": [str(path)]}

    @staticmethod
    async def _run_debate(topic: str, roles: list[str], timeout: int) -> dict:
        from agents.shared.models.model_router import ModelRouter

        router = ModelRouter()
        old_memory = {}
        for route in set(DEBATE_ROLES[role] for role in roles) | {"orchestrator"}:
            config = router.config.get(route)
            if not config or config.get("provider") != "ollama" or not config.get("model"):
                raise ValueError("local route unavailable")
            old_memory[route] = config.get("use_memory")
            config["use_memory"] = False
        deadline = time.monotonic() + timeout

        async def ask(route: str, prompt: str, data: dict) -> str:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError
            answer = await asyncio.wait_for(router.call(route, prompt, data), timeout=remaining)
            answer = str(answer).strip()[:5000]
            if not answer:
                raise RuntimeError("empty local model response")
            return answer

        try:
            rounds = []
            proposals = {}
            for role in roles:
                route = DEBATE_ROLES[role]
                answer = await ask(route, "Give an initial evidence-based proposal. State assumptions and uncertainties. Advisory only.", {"topic": topic})
                proposals[role] = answer
                rounds.append({"round": "proposal", "role": role, "text": answer})
            critiques = {}
            for role in roles:
                route = DEBATE_ROLES[role]
                answer = await ask(route, "Critique the proposals, identify evidence gaps and counterarguments. Do not invent facts.",
                    {"topic": topic, "proposals": proposals})
                critiques[role] = answer
                rounds.append({"round": "critique", "role": role, "text": answer})
            rebuttals = {}
            for role in roles:
                route = DEBATE_ROLES[role]
                answer = await ask(route, "Respond to the strongest critique; revise your view where evidence warrants.",
                    {"topic": topic, "proposal": proposals[role], "critiques": critiques})
                rebuttals[role] = answer
                rounds.append({"round": "rebuttal", "role": role, "text": answer})
            recommendation = await ask("orchestrator",
                "Synthesize this advisory debate. Return sections Consensus, Unresolved disagreements, Risks, Final recommendation. Do not authorize actions.",
                {"topic": topic, "proposals": proposals, "critiques": critiques, "rebuttals": rebuttals})
            rounds.append({"round": "synthesis", "role": "orchestrator", "text": recommendation})
            return {"rounds": rounds, "recommendation": recommendation,
                "consensus": "see synthesis", "unresolved_disagreements": "see synthesis"}
        finally:
            for route, value in old_memory.items():
                config = router.config.get(route)
                if config is not None:
                    if value is None:
                        config.pop("use_memory", None)
                    else:
                        config["use_memory"] = value

    def _run_record(self, ctx: Context, domain: str, action: str, args: object) -> dict:
        run_id = getattr(args, "target_run_id", None)
        if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
            return {"status": "BLOCKED", "checks": {"run_id": check("BLOCKED", "provide a valid --target-run-id")}}
        run_root = ctx.run_dir.parent
        directory = run_root / run_id
        if directory.is_symlink():
            return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", "run record missing")}}
        try:
            directory = directory.resolve(strict=True)
            root = run_root.resolve(strict=True)
        except OSError:
            return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", "run record missing")}}
        if directory.parent != root or not directory.is_dir():
            return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", "run record missing")}}
        if action == "status":
            filename = "workflow.json" if domain == "workflow" else "pipeline.json"
            payload = _read_json(directory / filename)
            if payload is None:
                return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", f"{domain} record missing")}}
            return {"status": "PASS", "data": {"target_run_id": run_id, "record": payload}}
        rows = []
        events = directory / "events.jsonl"
        if events.is_symlink() or not events.is_file():
            return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "run event log missing")}}
        try:
            for line in events.read_text(encoding="utf-8").splitlines()[-200:]:
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append({key: row.get(key) for key in ("ts_utc", "event", "status")})
        except (OSError, ValueError, UnicodeError):
            return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "run event log unreadable")}}
        return {"status": "PASS", "data": {"target_run_id": run_id, "events": rows}}

    @classmethod
    def _agent_log_rows(cls, path: Path, tail: int) -> list[dict] | None:
        if path.is_symlink() or not path.is_file():
            return None
        try:
            lines = path.read_text(encoding="utf-8").splitlines()[-tail:]
        except (OSError, UnicodeError):
            return None
        rows = []
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                # Do not expose free-form agent messages or payloads in normal logs.
                rows.append({key: row.get(key) for key in ("ts_ist", "level", "agent")})
        return rows

    @classmethod
    def _agent_log_status(cls, path: Path, name: str) -> dict:
        rows = cls._agent_log_rows(path, 1)
        if rows is None:
            return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "agent log missing or unreadable")},
                "data": {"agent": name, "log_path": str(path)}}
        return {"status": "PASS", "data": {"agent": name, "log_path": str(path), "latest": rows[-1] if rows else None}}
