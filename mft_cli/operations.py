"""Read-only MFT run history and operational inspection."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

from .context import Context
from .output import SECRET_VALUE, redact
from .runs import RUN_ID_RE
from .services import SystemService, check


_PROM_METRIC = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{[^}]*\})?\s+[-+0-9.eE]+(?:\s+\d+)?$")
_SENSITIVE_LOG = re.compile(
    r"(?i)[\"']?(?:access[_-]?token|api[_-]?key|client[_-]?secret|password|oauth[_-]?code|"
    r"authorization|\btoken|account[_-]?(?:number|id)|client[_-]?id|order[_-]?(?:id|payload))[\"']?\s*[=:]\s*[\"']?\S+"
)


def _safe_scalar(value: object) -> str | int | float | bool | None:
    if isinstance(value, str):
        return value[:100]
    if type(value) in (int, bool):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    return None


def _read_json(path: Path, max_bytes: int = 2_000_000) -> dict | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        if path.stat().st_size > max_bytes:
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return None
    return value if isinstance(value, dict) else None


def _tail_lines(path: Path, count: int, max_bytes: int = 1_000_000) -> list[str] | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            content = handle.read(max_bytes)
        lines = content.decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
    return lines[-count:]


class RunHistoryService:
    def _root(self, ctx: Context) -> Path | None:
        root = ctx.run_dir.parent
        if root.is_symlink():
            return None
        try:
            resolved = root.resolve(strict=True)
        except OSError:
            return None
        return resolved if resolved.is_dir() else None

    def _directory(self, ctx: Context, run_id: str) -> tuple[Path, Path] | None:
        root = self._root(ctx)
        if root is None or not RUN_ID_RE.fullmatch(run_id):
            return None
        path = root / run_id
        if path.is_symlink():
            return None
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            return None
        if resolved.parent != root or not resolved.is_dir():
            return None
        return root, resolved

    def handle(self, ctx: Context, action: str, args: object) -> dict:
        if action == "list":
            limit = getattr(args, "limit", 20)
            if not 1 <= limit <= 100:
                return {"status": "BLOCKED", "checks": {"limit": check("BLOCKED", "--limit must be between 1 and 100")}}
            root = self._root(ctx)
            if root is None:
                return {"status": "UNAVAILABLE", "checks": {"runs": check("UNAVAILABLE", "MFT run directory unavailable")}}
            rows = []
            try:
                directories = [path for path in root.iterdir() if not path.is_symlink() and path.is_dir()]
            except OSError:
                return {"status": "UNAVAILABLE", "checks": {"runs": check("UNAVAILABLE", "MFT run directory unreadable")}}
            for path in directories:
                if path.name == ctx.run_id or not RUN_ID_RE.fullmatch(path.name):
                    continue
                manifest = _read_json(path / "manifest.json")
                started = _read_json(path / "started.json") or {}
                result = manifest.get("result", {}) if manifest else {}
                rows.append({
                    "run_id": path.name,
                    "started_at_utc": (manifest or {}).get("started_at_utc", started.get("started_at_utc")),
                    "command": (manifest or {}).get("command"),
                    "status": result.get("status", "RUNNING" if started else "UNKNOWN") if isinstance(result, dict) else "UNKNOWN",
                })
            rows.sort(key=lambda row: (str(row.get("started_at_utc") or ""), row["run_id"]), reverse=True)
            return {"status": "PASS", "data": {"run_root": str(root), "runs": rows[:limit], "total": len(rows)}}

        run_id = getattr(args, "target_run_id", "")
        located = self._directory(ctx, run_id)
        if located is None:
            return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", "MFT run record missing")}}
        _, directory = located
        manifest = _read_json(directory / "manifest.json")
        started = _read_json(directory / "started.json")
        if action == "show":
            if manifest is not None:
                return {"status": "PASS", "data": {"run_id": run_id, "manifest": redact(manifest)}}
            if started is not None:
                return {"status": "PASS", "data": {"run_id": run_id, "status": "RUNNING", "started": redact(started)}}
            return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", "run manifest missing or unreadable")}}
        if action == "artifacts":
            if manifest is None:
                return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", "run manifest missing or unreadable")}}
            result = manifest.get("result", {})
            values = result.get("artifacts", []) if isinstance(result, dict) else []
            artifacts, seen = [], set()
            for value in values:
                if not isinstance(value, str):
                    continue
                candidate = Path(value)
                if not candidate.is_absolute():
                    candidate = directory / candidate
                if candidate.is_symlink():
                    continue
                try:
                    resolved = candidate.resolve(strict=True)
                    resolved.relative_to(directory)
                    if not resolved.is_file() or resolved in seen:
                        continue
                    seen.add(resolved)
                    artifacts.append({"path": resolved.relative_to(directory).as_posix(), "size_bytes": resolved.stat().st_size})
                except (OSError, ValueError):
                    continue
            return {"status": "PASS", "data": {"run_id": run_id, "artifacts": artifacts}}
        if action == "logs":
            tail = getattr(args, "tail", 50)
            if not 1 <= tail <= 200:
                return {"status": "BLOCKED", "checks": {"tail": check("BLOCKED", "--tail must be between 1 and 200")}}
            lines = _tail_lines(directory / "events.jsonl", tail)
            if lines is None:
                return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "MFT event log missing or unreadable")}}
            rows = []
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append({key: str(row.get(key, ""))[:100] for key in ("ts_utc", "event", "status")})
            return {"status": "PASS", "data": {"run_id": run_id, "events": rows}}
        return {"status": "UNAVAILABLE", "checks": {"run": check("UNAVAILABLE", "unsupported run-history action")}}


class OperationsService:
    DASHBOARD_VIEWS = {
        "research": {"mode": "paper", "view": 5, "label": "RESEARCH"},
        "paper": {"mode": "paper", "view": 2, "label": "EXECUTION"},
        "live": {"mode": "live", "view": 2, "label": "EXECUTION"},
        "risk": {"mode": "paper", "view": 3, "label": "RISK"},
        "agents": {"mode": "paper", "view": 4, "label": "LOGS"},
    }
    JOB_PID_FILES = {
        "trading_engine": ("runtime/trading_firm.pid", ("trading_firm", "trading_engine")),
        "prometheus_exporter": ("runtime/prometheus_exporter.pid", ("prometheus_exporter.py",)),
        "telegram_monitor": ("runtime/telegram_monitor.pid", ("telegram_monitor.py",)),
        "full_universe_recorder": ("runtime/full_universe_batch_recorder.pid", ("full_universe_batch_recorder",)),
        "stat_arb_paper": ("runtime/stat_arb_paper_session.pid", ("stat_arb_paper_supervisor.py",)),
    }
    SERVICES = {
        "engine": {"description": "Trading engine health API", "path": "/internal/health"},
        "prometheus": {"description": "Prometheus readiness API", "url": "http://127.0.0.1:9090/-/ready"},
        "grafana": {"description": "Grafana health API", "url": "http://127.0.0.1:3000/api/health"},
    }

    def __init__(self, system: SystemService) -> None:
        self.system = system

    def dashboard(self, ctx: Context, action: str, view: str | None = None) -> dict:
        selected = self.DASHBOARD_VIEWS.get(view) if view else None
        if view and selected is None:
            return {"status": "UNAVAILABLE", "checks": {"view": check("UNAVAILABLE", "dashboard view is not allowlisted")}}
        script = ctx.root / "infrastructure/ops/monitoring/live_dashboard.py"
        if script.is_symlink() or not script.is_file():
            return {"status": "UNAVAILABLE", "checks": {"dashboard": check("UNAVAILABLE", "read-only terminal dashboard is unavailable")}}
        try:
            script.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
        except (OSError, ValueError):
            return {"status": "UNAVAILABLE", "checks": {"dashboard": check("UNAVAILABLE", "dashboard path is outside the repository")}}
        views = []
        for name, spec in self.DASHBOARD_VIEWS.items():
            command = ["./.venv/bin/python", "infrastructure/ops/monitoring/live_dashboard.py",
                       "--mode", spec["mode"], "--view", str(spec["view"])]
            views.append({"name": name, "panel": spec["label"], "destination": "terminal_dashboard",
                          "command": command, "read_only": True,
                          "mode_is_display_expectation_only": True})
        if action == "status":
            return {"status": "PASS", "data": {"dashboard": "terminal_dashboard", "available": True,
                "views": [row for row in views if view is None or row["name"] == view],
                "grafana_health_endpoint": self.SERVICES["grafana"]["url"]}}
        if action == "open":
            row = next(row for row in views if row["name"] == (view or "paper"))
            if ctx.dry_run:
                return {"status": "PASS", "data": {**row, "execution": "not_started"}}
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                return {"status": "UNAVAILABLE", "checks": {"terminal": check("UNAVAILABLE", "dashboard open requires an interactive terminal")},
                        "data": {**row, "execution": "not_started"}}
            executable = ctx.root / ".venv/bin/python"
            if not executable.is_file():
                return {"status": "UNAVAILABLE", "checks": {"python": check("UNAVAILABLE", "repository Python environment unavailable")},
                        "data": {**row, "execution": "not_started"}}
            try:
                completed = subprocess.run([str(executable), *row["command"][1:]], cwd=ctx.root, check=False)
            except OSError:
                return {"status": "UNAVAILABLE", "checks": {"dashboard": check("UNAVAILABLE", "dashboard process could not be started")},
                        "data": {**row, "execution": "not_started"}}
            status = "PASS" if completed.returncode == 0 else "FAILED"
            return {"status": status, "checks": {"dashboard": check(status, "read-only terminal dashboard exited")},
                    "data": {**row, "execution": "completed", "return_code": completed.returncode}}
        return {"status": "UNAVAILABLE", "checks": {"dashboard": check("UNAVAILABLE", "unsupported dashboard action")}}

    def _pid_job(self, ctx: Context, name: str) -> dict:
        relative, expected = self.JOB_PID_FILES[name]
        path = ctx.root / relative
        base = {"id": name, "kind": "pid_file", "pid_file": relative}
        if path.is_symlink() or not path.is_file():
            return {**base, "status": "NOT_FOUND"}
        try:
            path.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
            raw = path.read_text(encoding="ascii").strip()
        except (OSError, ValueError, UnicodeError):
            return {**base, "status": "UNKNOWN"}
        if not raw.isdigit() or len(raw) > 10 or int(raw) < 1:
            return {**base, "status": "INVALID_PID_FILE"}
        pid = int(raw)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return {**base, "status": "STOPPED"}
        except PermissionError:
            return {**base, "status": "UNKNOWN"}
        except OSError:
            return {**base, "status": "UNKNOWN"}
        try:
            command = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", errors="replace").replace("\0", " ")
        except OSError:
            return {**base, "status": "UNKNOWN"}
        matches = any(token in command for token in expected)
        return {**base, "status": "RUNNING" if matches else "STALE_PID", "process_match": matches}

    def _mft_job(self, ctx: Context, run_id: str) -> dict | None:
        root = ctx.run_dir.parent
        if root.is_symlink() or not RUN_ID_RE.fullmatch(run_id):
            return None
        path = root / run_id
        if path.is_symlink() or not path.is_dir():
            return None
        try:
            path.resolve(strict=True).relative_to(root.resolve(strict=True))
        except (OSError, ValueError):
            return None
        manifest = _read_json(path / "manifest.json")
        started = _read_json(path / "started.json")
        if manifest is None and started is None:
            return None
        result = manifest.get("result", {}) if manifest else {}
        status = result.get("status") if isinstance(result, dict) else None
        return {"id": f"mft:{run_id}", "kind": "mft_run", "status": status or "RUNNING",
                "command": (manifest or {}).get("command"),
                "started_at_utc": (manifest or started or {}).get("started_at_utc")}

    def jobs(self, ctx: Context, action: str, job_id: str | None = None) -> dict:
        if action == "status":
            if not job_id:
                return {"status": "BLOCKED", "checks": {"job": check("BLOCKED", "--job is required")}}
            if job_id.startswith("mft:"):
                row = self._mft_job(ctx, job_id[4:])
                if row is None:
                    return {"status": "UNAVAILABLE", "checks": {"job": check("UNAVAILABLE", "MFT job not found")}}
                return {"status": "PASS", "data": {"job": row}}
            if job_id not in self.JOB_PID_FILES:
                return {"status": "UNAVAILABLE", "checks": {"job": check("UNAVAILABLE", "job is not allowlisted")}}
            row = self._pid_job(ctx, job_id)
            return {"status": "PASS", "data": {"job": row}}
        if action == "list":
            rows = [self._pid_job(ctx, name) for name in self.JOB_PID_FILES]
            root = ctx.run_dir.parent
            if not root.is_symlink():
                try:
                    directories = sorted((path for path in root.iterdir() if path.is_dir() and not path.is_symlink()),
                                         key=lambda path: path.name, reverse=True)
                    for path in directories[:100]:
                        if path.name == ctx.run_id:
                            continue
                        row = self._mft_job(ctx, path.name)
                        if row is not None:
                            rows.append(row)
                except OSError:
                    pass
            return {"status": "PASS", "data": {"jobs": rows, "total": len(rows)}}
        return {"status": "UNAVAILABLE", "checks": {"jobs": check("UNAVAILABLE", "unsupported job action")}}

    def services(self, ctx: Context, action: str, name: str | None = None) -> dict:
        if action == "list":
            return {"status": "PASS", "data": {"services": [
                {"name": key, **value} for key, value in self.SERVICES.items()]}}
        selected = [name] if name else list(self.SERVICES)
        results = {}
        for key in selected:
            spec = self.SERVICES.get(key)
            if spec is None:
                return {"status": "UNAVAILABLE", "checks": {"service": check("UNAVAILABLE", "service is not allowlisted")}}
            url = spec.get("url")
            if key == "engine":
                validated = self.system.config.validate(ctx)
                config = validated.get("_config") or {}
                port = config.get("health_port", 18081)
                if type(port) is not int or not 0 < port <= 65535:
                    results[key] = {"status": "UNAVAILABLE", "detail": "configured health port invalid"}
                    continue
                url = f"http://127.0.0.1:{port}{spec['path']}"
            if key == "prometheus":
                getter = getattr(self.system.network, "get_text", None)
                code, body = getter(str(url)) if getter else (None, None)
                if code == 200:
                    results[key] = {"status": "PASS", "http_status": code, "data": {}}
                    continue
            else:
                code, body = self.system.network.get(str(url))
            if code != 200 or not isinstance(body, dict):
                results[key] = {"status": "UNAVAILABLE", "detail": "local health endpoint unavailable"}
                continue
            data = {}
            if key == "engine":
                strategy = body.get("strategy")
                data = {field: _safe_scalar(body.get(field)) for field in (
                    "ok", "mode", "paper_trade", "paused", "risk_locked", "feed_stale", "messages", "orders", "fills")}
                data["active_strategy"] = _safe_scalar(strategy.get("active")) if isinstance(strategy, dict) else None
                expected = config.get("mode")
                if expected in {"dev", "paper", "live"}:
                    data["configured_mode_match"] = body.get("mode") == expected
            else:
                data = {field: _safe_scalar(body.get(field)) for field in ("database", "version", "status")
                        if _safe_scalar(body.get(field)) is not None}
            status = "PASS" if key != "engine" or body.get("ok") is True else "WARN"
            if key == "engine" and data.get("configured_mode_match") is False:
                status = "BLOCKED"
            results[key] = {"status": status, "http_status": code, "data": data}
        statuses = [row["status"] for row in results.values()]
        overall = "BLOCKED" if "BLOCKED" in statuses else "WARN" if any(value != "PASS" for value in statuses) else "PASS"
        return {"status": overall, "checks": {key: check(row["status"], row.get("detail", "local GET completed")) for key, row in results.items()},
                "data": {"services": results}}

    def metrics(self, ctx: Context) -> dict:
        validated = self.system.config.validate(ctx)
        config = validated.get("_config") or {}
        port = config.get("health_port", 18081)
        if type(port) is not int or not 0 < port <= 65535:
            return {"status": "UNAVAILABLE", "checks": {"metrics": check("UNAVAILABLE", "configured health port invalid")}}
        url = f"http://127.0.0.1:{port}/metrics"
        getter = getattr(self.system.network, "get_text", None)
        if getter is None:
            return {"status": "UNAVAILABLE", "checks": {"metrics": check("UNAVAILABLE", "text GET transport unavailable")}}
        code, body = getter(url)
        if code != 200 or body is None:
            return {"status": "UNAVAILABLE", "checks": {"metrics": check("UNAVAILABLE", "local metrics endpoint unavailable or response exceeded 256 KiB")}}
        names, samples = set(), 0
        for line in body.splitlines():
            if not line or line.startswith("#"):
                continue
            match = _PROM_METRIC.fullmatch(line.strip())
            if match:
                names.add(match.group(1))
                samples += 1
        return {"status": "PASS", "data": {"endpoint": url, "sample_count": samples,
                "metric_count": len(names), "metric_names": sorted(names)[:100],
                "metric_names_truncated": len(names) > 100}}

    def alerts(self, ctx: Context) -> dict:
        code, body = self.system.network.get("http://127.0.0.1:9090/api/v1/alerts")
        if code == 200 and isinstance(body, dict):
            data = body.get("data")
            rows = data.get("alerts") if isinstance(data, dict) else None
            if isinstance(rows, list):
                alerts = []
                for row in rows[:100]:
                    if not isinstance(row, dict):
                        continue
                    labels = row.get("labels") if isinstance(row.get("labels"), dict) else {}
                    alerts.append({key: _safe_scalar(labels.get(key)) for key in ("alertname", "severity") if isinstance(labels.get(key), str)})
                    alerts[-1].update({key: _safe_scalar(row.get(key)) for key in ("state", "activeAt") if isinstance(row.get(key), str)})
                return {"status": "PASS", "data": {"source": "prometheus", "active_alerts": alerts, "total": len(rows)}}
        rules = _read_json(ctx.root / "infrastructure/ops/monitoring/alerts/rules.json")
        if rules is None:
            return {"status": "UNAVAILABLE", "checks": {"alerts": check("UNAVAILABLE", "Prometheus alert API and local thresholds unavailable")}}
        safe_rules = {str(key): value for key, value in rules.items()
                      if isinstance(key, str) and isinstance(value, (str, int, float, bool)) and
                      not (isinstance(value, float) and not math.isfinite(value))}
        return {"status": "WARN", "checks": {"alerts": check("WARN", "active alerts unavailable; showing configured local thresholds only")},
                "data": {"source": "local_thresholds", "active_alerts": None, "configured_thresholds": safe_rules}}

    def logs(self, ctx: Context, service: str, tail: int) -> dict:
        if service not in {"agents", "engine"}:
            return {"status": "UNAVAILABLE", "checks": {"service": check("UNAVAILABLE", "log service is not allowlisted")}}
        if not 1 <= tail <= 200:
            return {"status": "BLOCKED", "checks": {"tail": check("BLOCKED", "--tail must be between 1 and 200")}}
        if service == "agents":
            root = ctx.root / "intelligence/agents/logs"
            if root.is_symlink() or not root.is_dir():
                return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "agent log directory unavailable")}}
            try:
                root.resolve(strict=True).relative_to(ctx.root.resolve(strict=True))
            except (OSError, ValueError):
                return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "agent log directory unavailable")}}
            rows = []
            try:
                files = sorted((path for path in root.glob("*.jsonl") if not path.is_symlink()),
                               key=lambda path: path.stat().st_mtime_ns, reverse=True)[:20]
            except OSError:
                files = []
            for path in files:
                for line in _tail_lines(path, tail, max_bytes=100_000) or []:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        rows.append({"source": path.name, **{key: row.get(key) for key in ("ts_ist", "level", "agent")}})
            rows.sort(key=lambda row: str(row.get("ts_ist") or ""))
            return {"status": "PASS", "data": {"service": service, "rows": rows[-tail:]}}
        log_root = ctx.root / "logs"
        if log_root.is_symlink():
            return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "known engine logs unavailable")}}
        sources = ("logs/system.log", "logs/risk.log", "logs/latency.log")
        rows = []
        for relative in sources:
            path = ctx.root / relative
            for line in _tail_lines(path, tail) or []:
                try:
                    structured = json.loads(line)
                except ValueError:
                    structured = None
                if isinstance(structured, dict):
                    safe = json.dumps(redact(structured), sort_keys=True, ensure_ascii=False)[:500]
                else:
                    safe = "[REDACTED SENSITIVE LOG LINE]" if SECRET_VALUE.search(line) or _SENSITIVE_LOG.search(line) else line[:500]
                rows.append({"source": relative, "line": safe})
        if not rows:
            return {"status": "UNAVAILABLE", "checks": {"logs": check("UNAVAILABLE", "known engine logs unavailable")}}
        return {"status": "PASS", "data": {"service": service, "rows": rows[-tail:]}}
