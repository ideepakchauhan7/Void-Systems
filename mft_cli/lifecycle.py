"""Read-only Phase 4 views of the local engine and promotion evidence."""
from __future__ import annotations

import json
import hashlib
import re
import subprocess
from pathlib import Path

from intelligence.agents.shared.strategy_capability import is_constructible

from .context import Context
from .services import SystemService, check


def unavailable(detail: str) -> dict:
    return {"status": "UNAVAILABLE", "checks": {"source": check("UNAVAILABLE", detail)}}


class LifecycleService:
    def __init__(self, system: SystemService) -> None:
        self.system = system

    def _config(self, ctx: Context) -> tuple[dict | None, str | None]:
        validated = self.system.config.validate(ctx)
        config = validated.get("_config")
        mode = validated.get("data", {}).get("configured_mode")
        return (config, mode) if validated["status"] == "PASS" else (None, None)

    def _engine(self, ctx: Context, expected: str | None = None) -> tuple[dict | None, dict | None, str]:
        config, mode = self._config(ctx)
        if config is None or mode is None:
            return None, None, "config invalid or unavailable"
        if expected and mode != expected:
            return None, config, f"configured mode is {mode}, not {expected}"
        state, health = self.system._engine_health(ctx, config, mode)
        if state["status"] != "PASS" or not isinstance(health, dict):
            return None, config, state["detail"]
        if type(health.get("paper_trade")) is not bool or health["paper_trade"] is not (mode != "live"):
            return None, config, "engine paper_trade disagrees with configured mode"
        return health, config, ""

    def _get(self, ctx: Context, endpoint: str, expected: str | None = None) -> tuple[dict | None, dict | None, dict | None, str]:
        health, config, error = self._engine(ctx, expected)
        if health is None or config is None:
            return None, None, None, error
        port = config.get("health_port", 18081)
        code, row = self.system.network.get(f"http://127.0.0.1:{port}/internal/{endpoint}")
        if code != 200 or not isinstance(row, dict):
            return health, config, None, f"{endpoint} snapshot unavailable"
        return health, config, row, ""

    def status(self, ctx: Context, mode: str) -> dict:
        health, _, error = self._engine(ctx, mode)
        if health is None:
            return unavailable(error)
        strategy = health.get("strategy")
        return {"status": "PASS", "data": {"observed_mode": mode, "engine_ok": True,
            "strategy": strategy.get("active") if isinstance(strategy, dict) else None,
            "paused": health.get("paused"), "risk_locked": health.get("risk_locked"),
            "feed_stale": health.get("feed_stale"), "messages": health.get("messages"),
            "source": "/internal/health", "readiness": "not_assessed"}}

    def risk(self, ctx: Context, action: str) -> dict:
        if action == "limits":
            config, mode = self._config(ctx)
            if config is None:
                return unavailable("config invalid or unavailable")
            keys = self.system.config.RISK_FIELDS + ("portfolio_capital_inr", "portfolio_max_day_loss_pct",
                "portfolio_max_drawdown_pct", "portfolio_max_position_qty", "portfolio_max_single_order_qty")
            return {"status": "PASS", "data": {"configured_mode": mode, "limits": {k: config[k] for k in keys if k in config},
                "source": "config.yaml", "observed_engine_limits": False}}
        health, _, row, error = self._get(ctx, "risk_metrics")
        if row is None:
            return unavailable(error)
        portfolio = row.get("portfolio") if isinstance(row.get("portfolio"), dict) else {}
        if any(type(row.get(key)) is not bool for key in ("risk_locked", "overnight_position_guard")) or type(portfolio.get("locked")) is not bool:
            return unavailable("risk lock fields missing from snapshot")
        locked = row["risk_locked"] or row["overnight_position_guard"]
        locked = locked or portfolio.get("locked") is True
        data = {"observed_mode": health.get("mode"), "source": "/internal/risk_metrics",
            "risk_locked": row.get("risk_locked"), "overnight_position_guard": row.get("overnight_position_guard"),
            "paused": row.get("paused"), "portfolio_locked": portfolio.get("locked"),
            "gross_exposure_paise": row.get("gross_exposure_paise"),
            "intraday_pnl_paise": row.get("intraday_pnl_paise"),
            "daily_loss_limit_paise": row.get("daily_loss_limit_paise"),
            "rejects": row.get("rejects"), "kill_switches": row.get("kill_switches"),
            "flatten_pending": row.get("flatten_pending")}
        if action == "breaches":
            data = {"observed_mode": data["observed_mode"], "source": data["source"],
                "active": [name for name in ("risk_locked", "overnight_position_guard", "portfolio_locked") if data[name] is True],
                "rejects_total": data["rejects"], "kill_switches_total": data["kill_switches"]}
        return {"status": "BLOCKED" if locked else "PASS", "data": data,
            "checks": {"locks": check("BLOCKED" if locked else "PASS", "active risk lock" if locked else "no active risk lock observed")}}

    def routes(self, ctx: Context, action: str) -> dict:
        config, mode = self._config(ctx)
        if config is None:
            return unavailable("config invalid or unavailable")
        routes = [{"name": "internal_paper", "kind": "paper", "configured": config.get("paper_trade") is True},
                  {"name": "live_execution", "kind": "live", "configured": config.get("enable_live_execution") is True and config.get("execution_reports_enabled") is True}]
        if action == "list":
            return {"status": "PASS", "data": {"configured_mode": mode, "routes": routes, "source": "config.yaml", "dynamic_registry": False}}
        health, _, error = self._engine(ctx)
        return {"status": "PASS" if health else "UNAVAILABLE", "data": {"configured_mode": mode,
            "routes": routes, "observed_engine_mode": health.get("mode") if health else None,
            "route_health": "not_exposed_by_engine"},
            "checks": {"engine": check("PASS" if health else "UNAVAILABLE", "health observed" if health else error)}}

    def orders(self, ctx: Context, action: str, order_id: str | None = None) -> dict:
        health, _, row, error = self._get(ctx, "orders")
        if row is None:
            return unavailable(error)
        raw = row.get("orders")
        if not isinstance(raw, list) or type(row.get("count")) is not int:
            return unavailable("malformed orders snapshot")
        fields = ("id", "symbol", "side", "status", "qty", "filled_qty", "leaves_qty")
        items = [{key: order[key] for key in fields if key in order} for order in raw if isinstance(order, dict)]
        if len(items) != row["count"]:
            return unavailable("orders count disagrees with snapshot")
        if action == "status":
            items = [order for order in items if str(order.get("id")) == order_id]
            if not items:
                return unavailable("order not present in open-order snapshot")
        return {"status": "PASS", "data": {"observed_mode": health.get("mode"), "source": "/internal/orders",
            "scope": "open_orders_only", "count": len(items), "orders": items}}

    def positions(self, ctx: Context, action: str) -> dict:
        health, _, row, error = self._get(ctx, "positions")
        if row is None:
            return unavailable(error)
        positions = row.get("positions")
        if not isinstance(positions, dict) or type(row.get("count")) is not int or len(positions) != row["count"]:
            return unavailable("malformed positions snapshot")
        fields = ("qty", "mark_price", "value_paise", "product")
        items = [{"symbol": symbol, **{key: value[key] for key in fields if key in value}}
                 for symbol, value in positions.items() if isinstance(value, dict)]
        if len(items) != row["count"]:
            return unavailable("malformed position entry")
        data = {"observed_mode": health.get("mode"), "source": "/internal/positions", "count": len(items)}
        if action == "list":
            data["positions"] = items
        else:
            _, _, pnl, error = self._get(ctx, "pnl")
            if pnl is None:
                return unavailable(error)
            data["gross_exposure_paise"] = pnl.get("gross_exposure_paise")
            data["by_symbol_value_paise"] = {item["symbol"]: item.get("value_paise") for item in items}
        return {"status": "PASS", "data": data}

    @staticmethod
    def _read_json(path: Path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            return None

    @staticmethod
    def _contained_path(root: Path, raw: object) -> Path | None:
        if not isinstance(raw, str) or not raw:
            return None
        candidate = Path(raw)
        candidate = candidate if candidate.is_absolute() else root / candidate
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root.resolve())
        except (OSError, ValueError):
            return None
        return resolved if resolved.is_file() and not candidate.is_symlink() else None

    @staticmethod
    def _hash_matches(path: Path | None, expected: object) -> bool:
        if path is None or not isinstance(expected, str):
            return False
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest() == expected
        except OSError:
            return False

    def _historical_paper_evidence(self, ctx: Context) -> tuple[list[dict], list[dict], dict | None]:
        legacy_rows = []
        for relative in ("runtime/upstox_paper_validation_sessions.pre-mft140.jsonl",
                         "runtime/upstox_paper_validation_sessions_mft101.jsonl"):
            path = ctx.root / relative
            if not path.is_file() or path.is_symlink():
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeError):
                continue
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    fields = ("session_id", "duration_seconds", "crashed", "messages", "orders", "fills",
                              "token_valid_through_session", "kill_switch_us", "basket_replay",
                              "basket_replay_clean", "broker_ack_samples", "broker_ack_max_us",
                              "pnl_reconciled", "reconnect_test_passed", "risk_tests_passed")
                    legacy_rows.append({"source": relative, **{key: row[key] for key in fields if key in row},
                                        "counts_toward_current_campaign": False})

        packs = []
        evidence_root = ctx.root / "runtime/evidence_packs"
        for manifest_path in sorted(evidence_root.glob("*/manifest.json")):
            manifest = self._read_json(manifest_path)
            if not isinstance(manifest, dict):
                continue
            ev = manifest.get("evidence") if isinstance(manifest.get("evidence"), dict) else {}
            meta = ev.get("session_manifest") if isinstance(ev.get("session_manifest"), dict) else {}
            artifact = self._contained_path(manifest_path.parent, meta.get("path"))
            session = self._read_json(artifact) if artifact else None
            session = session if isinstance(session, dict) else {}
            packs.append({"session_id": manifest.get("session_id"), "complete": manifest.get("complete") is True,
                "duration_seconds": session.get("duration_seconds"), "orders": session.get("orders"),
                "fills": session.get("fills"), "basket_replay": session.get("basket_replay") is True,
                "basket_replay_clean": session.get("basket_replay_clean") is True,
                "reconciliation_evidence": (ev.get("reconciliation") or {}).get("status")
                    if isinstance(ev.get("reconciliation"), dict) else "missing",
                "counts_toward_current_campaign": False})

        latest = None
        reports = sorted((ctx.root / "intelligence/agents/reports").glob("reconciliation_*.json"), reverse=True)
        for path in reports:
            row = self._read_json(path)
            if isinstance(row, dict):
                latest = {"path": str(path), "date": row.get("date"),
                    "status": row.get("reconciliation_status"), "paper_mode": row.get("paper_mode"),
                    "broker_available": row.get("broker_available"), "action_required": row.get("action_required"),
                    "matched_fills": row.get("matched_fills"), "total_fills": row.get("total_fills"),
                    "unmatched_fill_count": len(row.get("unmatched_fills", []))
                        if isinstance(row.get("unmatched_fills"), list) else None,
                    "counts_toward_current_campaign": False}
                break
        return legacy_rows, packs, latest

    def _promotion_evidence(self, ctx: Context, config: dict, strategy: str) -> dict:
        """Inspect the canonical MFT-102 manifest and its linked MFT-142 evidence."""
        manifest = ctx.root / "runtime/upstox_paper_validation_sessions.jsonl"
        required = config.get("paper_validation_required_sessions", 5)
        ack_limit = config.get("paper_validation_broker_ack_us", 0)
        required = required if type(required) is int and required > 0 else 5
        ack_limit = ack_limit if type(ack_limit) is int and ack_limit > 0 else 0
        rows, invalid_rows = [], 0
        if manifest.is_file() and not manifest.is_symlink():
            try:
                lines = manifest.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeError):
                lines = []
                invalid_rows += 1
            for line in lines:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    invalid_rows += 1
                    continue
                if isinstance(row, dict):
                    rows.append(row)
                else:
                    invalid_rows += 1

        # The canonical engine validator owns the MFT-102 field rules. It is a
        # bounded local validation mode that exits before engine startup/network work.
        validator = ctx.root / "build/trading_firm"
        validation_status = "BLOCKED"
        if not manifest.is_file():
            validation_detail = "canonical session manifest is missing"
        elif not validator.is_file() or not validator.stat().st_mode & 0o111:
            validation_status = "UNAVAILABLE"
            validation_detail = "trading_firm validation binary unavailable"
        else:
            try:
                completed = subprocess.run(
                    [str(validator), f"--config={ctx.config_path}",
                     "--validate-upstox-paper-manifest", str(manifest)],
                    cwd=ctx.root, capture_output=True, text=True, check=False, timeout=10,
                )
                validation_status = "PASS" if completed.returncode == 0 else "BLOCKED"
                validation_detail = "engine paper-session validator passed" if completed.returncode == 0 else "engine paper-session validator rejected evidence"
            except (OSError, subprocess.TimeoutExpired):
                validation_status = "UNAVAILABLE"
                validation_detail = "engine paper-session validator could not run"

        requires_basket = strategy == "a2mom_12m1_quintile_longonly"
        replay_rows, replay_failures = 0, []
        reconciled_rows, reconciliation_failures = 0, []
        ack_rows = 0
        for row in rows:
            if requires_basket and row.get("basket_replay") is not True:
                continue
            sid = row.get("session_id")
            report_path = self._contained_path(ctx.root, row.get("basket_replay_report"))
            report = self._read_json(report_path) if report_path else None
            criteria = report.get("criteria") if isinstance(report, dict) else None
            report_clean = (isinstance(report, dict) and report.get("clean") is True
                            and isinstance(criteria, dict)
                            and bool(criteria)
                            and all(isinstance(item, dict) and item.get("passed") is True for item in criteria.values()))
            if (not requires_basket or (row.get("basket_replay_clean") is True and report_clean
                    and type(row.get("orders")) is int and row["orders"] > 0
                    and type(row.get("fills")) is int and row["fills"] > 0)):
                replay_rows += 1
            elif requires_basket:
                replay_failures.append(str(sid)[:80] if isinstance(sid, str) else "invalid_session_id")

            if type(row.get("broker_ack_samples")) is int and row["broker_ack_samples"] > 0 \
                    and type(row.get("broker_ack_max_us")) is int and ack_limit > 0 \
                    and row["broker_ack_max_us"] <= ack_limit:
                ack_rows += 1

            if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", sid):
                reconciliation_failures.append("invalid_session_id")
                continue
            evidence_path = ctx.root / "runtime/evidence_packs" / sid / "manifest.json"
            evidence_pack = self._read_json(evidence_path)
            evidence = evidence_pack.get("evidence") if isinstance(evidence_pack, dict) else None
            session_meta = evidence.get("session_manifest") if isinstance(evidence, dict) else None
            session_artifact = self._contained_path(evidence_path.parent,
                session_meta.get("path") if isinstance(session_meta, dict) else None)
            archived_session = self._read_json(session_artifact) if session_artifact else None
            session_hash_ok = (isinstance(session_meta, dict) and session_meta.get("status") == "present"
                and self._hash_matches(session_artifact, session_meta.get("sha256"))
                and isinstance(archived_session, dict) and archived_session.get("session_id") == sid
                and archived_session.get("basket_replay_report") == row.get("basket_replay_report"))
            recon_meta = evidence.get("reconciliation") if isinstance(evidence, dict) else None
            artifact = self._contained_path(evidence_path.parent, recon_meta.get("path") if isinstance(recon_meta, dict) else None)
            recon = self._read_json(artifact) if artifact and isinstance(recon_meta, dict) and recon_meta.get("status") == "present" else None
            recon_hash_ok = isinstance(recon_meta, dict) and self._hash_matches(artifact, recon_meta.get("sha256"))
            replay_checks = criteria if isinstance(criteria, dict) else {}
            restart_ok = (not requires_basket or (isinstance(replay_checks.get("restart_integrity"), dict)
                and replay_checks["restart_integrity"].get("passed") is True))
            costs_ok = (not requires_basket or (isinstance(replay_checks.get("cost_reconciliation"), dict)
                and replay_checks["cost_reconciliation"].get("passed") is True))
            local_recon_ok = (recon_hash_ok and isinstance(recon, dict) and recon.get("paper_mode") is True
                              and recon.get("reconciliation_status") in {"clean", "paper_local_only"}
                              and recon.get("action_required") is False
                              and isinstance(recon.get("unmatched_fills"), list) and not recon["unmatched_fills"]
                              and row.get("pnl_reconciled") is True)
            if (isinstance(evidence_pack, dict) and evidence_pack.get("session_id") == sid
                    and evidence_pack.get("complete") is True and session_hash_ok
                    and local_recon_ok and restart_ok and costs_ok):
                reconciled_rows += 1
            else:
                reconciliation_failures.append(str(sid)[:80])

        period_ok = len(rows) >= required and replay_rows >= required and validation_status == "PASS" and invalid_rows == 0
        ack_ok = config.get("upstox_sandbox") is True and ack_limit > 0 and ack_rows >= required
        reconciliation_ok = len(rows) >= required and reconciled_rows >= required
        probe_path = ctx.root / "research/data/analytics/session_tests/20260924/upstox_order_latency_probe.json"
        probe = self._read_json(probe_path)
        probe_summary = probe.get("summary") if isinstance(probe, dict) else None
        legacy_rows, historical_packs, latest_reconciliation = self._historical_paper_evidence(ctx)
        result = {
            "paper_period": {"status": "PASS" if period_ok else "BLOCKED", "detail":
                f"{replay_rows}/{required} clean basket replay sessions; {len(rows)} manifest rows; {validation_detail}",
                "manifest": str(manifest), "manifest_exists": manifest.is_file(), "manifest_rows": len(rows),
                "invalid_rows": invalid_rows, "clean_basket_replays": replay_rows,
                "failed_sessions": replay_failures[:10], "engine_validator": validation_status,
                "legacy_session_rows": legacy_rows, "historical_evidence_packs": historical_packs},
            "execution_readiness": {"status": "PASS" if ack_ok else "BLOCKED", "detail":
                f"sandbox broker acknowledgement evidence {ack_rows}/{required}; configured maximum {ack_limit} us",
                "acknowledged_sessions": ack_rows, "required_sessions": required,
                "ack_limit_us": ack_limit, "sandbox_configured": config.get("upstox_sandbox") is True,
                "standalone_probe": {"status": probe.get("status") if isinstance(probe, dict) else "missing",
                    "iterations": probe_summary.get("iterations_completed") if isinstance(probe_summary, dict) else None,
                    "place_ack_ms": probe_summary.get("place_ack_ms") if isinstance(probe_summary, dict) else None,
                    "path": str(probe_path) if isinstance(probe, dict) else None,
                    "counts_toward_session_gate": False}},
            "reconciliation": {"status": "PASS" if reconciliation_ok else "BLOCKED", "detail":
                f"complete paper reconciliation and basket continuity evidence {reconciled_rows}/{required}",
                "qualifying_sessions": reconciled_rows, "failed_sessions": reconciliation_failures[:10],
                "broker_holdings_reconciliation": False, "latest_local_report": latest_reconciliation},
        }
        if strategy == "a2mom_12m1_quintile_longonly":
            # MFT-181 keeps A2 on its frozen forward holdout after the separate
            # backtest-pilot route ended. Read its observer output without
            # refreshing panels or running research from this review command.
            holdout_path = ctx.root / "intelligence/agents/reports/momentum_forward_holdout_20260918/status.json"
            holdout = self._read_json(holdout_path)
            holdout_valid = (isinstance(holdout, dict)
                and holdout.get("alpha_name") == strategy
                and type(holdout.get("complete_post_cutoff_decisions")) is int
                and type(holdout.get("orders_emitted")) is int
                and type(holdout.get("promotion_allowed")) is bool
                and type(holdout.get("source_hashes_verified")) is bool)
            holdout_ready = (holdout_valid
                and holdout["promotion_allowed"] is True
                and holdout["complete_post_cutoff_decisions"] >= 30
                and holdout["orders_emitted"] == 0
                and holdout["source_hashes_verified"] is True)
            detail = (f"MFT-181 frozen forward holdout: {holdout.get('complete_post_cutoff_decisions')} complete post-cutoff decisions; "
                      f"observer status {holdout.get('status')}; promotion_allowed={holdout.get('promotion_allowed')}"
                      if holdout_valid else "MFT-181 forward holdout status is missing or malformed")
            result["forward_holdout"] = {
                "status": "PASS" if holdout_ready else "BLOCKED",
                "detail": detail,
                "rule": "MFT-181; judge after at least 30 complete decisions and 6 months",
                "path": str(holdout_path) if isinstance(holdout, dict) else None,
                "observer_status": holdout.get("status") if holdout_valid else None,
                "complete_post_cutoff_decisions": holdout.get("complete_post_cutoff_decisions") if holdout_valid else None,
                "post_cutoff_sessions": holdout.get("post_cutoff_sessions") if holdout_valid else None,
                "latest_panel_date": holdout.get("latest_panel_date") if holdout_valid else None,
                "orders_emitted": holdout.get("orders_emitted") if holdout_valid else None,
                "source_hashes_verified": holdout.get("source_hashes_verified") if holdout_valid else None,
                "promotion_allowed": holdout.get("promotion_allowed") if holdout_valid else None,
                "next_action": holdout.get("next_action") if holdout_valid else None,
            }
        return result

    def promotion(self, ctx: Context, action: str, strategy: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_]+", strategy):
            return {"status": "BLOCKED", "checks": {"strategy": check("BLOCKED", "invalid strategy name")}}
        pack = ctx.root / "docs/mft_readiness/promotion_evidence_pack" / f"{strategy}.md"
        quality = self.system._quality(ctx)
        config, _ = self._config(ctx)
        evidence = self._promotion_evidence(ctx, config, strategy) if config is not None else {
            name: {"status": "BLOCKED", "detail": "valid config required to inspect evidence"}
            for name in ("paper_period", "execution_readiness", "reconciliation")}
        executable = is_constructible(strategy, paper_trade=True) and strategy not in {"observe_only", "no_strategy", "none", "disabled", "paper_smoke", "recovery_drill", "basket_replay"}
        checks = {"evidence_pack": check("PASS" if pack.is_file() else "BLOCKED", "pack exists for human review" if pack.is_file() else "no candidate evidence pack"),
                  "data_quality": quality,
                  "engine_alpha": check("PASS" if executable else "BLOCKED", "alpha constructible" if executable else "no executable alpha strategy"),
                  "human_approval": check("BLOCKED", "named current approval is not verified by this CLI"),
                  **{name: check(item["status"], item["detail"]) for name, item in evidence.items()}}
        result = {"status": "BLOCKED", "checks": checks,
                  "data": {"strategy": strategy, "evidence_pack": str(pack) if pack.is_file() else None,
                           "decision": "REVIEW_ONLY", "promotion": "NOT_APPROVED", "promotion_evidence": evidence}}
        if action == "request" and not ctx.dry_run:
            path = ctx.run_dir / "promotion_review.json"
            path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            result["artifacts"] = [str(path)]
        return result

    @staticmethod
    def control(name: str) -> dict:
        return {"status": "UNAVAILABLE", "checks": {"control": check("UNAVAILABLE",
            f"{name} has no approved CLI control adapter; no action taken")}, "data": {"action_taken": False}}
