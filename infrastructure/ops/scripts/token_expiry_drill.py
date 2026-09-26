#!/usr/bin/env python3
"""MFT-067: the once-per-campaign token expiry drill. Non-counting; places no orders.

Starts the paper engine, observe-only and with the sandbox shadow off, on a FAKE
expired token (a JWT-shaped string this script makes up; no real credential is
used). It then checks that the engine fails safe:

  * the feed is refused by Upstox (an authentication error is logged);
  * no order is submitted;
  * the engine exits without crashing;
  * neither the fake token nor the real one from .env appears in any file the run wrote.

Writes booleans and counts only to intelligence/agents/reports/token_drill/<stamp>.json.
Exit 0 when the drill passes.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
for sub in ("intelligence", "infrastructure", "research"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

from agents.shared.utils import read_json, write_json  # noqa: E402
from ops.scripts.prepare_paper_smoke_config import resolve_equity_instrument_key  # noqa: E402
from ops.scripts.token_validity import AUTH_MARKERS  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")


def fake_expired_token() -> str:
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{b64({'alg': 'HS256', 'typ': 'JWT'})}.{b64({'sub': 'MFT067DRILL', 'exp': 1})}.{secrets.token_urlsafe(24)}"


def real_token() -> str:
    env_file = ROOT / ".env"
    if not env_file.is_file():
        return ""
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("UPSTOX_ACCESS_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def drill_config(base: dict, instrument_key: str, run_dir: Path, duration_sec: int, health_port: int) -> dict:
    cfg = dict(base)
    cfg.update({
        "active_strategy": "observe_only", "observe_only": True, "mode": "paper", "paper_trade": True,
        "use_live_feed": True, "enable_live_execution": False, "execution_reports_enabled": False,
        "sandbox_shadow_orders": False, "execution_profiles": {},
        "symbol": instrument_key, "instrument_keys": [instrument_key],
        "duration_sec": duration_sec, "health_port": health_port,
        "log_dir": str(run_dir / "logs"), "metrics_path": str(run_dir / "metrics.csv"),
        "market_data_recording_enabled": False, "kill_switch_flag_path": str(run_dir / "kill_switch.flag"),
        "order_fill_journal_path": str(run_dir / "journal.jsonl"), "audit_trail_path": str(run_dir / "audit.jsonl"),
        "portfolio_state_path": str(run_dir / "portfolio_state.json"),
    })
    return cfg


def contains_anywhere(root: Path, needle: str) -> int:
    """Files under `root` that contain `needle`; never reports where in the file."""
    if not needle:
        return 0
    return sum(1 for p in root.rglob("*") if p.is_file() and needle in p.read_text(encoding="utf-8", errors="ignore"))


def evaluate(run_dir: Path, exit_code: int, fake: str, real: str) -> dict:
    logs = run_dir / "logs"
    # The feed reports the rejection reason on stdout only; system.log just says feed_disconnect.
    text = "".join(p.read_text(encoding="utf-8", errors="ignore")
                   for p in (logs / "system.log", logs / "errors.log", run_dir / "engine.out") if p.is_file())
    auth_errors = sum(1 for line in text.splitlines() if any(m in line for m in AUTH_MARKERS))
    orders = 0
    metrics = run_dir / "metrics.csv"
    if metrics.is_file():
        for line in metrics.read_text().splitlines():
            if line.startswith("orders,"):
                orders = int(float(line.split(",", 1)[1] or 0))
    journal = run_dir / "journal.jsonl"
    submits = sum('"event":"submit"' in line for line in journal.read_text().splitlines()) if journal.is_file() else 0
    checks = {
        "feed_refused_with_auth_error": auth_errors > 0,
        "no_order_submitted": orders == 0 and submits == 0,
        "engine_exited_without_crash": exit_code >= 0,  # negative = killed by a signal
        "fake_token_in_no_file": contains_anywhere(run_dir, fake) == 0,
        "real_token_in_no_file": contains_anywhere(run_dir, real) == 0,
    }
    return {"checks": checks, "passed": all(checks.values()), "auth_errors_logged": auth_errors,
            "orders": orders, "journal_submits": submits, "exit_code": exit_code}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--duration-sec", type=int, default=90)
    parser.add_argument("--health-port", type=int, default=18150)
    parser.add_argument("--equity-symbol", default="RELIANCE")
    args = parser.parse_args()
    stamp = dt.datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    run_dir = ROOT / "runtime" / "token_drill" / stamp
    base = read_json(ROOT / "config.yaml", None)
    key = resolve_equity_instrument_key(ROOT / "research/data/reference_data/instruments.json", args.equity_symbol)
    config_path = run_dir / "config.json"
    write_json(config_path, drill_config(base, key, run_dir, args.duration_sec, args.health_port))
    fake = fake_expired_token()
    env = {k: v for k, v in os.environ.items() if not k.startswith("UPSTOX_")}
    env["UPSTOX_ACCESS_TOKEN"] = fake  # the environment wins over .env in the engine
    with (run_dir / "engine.out").open("w") as out:
        rc = subprocess.run([str(ROOT / "build/trading_firm"), "--mode=paper", f"--config={config_path}",
                             f"--duration-sec={args.duration_sec}", f"--health-port={args.health_port}"],
                            cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT,
                            timeout=args.duration_sec + 120).returncode
    result = {"schema": "mft-067-token-drill-v1", "generated_at": dt.datetime.now(IST).isoformat(),
              "run_dir": str(run_dir.relative_to(ROOT)), "instrument_key": key, "sandbox_shadow_orders": False,
              **evaluate(run_dir, rc, fake, real_token())}
    report = ROOT / "intelligence/agents/reports/token_drill" / f"{stamp}.json"
    write_json(report, result)
    print(json.dumps({"passed": result["passed"], "checks": result["checks"], "report": str(report.relative_to(ROOT))}))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
