"""Thin Phase 3 adapters around the existing research modules.

No command in this module promotes a quality signal, edits config, or controls
the trading engine. Generated research evidence stays inside its mft run.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from intelligence.agents.shared.strategy_capability import (
    DIAGNOSTIC_STRATEGIES, NON_TRADING_STRATEGIES, is_constructible,
)

from .context import Context
from .runs import RUN_ID_RE, sha256_file
from .services import SystemService, check


def _research_imports(root: Path) -> None:
    for part in (root / "research", root / "intelligence"):
        if str(part) not in sys.path:
            sys.path.insert(0, str(part))


@contextmanager
def _in_root(root: Path):
    before = Path.cwd()
    os.chdir(root)
    try:
        yield
    finally:
        os.chdir(before)


def _read_any(path: Path):
    def reject_constant(value: str):
        raise ValueError(f"invalid JSON constant {value}")

    try:
        return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    except (OSError, ValueError, UnicodeError):
        return None


def _read(path: Path) -> dict:
    value = _read_any(path)
    return value if isinstance(value, dict) else {}


def _input(ctx: Context, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ctx.root / path


def _write_run(ctx: Context, name: str, value: dict) -> Path:
    path = ctx.run_dir / name
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    return path


def _blocked(reason: str) -> dict:
    return {"status": "BLOCKED", "checks": {"gate": check("BLOCKED", reason)}}


def _unavailable(reason: str) -> dict:
    return {"status": "UNAVAILABLE", "checks": {"integration": check("UNAVAILABLE", reason)}}


def _date(value: str) -> str | None:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value).strftime("%Y%m%d")
    except ValueError:
        return None


class ResearchService:
    def __init__(self, system: SystemService | None = None) -> None:
        self.system = system or SystemService()

    def sources(self, ctx: Context, action: str, name: str | None = None) -> dict:
        from research.data.research.source_registry import registry_as_dict

        rows = registry_as_dict()
        by_name = {row["dataset"]: row for row in rows}
        if action == "list":
            return {"status": "PASS", "data": {"kind": "data_requirements_not_connectors", "count": len(rows), "sources": rows}}
        if action == "show":
            return {"status": "PASS", "data": by_name[name]} if name in by_name else _unavailable("unknown dataset requirement")
        if action == "validate":
            names = [row.get("dataset") for row in rows]
            invalid = [row.get("dataset") for row in rows if not row.get("source") or not row.get("lake_dataset")
                       or any(parent not in by_name for parent in row.get("derived_from", []))]
            valid = len(names) == len(set(names)) and not invalid
            return {"status": "PASS" if valid else "BLOCKED", "checks": {"registry": check("PASS" if valid else "BLOCKED", "requirements internally consistent" if valid else "duplicate or invalid requirements")}, "data": {"count": len(rows), "invalid": invalid}}
        return _unavailable("source connectivity has no uniform offline test adapter")

    def ingest(self, ctx: Context, action: str, args: object) -> dict:
        if action == "status":
            files = list((ctx.root / "research/data/analytics/research/backfills").glob("intraday_backfill_*.json"))
            files.extend(ctx.run_dir.parent.glob("*/backfills/intraday_backfill_*.json"))
            latest = max(files, key=lambda path: path.stat().st_mtime_ns) if files else None
            return {"status": "PASS" if latest else "UNAVAILABLE", "data": {"latest_path": str(latest) if latest else None, "latest": _read(latest) if latest else None}}
        if args.source != "upstox-intraday":
            return _unavailable("supported ingest source: upstox-intraday")
        start, end = _date(args.start), _date(args.end)
        symbols = [symbol.strip() for symbol in args.symbols.split(",") if symbol.strip()]
        if not start or not end or start > end or not symbols:
            return _blocked("valid --from, --to and explicit --symbols are required")
        if (not 1 <= args.limit_instruments <= 100 or not 1 <= args.limit_windows <= 120
                or args.interval < 1 or len(symbols) > args.limit_instruments
                or len(set(symbols)) != len(symbols)):
            return _blocked("use unique symbols within 1–100 instruments, 1–120 windows and a positive interval")
        command = [str(ctx.root / ".venv/bin/python"), "-m", "data.research.intraday_backfill",
                   "--start", args.start, "--end", args.end, "--symbols", args.symbols,
                   "--unit", args.unit, "--interval", str(args.interval),
                   "--limit-instruments", str(args.limit_instruments),
                   "--limit-windows", str(args.limit_windows), "--config-path", str(ctx.config_path),
                   "--summary-dir", str(ctx.run_dir / "backfills")]
        plan = {"source": args.source, "from": args.start, "to": args.end, "symbols": symbols,
                "unit": args.unit, "interval": args.interval, "limit_instruments": args.limit_instruments,
                "limit_windows": args.limit_windows, "adapter": "data.research.intraday_backfill"}
        adapter_env = {**os.environ, "PYTHONPATH": str(ctx.root / "research"), "VOID_SYSTEMS_MODE": "paper"}
        try:
            preview = subprocess.run([*command, "--dry-run"], cwd=ctx.root, env=adapter_env,
                                     capture_output=True, text=True, check=False, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return _unavailable("backfill dry-run preflight failed or timed out")
        if preview.returncode != 0:
            return _blocked("backfill dry-run preflight rejected the request")
        lines = []
        for line in preview.stdout.splitlines():
            try:
                row = json.loads(line)
                if isinstance(row, dict):
                    lines.append(row)
            except ValueError:
                continue
        resolved = next((row for row in reversed(lines) if row.get("dry_run") is True), None)
        if not resolved:
            return _blocked("backfill dry-run returned no request plan")
        unresolved = [row.get("symbols", []) for row in lines if row.get("warning") == "unresolved_symbols"]
        if unresolved or not resolved.get("instrument_count"):
            return _blocked("one or more symbols did not resolve to an instrument")
        keys = resolved.get("instrument_keys", [])[:args.limit_instruments]
        windows = resolved.get("window_counts", {})
        if not isinstance(keys, list) or not isinstance(windows, dict):
            return _blocked("backfill dry-run returned malformed request plan")
        plan["resolved_instruments"] = len(keys)
        plan["bounded_requests"] = sum(min(max(0, int(windows.get(key, 0))), args.limit_windows) for key in keys)
        if plan["bounded_requests"] < 1:
            return _blocked("backfill has no request windows in the selected range")
        if plan["bounded_requests"] > 600:
            return _blocked("backfill plan exceeds the 600-request CLI limit")
        if action == "plan" or ctx.dry_run:
            return {"status": "PASS", "data": {"plan": plan, "execution": "not_started"}}
        validated = self.system.config.validate(ctx)
        if validated["status"] != "PASS" or validated.get("data", {}).get("configured_mode") == "live":
            return _blocked("ingest requires valid non-live config")
        try:
            completed = subprocess.run(command, cwd=ctx.root, env=adapter_env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       check=False, timeout=3600)
        except (OSError, subprocess.TimeoutExpired):
            return {"status": "FAILED", "checks": {"ingest": check("FAILED", "adapter failed or timed out")}, "data": {"plan": plan}}
        created = sorted((ctx.run_dir / "backfills").glob("intraday_backfill_*.json"))
        summary = _read(created[-1]) if created else {}
        counts = summary.get("status_counts", {}) if isinstance(summary.get("status_counts"), dict) else {}
        if completed.returncode != 0:
            status, detail = "FAILED", "adapter returned nonzero"
        elif not summary or not summary.get("result_count"):
            status, detail = "BLOCKED", "adapter produced no backfill summary/results"
        elif counts.get("BLOCKED") or counts.get("FAIL"):
            status, detail = "BLOCKED", "one or more backfill windows blocked"
        elif counts.get("OK"):
            status, detail = "PASS", "backfill completed"
        else:
            status, detail = "WARN", "backfill completed without new candles"
        return {"status": status, "checks": {"ingest": check(status, detail)},
                "data": {"plan": plan, "returncode": completed.returncode, "status_counts": counts,
                         "summaries": [{"path": str(path), "sha256": sha256_file(path)} for path in created]},
                "artifacts": [str(path) for path in created]}

    def quality(self, ctx: Context, action: str, args: object) -> dict:
        if action == "show":
            names = ("research_data_quality.json", "research_historical_data_quality_days_1.json")
            signals = {name: _read(ctx.root / "intelligence/agents/signals" / name) for name in names}
            allowed = all(row.get("classification") == "RESEARCH_CLEAN" and row.get("alpha_allowed") is True for row in signals.values())
            return {"status": "PASS" if allowed else "BLOCKED", "checks": {"alpha": check("PASS" if allowed else "BLOCKED", "governing signals permit alpha" if allowed else "governing signals block alpha")}, "data": {"signals": signals}}
        _research_imports(ctx.root)
        if args.dataset == "ticks":
            day = _date(args.date or "")
            if not day:
                return _blocked("tick audit requires --date YYYY-MM-DD")
            roots = tuple(_input(ctx, item) for item in args.tick_root) if args.tick_root else (
                ctx.root / "research/data/market_data/full_universe_live_ticks",
                ctx.root / "research/data/market_data/live_ticks",
            )
            from data.research.data_quality_gate import audit_session_data

            report = audit_session_data(day, roots=roots)
        else:
            start, end = _date(args.start or ""), _date(args.end or "")
            if not start or not end or start > end or not args.instrument_key or args.interval < 1:
                return _blocked("candle audit requires --from, --to, --instrument-key and positive --interval")
            from data.research.historical_data_quality_gate import audit_historical_lake

            report = audit_historical_lake(
                lake_root=_input(ctx, args.lake_root), unit=args.unit, interval=args.interval,
                session_timings=ctx.root / "research/data/universe/session_timings.json",
                instruments=set(args.instrument_key), start_date=start, end_date=end,
            )
        path = None if ctx.dry_run else _write_run(ctx, "data_quality.json", report)
        clean = report["classification"] == "RESEARCH_CLEAN" and report["alpha_allowed"] is True
        return {"status": "PASS" if clean else "BLOCKED", "checks": {"quality": check("PASS" if clean else "BLOCKED", report["classification"])},
                "data": {"dataset": args.dataset, "date": report.get("date"), "classification": report["classification"], "alpha_allowed": report["alpha_allowed"], "metrics": report["metrics"], "dry_run": ctx.dry_run}, "artifacts": [str(path)] if path else []}

    def features(self, ctx: Context, action: str, args: object) -> dict:
        root = ctx.root / "research/data/analytics/research"
        files = sorted(root.glob("alpha_feature_store_*.json"))
        latest = files[-1] if files else None
        if action == "list":
            return {"status": "PASS", "data": {"artifacts": [str(p) for p in files]}}
        if action == "show":
            path = _input(ctx, args.path) if args.path else latest
            row = _read(path) if path else {}
            return {"status": "PASS", "data": {"path": str(path), "asof_date": row.get("asof_date"), "coverage": row.get("coverage"), "market_features": row.get("market_features")}} if row else _unavailable("feature artifact missing or invalid")
        if self.system._quality(ctx)["status"] != "PASS":
            return _blocked("feature build requires clean governing tick and historical data quality")
        asof = args.asof or datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        if not _date(asof):
            return _blocked("--asof must be YYYY-MM-DD")
        if ctx.dry_run:
            return {"status": "PASS", "data": {"asof": asof, "execution": "not_started"}}
        _research_imports(ctx.root)
        from data.research.feature_store import build_alpha_feature_store, load_default_sources

        with _in_root(ctx.root):
            payload = build_alpha_feature_store(load_default_sources(), asof=date.fromisoformat(asof))
        path = _write_run(ctx, "feature_store.json", payload)
        return {"status": "PASS", "data": {"asof_date": asof, "coverage": payload["coverage"], "sha256": sha256_file(path)}, "artifacts": [str(path)]}

    def universe(self, ctx: Context, action: str, args: object) -> dict:
        roots = {"research": ctx.root / "research/data/universe/research_universe_latest.json",
                 "approved": ctx.root / "research/data/universe/approved_trading_universe_latest.json",
                 "paper_scope": ctx.root / "intelligence/agents/signals/paper_strategy_scope.json"}
        if action == "list":
            return {"status": "PASS", "data": {"universes": {name: {"path": str(path), "available": path.is_file()} for name, path in roots.items()}}}
        if action in {"show", "validate"}:
            path = roots.get(args.name)
            if path is None:
                return _unavailable("unknown universe name")
            row = _read(path)
            if not row:
                return _unavailable("universe artifact missing or invalid")
            if action == "validate":
                expected = {"research": ("total_instruments", "tier_counts"),
                            "approved": ("approved_trading_universe", "summary", "data_quality"),
                            "paper_scope": ("instrument_count", "instrument_keys", "requires_review")}
                valid = all(key in row for key in expected[args.name])
                if args.name == "paper_scope" and valid:
                    valid = row["instrument_count"] == len(row["instrument_keys"])
                return {"status": "PASS" if valid else "BLOCKED", "checks": {"artifact": check("PASS" if valid else "BLOCKED", "JSON object readable" if valid else "invalid artifact")}, "data": {"name": args.name, "path": str(path), "sha256": sha256_file(path)}}
            return {"status": "PASS", "data": {"name": args.name, "path": str(path), "artifact": row}}
        source = _input(ctx, args.instruments)
        if not source.is_file():
            return _unavailable("instrument master missing")
        try:
            source_payload = json.loads(source.read_text(encoding="utf-8"))
            source_rows = source_payload.get("instruments", source_payload) if isinstance(source_payload, dict) else source_payload
            if not isinstance(source_rows, list) or not any(isinstance(row, dict) and row.get("instrument_key") for row in source_rows):
                return _blocked("instrument master has no valid instruments")
        except (OSError, ValueError, UnicodeError):
            return _blocked("instrument master is not valid JSON")
        if args.max_tier_a < 0 or args.max_tier_b < 0:
            return _blocked("tier limits must be nonnegative")
        if ctx.dry_run:
            return {"status": "PASS", "data": {"instruments": str(source), "execution": "not_started"}}
        _research_imports(ctx.root)
        from data.research.universe_manager import UniverseManager

        with _in_root(ctx.root):
            manager = UniverseManager(source, ctx.run_dir / "universe", ctx.run_dir / "lake", ctx.run_dir / "signals")
            result = manager.build(max_tier_a=args.max_tier_a, max_tier_b=args.max_tier_b)
        return {"status": "PASS", "data": {"source_sha256": sha256_file(source), "total_instruments": result.total_instruments, "tier_counts": result.tier_counts, "activation": "review_required"}, "artifacts": [str(result.report_path), str(result.signal_path), str(result.sqlite_path)]}

    def strategies(self, ctx: Context, action: str, args: object) -> dict:
        root = ctx.root / "research/strategies"
        pools = {p.parent.name: _read(p) for p in sorted(root.glob("*/strategy.json"))}
        cells = {p.stem: _read(p) for p in sorted(root.glob("*/cells/*.json")) if not p.name.endswith(".dq.json")}
        if action == "list":
            return {"status": "PASS", "data": {"research_pools": sorted(pools), "forward_cells": sorted(cells),
                    "engine_non_trading": sorted(NON_TRADING_STRATEGIES), "engine_paper_diagnostics": sorted(DIAGNOSTIC_STRATEGIES), "engine_alpha": []}}
        name = args.name
        if action == "register":
            return _unavailable("strategy registration requires named approval and C++ factory integration")
        if name in pools:
            row, kind = pools[name], "research_pool"
        elif name in cells:
            row, kind = cells[name], "forward_cell"
        elif is_constructible(name, paper_trade=True):
            row, kind = {"name": name}, "engine_diagnostic" if name in DIAGNOSTIC_STRATEGIES else "engine_non_trading"
        else:
            return _unavailable("strategy not registered")
        engine = is_constructible(name, paper_trade=True)
        if action == "show":
            return {"status": "PASS", "data": {"name": name, "kind": kind, "engine_constructible_paper": engine, "artifact": row}}
        valid = bool(row) and (kind != "research_pool" or all((ctx.root / p).is_file() for p in row.get("studies", [])))
        return {"status": "PASS" if valid else "BLOCKED", "checks": {"manifest": check("PASS" if valid else "BLOCKED", "registered metadata valid" if valid else "missing study or malformed metadata")},
                "data": {"name": name, "kind": kind, "engine_constructible_paper": engine, "alpha_executable": False}}

    def research(self, ctx: Context, action: str, args: object) -> dict:
        if action in {"compare", "report"}:
            ids = args.runs if action == "compare" else [args.run]
            reports = []
            for run_id in ids:
                if not RUN_ID_RE.fullmatch(run_id):
                    return _blocked("invalid run ID")
                row = _read(ctx.run_dir.parent / run_id / "manifest.json")
                if row.get("command") != "research run":
                    return _unavailable("research run manifest missing")
                saved = row.get("result", {})
                reports.append({"run_id": run_id, "status": saved.get("status"),
                                "checks": saved.get("checks", {}), "data": saved.get("data", {}),
                                "artifacts": saved.get("artifacts", [])})
            if action == "report":
                reports[0]["ranking"] = _read_any(ctx.run_dir.parent / ids[0] / "ranking.json")
            return {"status": "PASS", "data": {"runs": reports}}
        pools = {p.parent.name for p in (ctx.root / "research/strategies").glob("*/strategy.json")}
        if args.strategy not in pools:
            return _unavailable("research run requires a registered strategy pool")
        if self.system._quality(ctx)["status"] != "PASS":
            return _blocked("research ranking requires clean governing tick and historical quality signals")
        execute_study = getattr(args, "execute_study", False)
        study_plan = None
        if execute_study:
            if args.strategy != "a2_momentum":
                return _unavailable("study execution adapter is available only for a2_momentum")
            end = _date(args.end_date or "")
            pit_root = _input(ctx, args.pit_root)
            if not end or end > datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y%m%d") or not pit_root.is_dir():
                return _blocked("A2 study requires a valid past --end-date and existing --pit-root")
            if not 1 <= args.timeout_sec <= 7200:
                return _blocked("study timeout must be between 1 and 7200 seconds")
            study_plan = {"module": "data.research.momentum_study", "strategy": args.strategy,
                          "price_source": "pit", "end_date": args.end_date, "pit_root": str(pit_root),
                          "module_sha256": sha256_file(ctx.root / "research/data/research/momentum_study.py")}
        if ctx.dry_run:
            return {"status": "PASS", "data": {"strategy": args.strategy, "study": study_plan,
                                               "execution": "not_started"}}
        evidence_dir = None
        evidence_paths = []
        if execute_study:
            evidence_dir = ctx.run_dir / "evidence"
            command = [str(ctx.root / ".venv/bin/python"), "-m", "data.research.momentum_study",
                       "--price-source", "pit", "--pit-root", str(pit_root),
                       "--end-date", args.end_date, "--out-dir", str(evidence_dir)]
            try:
                completed = subprocess.run(command, cwd=ctx.root,
                    env={**os.environ, "PYTHONPATH": str(ctx.root / "research"),
                         "VOID_SYSTEMS_MODE": "paper", "VOID_SYSTEMS_USE_LIVE_FEED": "false"},
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    check=False, timeout=args.timeout_sec)
            except (OSError, subprocess.TimeoutExpired):
                return {"status": "FAILED", "checks": {"study": check("FAILED", "A2 study failed or timed out")},
                        "data": {"study": study_plan}}
            evidence_paths = sorted(evidence_dir.glob("backtest_*.json"))
            if completed.returncode != 0 or not evidence_paths:
                return {"status": "FAILED", "checks": {"study": check("FAILED", "A2 study returned nonzero or no evidence")},
                        "data": {"study": study_plan, "returncode": completed.returncode}}
        _research_imports(ctx.root)
        from agents.research.alpha_candidate_ranker import rank_candidates

        path = ctx.run_dir / "ranking.json"
        with _in_root(ctx.root):
            rows = rank_candidates(strategy=args.strategy, report_path=path, emit_log=False,
                                   extra_evidence_dir=evidence_dir)
        report = _read_any(path)
        if not isinstance(report, (dict, list)):
            return {"status": "FAILED", "checks": {"ranking": check("FAILED", "ranker report missing or invalid")}}
        status = "BLOCKED" if isinstance(report, dict) and report.get("status") == "BLOCKED_DATA_QUALITY" else "PASS"
        return {"status": status, "data": {"strategy": args.strategy, "ranked": len(rows),
                "source": "historical_and_run_evidence" if evidence_dir else "existing_evidence_corpus",
                "study": study_plan, "evidence": [{"path": str(p), "sha256": sha256_file(p)} for p in evidence_paths],
                "promotion": "review_required", "report_sha256": sha256_file(path)},
                "artifacts": [str(path), *(str(p) for p in evidence_paths)]}

    def backtest(self, ctx: Context, action: str, args: object) -> dict:
        if action == "compare":
            rows = []
            for run_id in args.runs:
                if not RUN_ID_RE.fullmatch(run_id):
                    return _blocked("invalid run ID")
                manifest = _read(ctx.run_dir.parent / run_id / "manifest.json")
                if manifest.get("command") != "backtest run":
                    return _unavailable("backtest run manifest missing")
                rows.append({"run_id": run_id, "status": manifest.get("result", {}).get("status"),
                             "metrics": manifest.get("result", {}).get("data", {}).get("metrics")})
            return {"status": "PASS", "data": {"runs": rows}}
        if not is_constructible(args.strategy, paper_trade=True):
            return _blocked("strategy is not constructible by this C++ factory")
        if args.strategy not in NON_TRADING_STRATEGIES | DIAGNOSTIC_STRATEGIES:
            return _blocked("alpha strategy not supported by this C++ factory")
        validated = self.system.config.validate(ctx)
        if validated["status"] != "PASS" or validated.get("data", {}).get("configured_mode") != "paper":
            return _blocked("diagnostic backtest requires valid paper config")
        if args.timeout_sec < 1 or args.timeout_sec > 3600:
            return _blocked("timeout must be between 1 and 3600 seconds")
        source = _input(ctx, args.replay or args.csv)
        if not source.is_file():
            return _unavailable("replay input missing")
        runner = ctx.root / "build/backtest_runner"
        if not runner.is_file():
            return _unavailable("backtest runner missing")
        plan = {"strategy": args.strategy, "purpose": "DIAGNOSTIC_NO_ALPHA", "input": str(source),
                "input_sha256": sha256_file(source), "config_sha256": sha256_file(ctx.config_path)}
        if ctx.dry_run:
            return {"status": "PASS", "data": {"plan": plan, "execution": "not_started"}}
        out = ctx.run_dir / "backtest"
        command = [str(runner), "--config", str(ctx.config_path), "--strategy", args.strategy,
                   "--out-dir", str(out), "--csv" if args.csv else "--replay", str(source)]
        try:
            completed = subprocess.run(command, cwd=ctx.root,
                                       env={**os.environ, "VOID_SYSTEMS_MODE": "paper", "VOID_SYSTEMS_USE_LIVE_FEED": "false", "VOID_SYSTEMS_RECORD_MARKET_DATA": "false"},
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       check=False, timeout=args.timeout_sec)
        except (OSError, subprocess.TimeoutExpired):
            return {"status": "FAILED", "checks": {"runner": check("FAILED", "runner failed or timed out")}, "data": {"plan": plan}}
        summary = _read(out / "summary.json")
        passed = completed.returncode == 0 and bool(summary)
        return {"status": "PASS" if passed else "FAILED", "checks": {"runner": check("PASS" if passed else "FAILED", "diagnostic replay complete" if passed else "runner returned nonzero or summary missing")},
                "data": {"plan": plan, "metrics": summary if passed else None, "alpha_evidence": False},
                "artifacts": [str(out / "summary.json")] if passed else []}
