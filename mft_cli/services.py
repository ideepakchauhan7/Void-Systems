from __future__ import annotations

import json
import math
import os
import shutil
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path
from typing import Mapping

from .context import Context


def check(status: str, detail: str) -> dict[str, str]:
    return {"status": status, "detail": detail}


def overall(checks: dict[str, dict]) -> str:
    statuses = {item["status"] for item in checks.values()}
    if "BLOCKED" in statuses:
        return "BLOCKED"
    if "FAILED" in statuses:
        return "FAILED"
    if statuses & {"WARN", "UNAVAILABLE"}:
        return "WARN"
    return "PASS"


class Network:
    """GET-only transport. Callers pass fixed, audited URLs."""

    def get(self, url: str, headers: dict[str, str] | None = None) -> tuple[int | None, dict | None]:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, request, fp, code, msg, headers, new_url):
                return None

        request = urllib.request.Request(url, headers=headers or {}, method="GET")
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=2) as response:
                body = response.read(128 * 1024)
                try:
                    data = json.loads(body)
                except (ValueError, UnicodeError):
                    data = None
                return response.status, data if isinstance(data, dict) else None
        except urllib.error.HTTPError as exc:
            return exc.code, None
        except (urllib.error.URLError, TimeoutError, OSError):
            return None, None

    def get_text(self, url: str, max_bytes: int = 262_144) -> tuple[int | None, str | None]:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, request, fp, code, msg, headers, new_url):
                return None

        request = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=2) as response:
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    return response.status, None
                return response.status, body.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            return exc.code, None
        except (urllib.error.URLError, TimeoutError, OSError):
            return None, None


class ConfigService:
    RISK_FIELDS = (
        "max_single_order_qty", "max_position_qty", "max_open_orders",
        "max_order_value", "max_gross_exposure", "daily_loss_limit",
    )

    def read(self, path: Path) -> dict:
        # ConfigManager.read() deliberately returns {} on malformed input;
        # validation must reject it as the C++ JSON parser does.
        def reject_nonfinite(value: str) -> None:
            raise ValueError(f"non-JSON constant {value}")

        value = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_nonfinite)
        if not isinstance(value, dict):
            raise ValueError("config must be a JSON object")
        return value

    def validate(self, ctx: Context) -> dict:
        checks: dict[str, dict] = {}
        if not ctx.config_path.is_file():
            return {"status": "BLOCKED", "checks": {"config_file": check("BLOCKED", "config file missing")}}
        try:
            config = self.read(ctx.config_path)
        except (OSError, ValueError, UnicodeError):
            return {"status": "BLOCKED", "checks": {"config_file": check("BLOCKED", "invalid JSON config")}}
        checks["config_file"] = check("PASS", "JSON object parsed")
        raw_mode = config.get("mode")
        paper_trade = config.get("paper_trade", config.get("PAPER_TRADE", True))
        mode = raw_mode if isinstance(raw_mode, str) else ("paper" if paper_trade is True else "live")
        mode_valid = ("mode" not in config or isinstance(raw_mode, str)) and mode in {"dev", "paper", "live"}
        checks["mode"] = check("PASS" if mode_valid else "BLOCKED", f"configured mode: {mode}" if mode_valid else "invalid mode field")
        if "mode" not in config and type(paper_trade) is not bool:
            checks["paper_trade"] = check("BLOCKED", "paper_trade must be boolean")
        if isinstance(raw_mode, str) and "paper_trade" in config:
            expected_paper = raw_mode != "live"
            checks["mode_consistency"] = check(
                "PASS" if config["paper_trade"] is expected_paper else "BLOCKED",
                "mode and paper_trade agree" if config["paper_trade"] is expected_paper else "mode and paper_trade disagree",
            )
        if ctx.env:
            checks["selected_env"] = check(
                "PASS" if ctx.env == mode else "BLOCKED",
                "selected environment matches config" if ctx.env == mode else "selected environment differs from config",
            )
        invalid = []
        for key in self.RISK_FIELDS:
            if key not in config:
                continue
            value = config[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                invalid.append(key)
        checks["risk_limits"] = check(
            "PASS" if not invalid else "BLOCKED",
            "nonnegative numeric limits" if not invalid else "invalid limits: " + ", ".join(invalid),
        )
        if mode == "live":
            enabled = config.get("enable_live_execution") is True and config.get("execution_reports_enabled") is True
            checks["live_locks"] = check("PASS" if enabled else "BLOCKED", "both live locks enabled" if enabled else "live locks are not both enabled")
        elif config.get("enable_live_execution") is True or config.get("execution_reports_enabled") is True:
            checks["live_locks"] = check("WARN", "live flags set in non-live config")
        return {"status": overall(checks), "checks": checks, "data": {"config_path": str(ctx.config_path), "configured_mode": mode}, "_config": config}

    def show(self, ctx: Context) -> dict:
        result = self.validate(ctx)
        config = result.pop("_config", None)
        if config is not None:
            result["data"] = {"config_path": str(ctx.config_path), "config": config}
        return result


class SystemService:
    def __init__(self, network: Network | None = None, environ: Mapping[str, str] | None = None) -> None:
        self.network = network or Network()
        self.environ = environ if environ is not None else os.environ
        self.config = ConfigService()

    def _engine_health(self, ctx: Context, config: dict, expected_mode: str) -> tuple[dict, dict | None]:
        port = config.get("health_port", 18081)
        if type(port) is not int or not 0 < port <= 65535:
            return check("UNAVAILABLE", "health port disabled or invalid"), None
        code, data = self.network.get(f"http://127.0.0.1:{port}/internal/health")
        if code != 200 or not isinstance(data, dict):
            return check("UNAVAILABLE", "local engine health unavailable"), None
        if data.get("mode") != expected_mode:
            return check("BLOCKED", "engine mode differs from selected config"), data
        return check("PASS" if data.get("ok") is True else "WARN", "local engine health received"), data

    @staticmethod
    def _quality(ctx: Context) -> dict:
        paths = (
            ctx.root / "intelligence/agents/signals/research_data_quality.json",
            ctx.root / "intelligence/agents/signals/research_historical_data_quality_days_1.json",
        )
        statuses = []
        for path in paths:
            try:
                if path.is_symlink() or not path.is_file():
                    statuses.append(("unavailable", False))
                    continue
                row = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(row, dict):
                    statuses.append(("unavailable", False))
                    continue
                statuses.append((str(row.get("classification", "unknown")), row.get("alpha_allowed") is True))
            except (OSError, ValueError):
                statuses.append(("unavailable", False))
        if any(classification == "unavailable" for classification, _ in statuses):
            return check("UNAVAILABLE", "one or more governing quality signals missing")
        if any(classification != "RESEARCH_CLEAN" or not allowed for classification, allowed in statuses):
            return check("BLOCKED", "alpha blocked by governing quality signals: " + ", ".join(s[0] for s in statuses))
        return check("PASS", "governing quality signals permit alpha")

    def status(self, ctx: Context) -> dict:
        validated = self.config.validate(ctx)
        config = validated.pop("_config", None)
        checks = {"config": check(validated["status"], "config and safety fields checked"), "data_quality": self._quality(ctx)}
        data = {"configured_mode": validated.get("data", {}).get("configured_mode", "unknown")}
        if config is not None:
            engine_check, engine = self._engine_health(ctx, config, data["configured_mode"])
            checks["engine"] = engine_check
            if engine:
                data["engine"] = {
                    "mode": engine.get("mode"), "paper_trade": engine.get("paper_trade"),
                    "strategy": engine.get("strategy", {}).get("active") if isinstance(engine.get("strategy"), dict) else None,
                    "paused": engine.get("paused"), "risk_locked": engine.get("risk_locked"),
                    "feed_stale": engine.get("feed_stale"), "messages": engine.get("messages"),
                }
        else:
            checks["engine"] = check("UNAVAILABLE", "config unavailable")
        # A blocked alpha-quality gate does not mean the paper engine itself is
        # broken. Keep the gate visible while the operational summary warns.
        operational = {name: value for name, value in checks.items() if name != "data_quality"}
        status = overall(operational)
        if status == "PASS" and checks["data_quality"]["status"] != "PASS":
            status = "WARN"
        return {"status": status, "checks": checks, "data": data}

    @staticmethod
    def _sqlite_check(path: Path) -> dict:
        if not path.is_file():
            return check("UNAVAILABLE", "database file missing")
        try:
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1) as conn:
                conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
            return check("PASS", "SQLite readable")
        except sqlite3.Error:
            return check("WARN", "SQLite read failed")

    @staticmethod
    def _warehouse_check(path: Path) -> dict:
        if not path.is_file():
            return check("UNAVAILABLE", "warehouse file missing")
        try:
            import duckdb

            with duckdb.connect(str(path), read_only=True) as conn:
                conn.execute("SELECT 1").fetchone()
            return check("PASS", "DuckDB readable")
        except Exception:
            return check("WARN", "DuckDB read failed")

    def doctor(self, ctx: Context, online: bool = False) -> dict:
        validated = self.config.validate(ctx)
        config = validated.pop("_config", None)
        checks = {"config": check(validated["status"], "config and safety fields checked")}
        checks["risk_limits"] = validated["checks"].get("risk_limits", check("UNAVAILABLE", "config unavailable"))
        checks["data_quality"] = self._quality(ctx)
        token_required = bool(config and config.get("use_live_feed"))
        token_present = bool(self.environ.get("UPSTOX_ACCESS_TOKEN"))
        checks["broker_auth_presence"] = check(
            "PASS" if token_present else ("WARN" if token_required else "UNAVAILABLE"),
            "required broker credential present" if token_present else "broker credential absent from process environment",
        )
        checks["lake_catalog"] = self._sqlite_check(ctx.root / "research/data/lake/catalog/catalog.sqlite")
        checks["agent_store"] = self._sqlite_check(ctx.root / "intelligence/agents/agents.db")
        warehouse = ctx.root / "research/data/lake/warehouse/lake.duckdb"
        checks["warehouse"] = self._warehouse_check(warehouse)
        required = (".venv/bin/python", "research/data/research/alpha_data_pipeline.py", "research/data/research/data_quality_gate.py", "build/backtest_runner")
        missing = [name for name in required if not (ctx.root / name).is_file()]
        checks["pipeline_dependencies"] = check("PASS" if not missing else "UNAVAILABLE", "required files present" if not missing else "missing: " + ", ".join(missing))
        agent_files = list((ctx.root / "intelligence/agents/research").glob("*.py"))
        orchestrator = ctx.root / "intelligence/agents/layer10_orchestrator/orchestrator.py"
        checks["agents"] = check("PASS" if orchestrator.is_file() else "WARN", f"{len(agent_files)} research modules; orchestrator {'present' if orchestrator.is_file() else 'absent'}")
        free = shutil.disk_usage(ctx.root).free
        minimum = config.get("startup_min_disk_free_bytes", 0) if config else 0
        minimum = minimum if type(minimum) in (int, float) and minimum >= 0 else 0
        checks["disk"] = check("PASS" if free >= minimum else "WARN", "free disk meets configured startup threshold" if free >= minimum else "free disk below configured startup threshold")
        if online and config is not None:
            checks["engine"], _ = self._engine_health(ctx, config, validated.get("data", {}).get("configured_mode", "unknown"))
            code, _ = self.network.get("https://www.nseindia.com/")
            checks["data_source_connectivity"] = check("PASS" if code and 200 <= code < 400 else "WARN", "NSE public endpoint reachable" if code and 200 <= code < 400 else "NSE public endpoint unavailable")
            if token_present:
                code, _ = self.network.get("https://api.upstox.com/v2/user/profile", {"Authorization": "Bearer " + self.environ["UPSTOX_ACCESS_TOKEN"]})
                checks["broker_session"] = check("PASS" if code == 200 else "BLOCKED" if code in {401, 403} else "WARN", "Upstox profile accepted" if code == 200 else "Upstox profile not verified")
            else:
                checks["broker_session"] = check("UNAVAILABLE", "broker credential absent")
            code, _ = self.network.get("http://127.0.0.1:3000/api/health")
            checks["dashboard"] = check("PASS" if code == 200 else "UNAVAILABLE", "local Grafana reachable" if code == 200 else "local Grafana unavailable")
        else:
            for name in ("engine", "data_source_connectivity", "broker_session", "dashboard"):
                checks[name] = check("UNAVAILABLE", "online probe not requested")
        return {"status": overall(checks), "checks": checks, "data": {"online": online, "configured_mode": validated.get("data", {}).get("configured_mode", "unknown")}}
