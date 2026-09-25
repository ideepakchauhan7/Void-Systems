#!/usr/bin/env python3
"""MFT-103: generate an isolated paper-session config that enables the
`paper_smoke` order-path diagnostic strategy, WITHOUT ever modifying
config.yaml.

Mirrors the already-established pattern in
infrastructure/ops/scripts/prepare_stat_arb_paper_config.py: load config.yaml, apply a set
of overrides for one specific diagnostic, write the derived config under
runtime/, and record explicitly (in the emitted manifest) that config.yaml
was not mutated. That script's own generated config carries
"config_yaml_mutated": False for the same reason.

This deliberately does NOT launch the engine. See infrastructure/ops/scripts/paper_smoke_session.sh
for the thin wrapper that calls this and prints (but does not run) the launch
command -- actually running a live-feed diagnostic session is MFT-101's
scope, not this one's.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.utils import read_json, write_json  # noqa: E402
from ops.scripts.pre_market_readiness import _instrument_status  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")


def resolve_diagnostic_instrument_key(scope_path: Path, master_path: Path, today: dt.date) -> str:
    """Picks the first LIVE (neither absent from the master nor expired)
    instrument key from the point-in-time approved paper strategy scope.

    Reuses MFT-002's own _instrument_status() classifier rather than adding a
    third implementation of the absent-vs-expired check this desk already
    got wrong once (see docs/mft_readiness/evidence/mft-001-2026-09-08.md).
    Deliberately does NOT hardcode a specific instrument key: a literal like
    "NSE_FO|68407" would itself become exactly the kind of stale artifact
    this plan exists to eliminate the moment that contract expires.
    """
    scope = read_json(scope_path, {})
    keys = scope.get("instrument_keys") if isinstance(scope, dict) else None
    if not isinstance(keys, list) or not keys:
        raise SystemExit(
            f"{scope_path} has no instrument_keys -- regenerate it first "
            "(intelligence/agents/research/instrument_universe_agent.py --run-once, then "
            "intelligence/agents/research/paper_universe_tuner.py)"
        )
    master_doc = read_json(master_path, {})
    rows = master_doc.get("instruments") if isinstance(master_doc, dict) else None
    master_by_key = {
        row["instrument_key"]: row
        for row in (rows or [])
        if isinstance(row, dict) and row.get("instrument_key")
    }
    for key in keys:
        if _instrument_status(key, master_by_key, today) == "valid":
            return key
    raise SystemExit(f"no live instrument key found among {scope_path}'s {len(keys)} entries")


def resolve_equity_instrument_key(master_path: Path, symbol: str) -> str:
    """NSE cash-equity key for `symbol`, looked up by name so a split's new
    ISIN is picked up from the master rather than going stale here. Cash
    equity has a lot of 1, which the sandbox shadow needs: paper_smoke sends
    qty=1, and Upstox rejects that on any F&O contract (UDAPI1104, 2026-09-25).
    """
    master_doc = read_json(master_path, {})
    rows = master_doc.get("instruments") if isinstance(master_doc, dict) else None
    for row in rows or []:
        if (
            isinstance(row, dict)
            and row.get("segment") == "NSE_EQ"
            and row.get("type") == "EQ"
            and row.get("symbol") == symbol
            and row.get("instrument_key")
        ):
            return row["instrument_key"]
    raise SystemExit(f"{symbol} is not an NSE_EQ equity in {master_path}")


def build_diagnostic_config(
    base_cfg: dict[str, Any],
    instrument_key: str,
    run_dir: Path,
    *,
    duration_sec: int,
    health_port: int,
) -> dict[str, Any]:
    """Everything not listed here is inherited unchanged from config.yaml --
    same risk-limit *philosophy*, same broker-cap-matched order-rate limits.
    Every override below is either enabling the diagnostic, isolating its
    output from production paths, or tightening (never loosening) a limit
    for the duration of the smoke test.
    """
    cfg = dict(base_cfg)
    cfg.update(
        {
            "active_strategy": "paper_smoke",
            "observe_only": False,
            "mode": "paper",
            "paper_trade": True,
            "use_live_feed": True,
            "enable_live_execution": False,
            "execution_reports_enabled": False,
            "symbol": instrument_key,
            "instrument_keys": [instrument_key],
            # paper_smoke_strategy.h sends qty=1 on every intent regardless of
            # instrument class -- it is testing order-path mechanics, not
            # modelling a realistic F&O trade size, so a real contract's lot
            # size (e.g. NIFTY FUT's 25) would make every one of its orders
            # fail BadQuantity. Disabling this HERE, not in config.yaml,
            # mirrors the identical, already-established exception
            # prepare_stat_arb_paper_config.py makes for its own single-lot
            # diagnostic orders.
            "enforce_fo_lot_size": False,
            # Tightened well below config.yaml's production limits -- defense
            # in depth beyond paper_smoke's own self-limiting (qty=1, one
            # symbol, <=50 intents total, never adds to an existing
            # position). Order-rate limits are the one pair left AT the
            # broker cap, never raised: CLAUDE.md is explicit that raising
            # max_orders_per_second/burst_orders past 10 produces broker
            # rejections, not more throughput.
            "max_single_order_qty": 5,
            "max_position_qty": 5,
            "max_open_orders": 8,
            "max_orders_per_second": 10,
            "burst_orders": 10,
            "daily_loss_limit": 500.0,
            "max_order_value": 100000.0,
            "max_gross_exposure": 100000.0,
            "quote_cooldown_ms": 30000,
            "duration_sec": max(0, int(duration_sec)),
            "health_port": int(health_port),
            "log_dir": str(run_dir / "logs"),
            "metrics_path": str(run_dir / "metrics.csv"),
            "market_data_recording_enabled": True,
            "market_data_recording_dir": str(run_dir / "ticks"),
            "kill_switch_flag_path": str(run_dir / "kill_switch.flag"),
            # A per-session journal, not config.yaml's runtime/order_fill_journal.jsonl:
            # the engine restores positions from the journal at startup, and paper_smoke
            # never trades a symbol it already holds, so one earlier smoke fill in the
            # shared journal silences every later session (zero orders). The order
            # sequence stays shared on purpose so client order ids never repeat.
            "order_fill_journal_path": str(run_dir / "order_fill_journal.jsonl"),
            "audit_trail_path": str(run_dir / "audit_trail.jsonl"),
            # MFT-129: also place (then cancel) every accepted paper order on the
            # Upstox SANDBOX to measure real ack latency, rejects and 429s. Paper stays
            # authoritative; without UPSTOX_SANDBOX_ACCESS_TOKEN the engine runs paper-only.
            "sandbox_shadow_orders": True,
            "sandbox_shadow_calls_per_second": 4,
        }
    )
    return cfg


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate an isolated paper_smoke diagnostic session config. Never modifies config.yaml."
    )
    parser.add_argument("--base-config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--scope", type=Path, default=Path("intelligence/agents/signals/paper_strategy_scope.json"))
    parser.add_argument("--master", type=Path, default=Path("research/data/reference_data/instruments.json"))
    parser.add_argument(
        "--equity-symbol",
        default="RELIANCE",
        help="NSE cash equity to trade (lot size 1, so the sandbox shadow accepts qty=1). "
        "Pass '' to use the first live key from --scope instead.",
    )
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--duration-sec", type=int, default=1800)
    parser.add_argument("--health-port", type=int, default=18140)
    args = parser.parse_args()

    stamp = dt.datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    run_dir = args.run_dir or Path("runtime/paper_smoke_session") / stamp

    base_cfg = read_json(args.base_config, None)
    if not isinstance(base_cfg, dict):
        raise SystemExit(f"failed to read {args.base_config} as a JSON object")

    today = dt.datetime.now(IST).date()
    if args.equity_symbol:
        instrument_key = resolve_equity_instrument_key(args.master, args.equity_symbol)
    else:
        instrument_key = resolve_diagnostic_instrument_key(args.scope, args.master, today)
    cfg = build_diagnostic_config(
        base_cfg, instrument_key, run_dir, duration_sec=args.duration_sec, health_port=args.health_port
    )

    config_path = run_dir / "config.json"
    write_json(config_path, cfg)

    launch_command = (
        f"./build/trading_firm --config={config_path} "
        f"--duration-sec={args.duration_sec} --health-port={args.health_port}"
    )
    manifest = {
        "ts_ns": time.time_ns(),
        "generated_at": dt.datetime.now(IST).isoformat(),
        "run_dir": str(run_dir),
        "config_path": str(config_path),
        "base_config": str(args.base_config),
        "instrument_key": instrument_key,
        "active_strategy": "paper_smoke",
        "launch_command": launch_command,
        "not_launched_by_this_script": True,
        "safety": {
            "config_yaml_mutated": False,
            "observe_only": False,
            "enable_live_execution": False,
            "execution_reports_enabled": False,
            "sandbox_shadow_orders": cfg["sandbox_shadow_orders"],
            "enforce_fo_lot_size": False,
            "max_order_value": cfg["max_order_value"],
            "max_gross_exposure": cfg["max_gross_exposure"],
            "daily_loss_limit": cfg["daily_loss_limit"],
            "max_orders_per_second": cfg["max_orders_per_second"],
        },
    }
    write_json(Path("intelligence/agents/signals/paper_smoke_session.json"), manifest)
    write_json(run_dir / "manifest.json", manifest)
    print(json.dumps(manifest, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
