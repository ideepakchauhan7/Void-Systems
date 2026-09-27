#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "intelligence"))
sys.path.insert(0, str(REPO_ROOT / "research"))

from agents.shared.agent_base import load_dotenv  # noqa: E402
from agents.shared.config_manager import ConfigManager  # noqa: E402
from agents.shared.firm_management import latest_file, safe_float, today_ist, write_report  # noqa: E402
from agents.shared.internal_api_client import InternalAPIClient  # noqa: E402
from agents.shared.utils import read_json  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")

# MFT-073 single-interpreter policy: research and tests run under
# .venv/bin/python, never bare python3, because this repo has hit real
# drift between the two (see CLAUDE.md's 2026-09-07 entry). Resolved
# absolute against REPO_ROOT rather than a relative ".venv/bin/python",
# so the orchestrator subprocess below still finds the right interpreter
# regardless of what directory this script itself was invoked from.
VENV_PYTHON = str(REPO_ROOT / ".venv" / "bin" / "python")


def check_previous_day_pnl_reconciliation(
    reports_dir: Path = REPO_ROOT / "intelligence/agents/reports",
    now: datetime | None = None,
) -> dict[str, Any]:
    now = (now or datetime.now(IST)).astimezone(IST)
    for day in (now.date(), now.date() - timedelta(days=1)):
        path = reports_dir / f"reconciliation_{day:%Y%m%d}.json"
        if not path.exists():
            continue
        report = read_json(path, {})
        try:
            generated = datetime.fromisoformat(report["generated_at"])
            if generated.tzinfo is None:
                raise ValueError("reconciliation timestamp has no timezone")
            generated = generated.astimezone(IST)
            valid = (
                report["date"] == day.isoformat()
                and generated.date() in {day, now.date()}
                and generated <= now
                and report["reconciliation_status"] == "clean"
                and report["broker_available"] is True
                and report["paper_mode"] is False
                and report["action_required"] is False
                and not report["unmatched_fills"]
                and not report["field_mismatches"]
                and all(type(report[key]) is int for key in ("total_fills", "matched_fills", "broker_fills"))
                and report["total_fills"] == report["matched_fills"] == report["broker_fills"]
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            valid = False
        return {"status": "PASS" if valid else "BLOCKED", "path": str(path)}
    return {"status": "BLOCKED", "reason": "same-or-prior-day reconciliation report missing"}


def set_previous_day_pnl_reconciled(
    config_path: Path,
    reports_dir: Path = REPO_ROOT / "intelligence/agents/reports",
    now: datetime | None = None,
) -> dict[str, Any]:
    if os.getenv("AGENT_TEST_MODE") == "true":
        raise RuntimeError("test mode cannot update the live reconciliation gate")
    if not config_path.is_file():
        raise FileNotFoundError(config_path)
    result = check_previous_day_pnl_reconciliation(reports_dir, now)
    value = result["status"] == "PASS"
    config = ConfigManager(config_path)
    if config.get("previous_day_pnl_reconciled") is not value:
        config.write_param("root", "previous_day_pnl_reconciled", value)
    if config.get("previous_day_pnl_reconciled") is not value:
        raise RuntimeError("reconciliation gate update did not persist")
    return result


def check_credentials() -> dict[str, Any]:
    required = ["UPSTOX_ACCESS_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
    sandbox = ["UPSTOX_SANDBOX_ACCESS_TOKEN"]
    missing = [key for key in required if not os.getenv(key)]
    missing_sandbox = [key for key in sandbox if not os.getenv(key)]
    return {
        "status": "PASS" if not missing else "BLOCKED",
        "missing": missing,
        "sandbox_status": "PASS" if not missing_sandbox else "WARN",
        "sandbox_missing": missing_sandbox,
    }


async def check_internal_health() -> dict[str, Any]:
    api = InternalAPIClient()
    try:
        health = await api.get_health()
        risk = await api.get_risk_metrics()
        return {"status": "PASS" if isinstance(health, dict) else "WARN", "health": health, "risk": risk}
    finally:
        await api.close()


def run_cmd(name: str, cmd: list[str], timeout: int = 120, env: dict[str, str] | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, check=False, env=env)
        return {
            "name": name,
            "status": "PASS" if proc.returncode == 0 else "FAIL",
            "returncode": proc.returncode,
            "duration_ms": round((time.perf_counter() - started) * 1000, 3),
            "stdout_tail": proc.stdout[-2000:],
            "stderr_tail": proc.stderr[-2000:],
        }
    except subprocess.TimeoutExpired as exc:
        return {"name": name, "status": "FAIL", "returncode": 124, "duration_ms": round((time.perf_counter() - started) * 1000, 3), "error": str(exc)}
    except Exception as exc:
        return {"name": name, "status": "FAIL", "returncode": 127, "duration_ms": round((time.perf_counter() - started) * 1000, 3), "error": str(exc)}


def check_config() -> dict[str, Any]:
    cfg = read_json("config.yaml", {})
    mode = str(cfg.get("mode") or os.getenv("VOID_SYSTEMS_MODE") or "paper").lower()
    use_live_feed = bool(cfg.get("use_live_feed"))
    paper_trade = bool(cfg.get("paper_trade", mode == "paper"))
    keys = cfg.get("instrument_keys", [])
    instrument_count = len(keys) if isinstance(keys, list) else 0
    scope = cfg.get("paper_strategy_scope", {}) if isinstance(cfg.get("paper_strategy_scope"), dict) else {}
    scope_keys = scope.get("instrument_keys", []) if isinstance(scope.get("instrument_keys"), list) else []
    universe = read_json(REPO_ROOT / "research/data/universe/approved_trading_universe_latest.json", {})
    approved_keys = set()
    if isinstance(universe, dict):
        for row in universe.get("approved_trading_universe", {}).get("tier_a_core", []) or []:
            if isinstance(row, dict) and row.get("instrument_key"):
                approved_keys.add(str(row["instrument_key"]))
    non_approved = [key for key in keys if approved_keys and key not in approved_keys]
    issues = []
    warnings = []
    if mode != "paper":
        issues.append("mode is not paper")
    if not use_live_feed:
        issues.append("use_live_feed is false")
    if not paper_trade:
        issues.append("paper_trade is false")
    if instrument_count <= 0:
        issues.append("instrument_keys empty")
    if not scope or scope.get("policy", {}).get("source_mode") not in {"approved_trading_universe", "active_instrument_ranking_fallback"}:
        warnings.append("paper_strategy_scope not generated from approved universe")
    if scope_keys and set(scope_keys) != set(keys):
        warnings.append("paper_strategy_scope keys differ from root instrument_keys")
    if non_approved:
        warnings.append(f"{len(non_approved)} root instrument_keys are outside approved tier_a universe")
    return {
        "status": "PASS" if not issues and not warnings else "WARN",
        "mode": mode,
        "use_live_feed": use_live_feed,
        "paper_trade": paper_trade,
        "instrument_count": instrument_count,
        "paper_strategy_scope_count": len(scope_keys),
        "paper_strategy_scope_source_mode": scope.get("policy", {}).get("source_mode"),
        "paper_strategy_scope_requires_review": bool(scope.get("requires_review")),
        "approved_universe_count": len(approved_keys),
        "non_approved_root_keys": non_approved[:20],
        "issues": issues,
        "warnings": warnings,
    }


def _instrument_status(key: str, master_by_key: dict[str, dict[str, Any]], today: date) -> str:
    """Classifies one configured instrument key as 'valid', 'absent', or 'expired'.

    A row missing entirely from the live master and a row present with a past
    expiry are treated as the SAME failure. Verified against real data
    (docs/mft_readiness/evidence/mft-001-2026-09-08.md): the May-2026 NIFTY
    option series this desk had configured did not linger in the master with
    a past expiry date -- it rolled off and disappeared, 19 of 23 configured
    keys going straight to "not found". A check that only compared expiry
    dates would have missed that entirely.
    """
    row = master_by_key.get(key)
    if not row:
        return "absent"
    expiry_raw = row.get("expiry")
    if not expiry_raw:
        return "valid"  # equities/indices carry no expiry and never fail this check
    try:
        expiry_date = datetime.fromtimestamp(int(expiry_raw) / 1000, tz=timezone.utc).date()
    except (TypeError, ValueError):
        return "valid"  # an unparsable expiry is a data-quality issue elsewhere, not a false failure here
    return "expired" if expiry_date < today else "valid"


def check_instrument_expiry(
    instrument_keys: list[str] | None = None,
    master_rows: list[dict[str, Any]] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """MFT-002: fails preflight if any configured instrument_keys entry is
    absent from, or expired in, the live Upstox instrument master.

    Parameters are optional and read from config.yaml / the on-disk master by
    default; they are exposed so this can be unit-tested without file I/O.
    Returns status FAIL (a preflight blocker -> non-zero exit) if any key is
    absent or expired, PASS otherwise -- including when instrument_keys is
    empty, since check_config() already flags that condition separately.
    """
    if instrument_keys is None:
        cfg = read_json("config.yaml", {})
        raw_keys = cfg.get("instrument_keys") if isinstance(cfg, dict) else None
        instrument_keys = raw_keys if isinstance(raw_keys, list) else []
    if master_rows is None:
        master_doc = read_json(REPO_ROOT / "research/data/reference_data/instruments.json", {})
        raw_rows = master_doc.get("instruments") if isinstance(master_doc, dict) else None
        master_rows = raw_rows if isinstance(raw_rows, list) else []
    if today is None:
        today = datetime.now(IST).date()

    master_by_key = {
        row["instrument_key"]: row
        for row in master_rows
        if isinstance(row, dict) and row.get("instrument_key")
    }

    absent: list[str] = []
    expired: list[str] = []
    valid: list[str] = []
    for key in instrument_keys:
        result = _instrument_status(key, master_by_key, today)
        (absent if result == "absent" else expired if result == "expired" else valid).append(key)

    bad = absent + expired
    return {
        "status": "FAIL" if bad else "PASS",
        "as_of": today.isoformat(),
        "instrument_count": len(instrument_keys),
        "valid_count": len(valid),
        "absent_count": len(absent),
        "expired_count": len(expired),
        "absent_keys": absent[:50],
        "expired_keys": expired[:50],
        "master_row_count": len(master_rows),
    }


def check_paper_universe() -> dict[str, Any]:
    universe = read_json(REPO_ROOT / "research/data/universe/approved_trading_universe_latest.json", {})
    scope = read_json(REPO_ROOT / "intelligence/agents/signals/paper_strategy_scope.json", {})
    if not isinstance(universe, dict) or not universe:
        return {"status": "WARN", "reason": "approved universe artifact missing"}
    if not isinstance(scope, dict) or not scope:
        return {"status": "WARN", "reason": "paper strategy scope artifact missing"}
    summary = universe.get("summary", {})
    quality = universe.get("data_quality", {})
    count = int(scope.get("instrument_count") or 0)
    status = "PASS" if count > 0 else "WARN"
    return {
        "status": status,
        "instrument_count": count,
        "source": scope.get("source"),
        "source_mode": scope.get("policy", {}).get("source_mode"),
        "requires_review": bool(scope.get("requires_review")),
        "approved_universe_summary": summary,
        "data_quality": quality,
    }


def check_hermes_openclaw() -> dict[str, Any]:
    hermes = latest_file("intelligence/agents/reports/hermes/hermes_review_*.md")
    openclaw = REPO_ROOT / "intelligence/openclaw/workspace/TOOLS.md"
    skills_path = REPO_ROOT / "intelligence/openclaw/workspace/skills"
    skills = list(skills_path.glob("*/SKILL.md")) if skills_path.exists() else []
    return {
        "status": "PASS" if hermes and openclaw.exists() else "WARN",
        "latest_hermes_review": str(hermes) if hermes else "",
        "openclaw_tools": str(openclaw) if openclaw.exists() else "",
        "openclaw_skill_count": len(skills),
    }


def check_sandbox_probe(run_probe: bool, test_mode: bool) -> dict[str, Any]:
    artifact = latest_file("research/data/analytics/session_tests/**/upstox_order_latency_probe.json") or latest_file("research/data/analytics/session_tests/upstox_order_latency_probe.json")
    if run_probe and not test_mode:
        cmd = [str(REPO_ROOT / "infrastructure/ops/scripts/upstox_sandbox_order_latency_probe.sh")]
        result = run_cmd("sandbox_order_ack_probe", cmd, timeout=180)
        artifact = latest_file("research/data/analytics/session_tests/**/upstox_order_latency_probe.json") or artifact
        result["artifact"] = str(artifact) if artifact else ""
        return result
    payload = read_json(artifact, {}) if artifact else {}
    return {"status": "PASS" if artifact and payload.get("status") in {"PASS", "OK"} else "WARN", "artifact": str(artifact) if artifact else "", "last_status": payload.get("status", "")}


def check_feed_artifacts() -> dict[str, Any]:
    recorder = read_json(REPO_ROOT / "intelligence/agents/signals/full_universe_batch_recorder.json", {})
    ranking = read_json(REPO_ROOT / "intelligence/agents/signals/active_instrument_ranking.json", {})
    latest_tick = latest_file("research/data/market_data/full_universe_live_ticks/**/ticks.jsonl")
    age_s = time.time() - latest_tick.stat().st_mtime if latest_tick and latest_tick.exists() else 999999.0
    return {
        "status": "PASS" if latest_tick and age_s < 24 * 3600 else "WARN",
        "latest_tick_path": str(latest_tick) if latest_tick else "",
        "latest_tick_age_s": round(age_s, 3),
        "recorder_summary": recorder.get("summary", {}),
        "active_ranking_count": len(ranking.get("ranked", [])) if isinstance(ranking, dict) else 0,
    }


def check_disk_headroom(
    recording_dir: str | Path | None = None,
    min_free_gb: float | None = None,
    disk_usage: Any = None,
) -> dict[str, Any]:
    """MFT-014: fails preflight when the market-data recording volume is too
    low on free space.

    A session that starts with headroom already exhausted has no in-session
    signal today -- MarketDataRecorder::open_for_today() fails silently on
    disk-full (incrementing its internal dropped_ counter, per the recorder's
    own dropped() accessor), and that counter is not currently wired into
    the engine's live /metrics output at all (a separate, [CORE-AUTH] gap
    tracked as MFT-110; see that item's notes for why -- the live endpoint
    turns out to be a hand-duplicated, incomplete re-implementation that
    never reads MarketDataRecorder at all). A pre-session disk check is the
    one piece of this problem answerable without touching apps/trading-core/.

    `recording_dir` defaults to config.yaml's own market_data_recording_dir
    (the exact directory the recorder will write into). The directory
    itself may not exist yet on a fresh session -- the recorder creates it
    lazily on the first tick -- so this walks up to the nearest existing
    ancestor before measuring free space; disk headroom is a property of
    the volume, not of a specific not-yet-created subdirectory.

    `min_free_gb` defaults to VOID_SYSTEMS_MARKET_DATA_MIN_FREE_GB (5.0) --
    a conservative default, not a measured one: this repo has no recorded
    figure for a session's actual tick-recording volume to calibrate
    against, and 5 GB is stated as a starting point to be revised once one
    exists, not a validated number.

    `disk_usage` is injectable (defaults to shutil.disk_usage) so this is
    unit-testable without touching the real filesystem.
    """
    if recording_dir is None:
        cfg = read_json("config.yaml", {})
        recording_dir = cfg.get("market_data_recording_dir") if isinstance(cfg, dict) else None
        recording_dir = recording_dir or REPO_ROOT / "research/data/market_data"
    if min_free_gb is None:
        min_free_gb = float(os.getenv("VOID_SYSTEMS_MARKET_DATA_MIN_FREE_GB", "5.0"))
    if disk_usage is None:
        disk_usage = shutil.disk_usage

    target = Path(recording_dir)
    checked_path = target
    while not checked_path.exists():
        parent = checked_path.parent
        if parent == checked_path:
            break
        checked_path = parent

    try:
        usage = disk_usage(checked_path)
    except OSError as exc:
        return {
            "status": "WARN",
            "reason": f"could not stat {checked_path}: {exc}",
            "recording_dir": str(target),
        }

    free_gb = usage.free / (1024 ** 3)
    return {
        "status": "PASS" if free_gb >= min_free_gb else "FAIL",
        "recording_dir": str(target),
        "checked_path": str(checked_path),
        "free_gb": round(free_gb, 2),
        "min_free_gb": min_free_gb,
        "total_gb": round(usage.total / (1024 ** 3), 2),
    }


async def run_readiness(args: argparse.Namespace) -> dict[str, Any]:
    load_dotenv(REPO_ROOT / ".env")
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT / "intelligence"), str(REPO_ROOT / "research"), env.get("PYTHONPATH", "")]
    )
    env["AGENT_TEST_MODE"] = "true" if args.test else env.get("AGENT_TEST_MODE", "")
    checks: dict[str, Any] = {
        "credentials": check_credentials(),
        "config_preflight": check_config(),
        "instrument_expiry": check_instrument_expiry(),
        "disk_headroom": check_disk_headroom(),
        "paper_universe": check_paper_universe(),
        "internal_health": await check_internal_health(),
        "hermes_openclaw": check_hermes_openclaw(),
        "feed_artifacts": check_feed_artifacts(),
        "sandbox_order_ack": check_sandbox_probe(args.run_sandbox_probe, args.test),
    }
    if Path("./build/latency_regression").exists() and not args.skip_latency:
        checks["latency_regression"] = run_cmd("latency_regression", ["./build/latency_regression"], timeout=120)
    else:
        checks["latency_regression"] = {"status": "WARN", "reason": "latency_regression binary missing or skipped"}
    blockers = []
    warnings = []
    for name, check in checks.items():
        status = str(check.get("status", "")).upper() if isinstance(check, dict) else "WARN"
        if status in {"FAIL", "BLOCKED"}:
            blockers.append(name)
        elif status == "WARN":
            warnings.append(name)
    report = {
        "date": today_ist(),
        "generated_at": datetime.now(IST).isoformat(),
        "mode": "paper",
        "status": "BLOCKED" if blockers else ("WARN" if warnings else "PASS"),
        "blockers": blockers,
        "warnings": warnings,
        "checks": checks,
    }
    path = write_report(REPO_ROOT / f"intelligence/agents/reports/pre_market_readiness_{today_ist(compact=True)}.json", report)
    report["path"] = str(path)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="VOID SYSTEMS pre-market readiness check.")
    parser.add_argument("--set-pnl-reconciliation-flag", action="store_true")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--run-sandbox-probe", action="store_true")
    parser.add_argument("--skip-latency", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.set_pnl_reconciliation_flag:
        if args.test:
            parser.error("--test cannot update the reconciliation gate")
        result = set_previous_day_pnl_reconciled(args.config)
        print(json.dumps(result, separators=(",", ":")))
        return 0 if result["status"] == "PASS" else 10
    report = asyncio.run(run_readiness(args))
    print(json.dumps({"ok": report["status"] != "BLOCKED", "status": report["status"], "blockers": report["blockers"], "warnings": report["warnings"], "path": report["path"]}, separators=(",", ":")))
    return 0 if report["status"] != "BLOCKED" else 10


if __name__ == "__main__":
    raise SystemExit(main())
