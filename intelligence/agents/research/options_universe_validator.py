#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, read_json, safe_float, telegram_send, write_report  # noqa: E402
from agents.shared.internal_api_client import InternalAPIClient  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
ROOT = Path(__file__).resolve().parents[2]
AGENT = "options_universe_validator"

INDEX_UNDERLYINGS = ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY")
REQUIRED_RULE_BLOCKS = {"deep_otm_gt_3_strikes", "spread_gt_5_ticks", "fno_ban", "stale_or_missing_feed"}
DEFAULT_APPROVED_UNIVERSE = Path("research/data/universe/approved_trading_universe_latest.json")
DEFAULT_SIGNAL_PATH = Path("intelligence/agents/signals/options_universe_validation.json")
DEFAULT_ANALYTICS_DIR = Path("research/data/analytics/research")


def now_ist() -> datetime:
    return datetime.now(IST)


def today_key() -> str:
    return now_ist().strftime("%Y%m%d")


def parse_expiry(value: Any) -> datetime | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        raw = float(value)
        if raw > 10_000_000_000:
            raw /= 1000.0
        return datetime.fromtimestamp(raw, IST)
    except Exception:
        return None


def normalize_symbol(value: Any) -> str:
    return " ".join(str(value or "").upper().split())


def infer_underlying(row: dict[str, Any]) -> str:
    symbol = normalize_symbol(row.get("symbol"))
    if " FUT " in f" {symbol} ":
        return symbol.split(" FUT ", 1)[0].strip()
    parts = symbol.split()
    if len(parts) >= 5 and parts[1].replace(".", "", 1).isdigit() and parts[2] in {"CE", "PE"}:
        return parts[0]
    return normalize_symbol(row.get("underlying") or symbol)


def option_side(row: dict[str, Any]) -> str:
    typ = normalize_symbol(row.get("type"))
    if typ in {"CE", "PE"}:
        return typ
    symbol = normalize_symbol(row.get("symbol"))
    if " CE " in f" {symbol} ":
        return "CE"
    if " PE " in f" {symbol} ":
        return "PE"
    return ""


def is_option(row: dict[str, Any]) -> bool:
    return normalize_symbol(row.get("type")) in {"CE", "PE"} or option_side(row) in {"CE", "PE"}


def is_unexpired(row: dict[str, Any], as_of: datetime) -> bool:
    expiry = parse_expiry(row.get("expiry"))
    return expiry is not None and expiry.date() >= as_of.date()


def compact_option(row: dict[str, Any], distance_from_atm: int | None = None) -> dict[str, Any]:
    expiry = parse_expiry(row.get("expiry"))
    return {
        "instrument_key": row.get("instrument_key"),
        "symbol": row.get("symbol"),
        "segment": row.get("segment"),
        "underlying": infer_underlying(row),
        "expiry": expiry.date().isoformat() if expiry else None,
        "strike": safe_float(row.get("strike")),
        "side": option_side(row),
        "lot_size": int(safe_float(row.get("lot_size"), 0)),
        "tick_size": safe_float(row.get("tick_size")),
        "distance_from_atm": distance_from_atm,
    }


def resolve_internal_api_url(cli_url: str | None) -> str:
    if cli_url:
        return cli_url.rstrip("/")
    env_url = os.getenv("INTERNAL_API_URL")
    if env_url:
        return env_url.rstrip("/")
    manifest = read_json("runtime/session_manifest.json", {})
    if isinstance(manifest, dict):
        health_url = str(manifest.get("health_url") or "")
        if health_url.endswith("/internal/health"):
            return health_url[: -len("/internal/health")].rstrip("/")
    return "http://127.0.0.1:18081"


async def fetch_health(base_url: str, *, test_mode: bool = False) -> dict[str, Any]:
    if test_mode:
        return {
            "ok": True,
            "mode": "paper",
            "paper_trade": True,
            "paused": False,
            "risk_locked": False,
            "last_tick_timestamp": time.time_ns(),
            "tick_count_per_minute": 5000,
            "instruments": {f"NSE_EQ|TEST{i}": {"ltp": 100 + i} for i in range(7)},
        }
    api = InternalAPIClient(base_url=base_url, timeout=0.5)
    try:
        return await api.get_health()
    finally:
        await api.close()


def load_instruments(path: Path = Path("research/data/reference_data/instruments.json")) -> list[dict[str, Any]]:
    payload = read_json(path, {})
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    rows = payload.get("instruments") if isinstance(payload, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def load_fo_ban_symbols(universe: dict[str, Any]) -> set[str]:
    symbols: set[str] = set()
    for item in universe.get("blocked_universe", {}).get("fo_ban_symbols", []) or []:
        symbols.add(normalize_symbol(item))
    for path in (Path("intelligence/agents/signals/fo_ban_list.json"), Path("research/data/market_data/fo_ban_list.json")):
        payload = read_json(path, {})
        rows = payload.get("symbols") if isinstance(payload, dict) else payload if isinstance(payload, list) else []
        if not isinstance(rows, list):
            continue
        for item in rows:
            if isinstance(item, str):
                symbols.add(normalize_symbol(item))
            elif isinstance(item, dict):
                symbols.add(normalize_symbol(item.get("symbol") or item.get("underlying")))
    return {s for s in symbols if s}


def parse_spot_overrides(values: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for raw in values:
        if "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        spot = safe_float(value)
        if spot > 0:
            out[normalize_symbol(key)] = spot
    return out


def infer_live_spots(health: dict[str, Any], overrides: dict[str, float]) -> tuple[dict[str, float], dict[str, str]]:
    spots = dict(overrides)
    sources = {key: "cli_override" for key in spots}
    instruments = health.get("instruments", {})
    rows: list[tuple[str, dict[str, Any]]] = []
    if isinstance(instruments, dict):
        rows = [(str(key), value) for key, value in instruments.items() if isinstance(value, dict)]
    elif isinstance(instruments, list):
        rows = [(str(row.get("instrument_key") or row.get("symbol") or ""), row) for row in instruments if isinstance(row, dict)]

    for key, row in rows:
        symbol = normalize_symbol(row.get("symbol") or key)
        candidate_underlying = ""
        for underlying in INDEX_UNDERLYINGS:
            if symbol == underlying or symbol.endswith(f"|{underlying}") or f" {underlying} " in f" {symbol} ":
                candidate_underlying = underlying
                break
        if not candidate_underlying or candidate_underlying in spots:
            continue
        ltp = safe_float(row.get("ltp") or row.get("last_price") or row.get("mid"))
        if ltp > 0:
            spots[candidate_underlying] = ltp
            sources[candidate_underlying] = "internal_health"
    return spots, sources


def validate_feed_gate(health: dict[str, Any], *, min_instruments: int, max_stale_seconds: float) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    instruments = health.get("instruments", {})
    instrument_count = len(instruments) if isinstance(instruments, (dict, list)) else 0
    tick_count = safe_float(health.get("tick_count_per_minute"))
    last_tick_ns = int(safe_float(health.get("last_tick_timestamp")))
    stale_seconds = None
    if last_tick_ns > 0:
        stale_seconds = max(0.0, (time.time_ns() - last_tick_ns) / 1_000_000_000.0)

    if not health.get("ok"):
        blockers.append("engine_health_not_ok")
    if health.get("paper_trade") is not True:
        blockers.append("not_paper_trade")
    if bool(health.get("paused")):
        blockers.append("engine_paused")
    if bool(health.get("risk_locked")):
        blockers.append("risk_locked")
    if instrument_count < min_instruments:
        blockers.append(f"instrument_count_lt_{min_instruments}")
    if tick_count < 1:
        blockers.append("no_live_ticks")
    if stale_seconds is not None and stale_seconds > max_stale_seconds:
        blockers.append("feed_stale")
    if stale_seconds is None:
        warnings.append("last_tick_timestamp_missing")

    return {
        "ok": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "metrics": {
            "instrument_count": instrument_count,
            "tick_count_per_minute": tick_count,
            "stale_seconds": round(stale_seconds, 3) if stale_seconds is not None else None,
            "paper_trade": bool(health.get("paper_trade")),
            "paused": bool(health.get("paused")),
            "risk_locked": bool(health.get("risk_locked")),
        },
    }


def validate_rule_gate(universe: dict[str, Any]) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    approved = universe.get("approved_trading_universe", {}) if isinstance(universe, dict) else {}
    policy = approved.get("activation_policy", {}) if isinstance(approved, dict) else {}
    rules = approved.get("index_options_dynamic_rules", []) if isinstance(approved, dict) else []
    rule_by_underlying = {normalize_symbol(rule.get("underlying")): rule for rule in rules if isinstance(rule, dict)}

    if not universe:
        blockers.append("approved_universe_missing")
    if policy.get("auto_apply_to_live_execution") is not False:
        blockers.append("auto_apply_to_live_execution_not_false")
    if policy.get("deep_otm_options_blocked") is not True:
        blockers.append("deep_otm_options_not_blocked")
    if policy.get("requires_fo_ban_clear") is not True:
        blockers.append("fo_ban_clear_not_required")
    if safe_float(policy.get("requires_spread_lte_ticks"), 999.0) > 5.0:
        blockers.append("spread_tick_limit_gt_5")

    missing = [u for u in INDEX_UNDERLYINGS if u not in rule_by_underlying]
    if missing:
        blockers.append("missing_option_rules:" + ",".join(missing))

    per_rule: dict[str, Any] = {}
    for underlying in INDEX_UNDERLYINGS:
        rule = rule_by_underlying.get(underlying, {})
        rule_blockers: list[str] = []
        blocks = set(str(x) for x in rule.get("blocks", []) if x)
        if rule.get("approval_status") != "DYNAMIC_RULE":
            rule_blockers.append("approval_status_not_dynamic_rule")
        if rule.get("trade_allowed_today") is not False:
            rule_blockers.append("trade_allowed_today_not_false")
        if not REQUIRED_RULE_BLOCKS.issubset(blocks):
            rule_blockers.append("missing_required_blocks")
        if safe_float(rule.get("instrument_count")) <= 0:
            rule_blockers.append("no_options_in_master")
        if safe_float(rule.get("strike_count")) < 5:
            rule_blockers.append("strike_count_lt_5")
        if not rule.get("available_expiries_sample"):
            rule_blockers.append("no_expiry_sample")
        per_rule[underlying] = {
            "ok": not rule_blockers,
            "blockers": rule_blockers,
            "instrument_count": int(safe_float(rule.get("instrument_count"))),
            "strike_count": int(safe_float(rule.get("strike_count"))),
            "expiries_sample": rule.get("available_expiries_sample", [])[:3],
        }
        blockers.extend(f"{underlying}:{item}" for item in rule_blockers)

    quality = universe.get("data_quality", {}) if isinstance(universe, dict) else {}
    if quality and not quality.get("activation_allowed"):
        warnings.append(
            "data_quality_activation_blocked:"
            + str(quality.get("classification") or "UNKNOWN")
        )

    return {
        "ok": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "per_rule": per_rule,
        "policy": policy,
        "data_quality": quality,
    }


def group_options(instruments: list[dict[str, Any]], as_of: datetime) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in instruments:
        if not is_option(row):
            continue
        if normalize_symbol(row.get("segment")) != "NSE_FO":
            continue
        underlying = infer_underlying(row)
        if underlying not in INDEX_UNDERLYINGS:
            continue
        if not is_unexpired(row, as_of):
            continue
        grouped[underlying].append(row)
    return grouped


def build_underlying_validation(
    underlying: str,
    rows: list[dict[str, Any]],
    *,
    spot: float | None,
    spot_source: str | None,
    window: int,
    fo_ban_symbols: set[str],
    as_of: datetime,
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    if normalize_symbol(underlying) in fo_ban_symbols:
        blockers.append("underlying_in_fno_ban")
    if not rows:
        blockers.append("no_unexpired_options")
        return {
            "underlying": underlying,
            "status": "BLOCKED",
            "blockers": blockers,
            "warnings": warnings,
            "nearest_expiry": None,
            "spot": spot,
            "spot_source": spot_source,
            "candidate_count": 0,
            "candidates": [],
        }

    rows_by_expiry: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        expiry = parse_expiry(row.get("expiry"))
        if expiry:
            rows_by_expiry[expiry.date().isoformat()].append(row)
    sorted_expiries = sorted(rows_by_expiry)
    nearest_expiry = sorted_expiries[0] if sorted_expiries else None
    expiry_rows = rows_by_expiry.get(nearest_expiry or "", [])
    strikes = sorted({safe_float(row.get("strike")) for row in expiry_rows if safe_float(row.get("strike")) > 0})

    if len(strikes) < window * 2 + 1:
        blockers.append("insufficient_strikes_for_atm_window")
    if not spot or spot <= 0:
        blockers.append("missing_live_index_spot")
        return {
            "underlying": underlying,
            "status": "WAITING_FOR_LIVE_SPOT" if not blockers[:-1] else "BLOCKED",
            "blockers": blockers,
            "warnings": warnings,
            "nearest_expiry": nearest_expiry,
            "available_expiry_count": len(sorted_expiries),
            "strike_count_nearest_expiry": len(strikes),
            "spot": spot,
            "spot_source": spot_source,
            "candidate_count": 0,
            "candidates": [],
        }

    atm_strike = min(strikes, key=lambda strike: abs(strike - spot)) if strikes else 0.0
    atm_index = strikes.index(atm_strike) if atm_strike in strikes else -1
    chosen_strikes = strikes[max(0, atm_index - window): min(len(strikes), atm_index + window + 1)]
    by_strike_side: dict[tuple[float, str], dict[str, Any]] = {}
    for row in expiry_rows:
        strike = safe_float(row.get("strike"))
        side = option_side(row)
        if strike in chosen_strikes and side in {"CE", "PE"}:
            by_strike_side[(strike, side)] = row

    missing_pairs = []
    candidates: list[dict[str, Any]] = []
    for strike in chosen_strikes:
        distance = strikes.index(strike) - atm_index
        for side in ("CE", "PE"):
            row = by_strike_side.get((strike, side))
            if not row:
                missing_pairs.append(f"{strike:g}{side}")
                continue
            item = compact_option(row, distance_from_atm=distance)
            if item["lot_size"] <= 0:
                blockers.append(f"{item['instrument_key']}:invalid_lot_size")
            if item["tick_size"] <= 0:
                blockers.append(f"{item['instrument_key']}:invalid_tick_size")
            candidates.append(item)

    if missing_pairs:
        blockers.append("missing_ce_pe_pairs:" + ",".join(missing_pairs[:10]))
    if len(candidates) > (window * 2 + 1) * 2:
        blockers.append("candidate_count_exceeds_atm_window")

    status = "PASS" if not blockers else "BLOCKED"
    return {
        "underlying": underlying,
        "status": status,
        "blockers": sorted(set(blockers)),
        "warnings": warnings,
        "nearest_expiry": nearest_expiry,
        "available_expiry_count": len(sorted_expiries),
        "strike_count_nearest_expiry": len(strikes),
        "spot": spot,
        "spot_source": spot_source,
        "atm_strike": atm_strike,
        "strike_window": chosen_strikes,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


async def validate_options_universe(args: argparse.Namespace) -> dict[str, Any]:
    as_of = now_ist()
    test_mode = bool(args.test)
    if test_mode:
        os.environ["AGENT_TEST_MODE"] = "true"

    base_url = resolve_internal_api_url(args.internal_api_url)
    health = await fetch_health(base_url, test_mode=test_mode)
    universe = read_json(args.approved_universe, {})
    instruments = load_instruments()
    fo_ban_symbols = load_fo_ban_symbols(universe if isinstance(universe, dict) else {})
    spot_overrides = parse_spot_overrides(args.spot or [])
    spots, spot_sources = infer_live_spots(health, spot_overrides)

    feed_gate = validate_feed_gate(health, min_instruments=args.min_instruments, max_stale_seconds=args.max_stale_seconds)
    rule_gate = validate_rule_gate(universe if isinstance(universe, dict) else {})
    grouped = group_options(instruments, as_of)

    underlyings: dict[str, Any] = {}
    for underlying in INDEX_UNDERLYINGS:
        underlyings[underlying] = build_underlying_validation(
            underlying,
            grouped.get(underlying, []),
            spot=spots.get(underlying),
            spot_source=spot_sources.get(underlying),
            window=args.atm_window,
            fo_ban_symbols=fo_ban_symbols,
            as_of=as_of,
        )

    blockers = []
    warnings = []
    if not feed_gate["ok"]:
        blockers.extend("feed_gate:" + item for item in feed_gate["blockers"])
    if not rule_gate["ok"]:
        blockers.extend("rule_gate:" + item for item in rule_gate["blockers"])
    warnings.extend("feed_gate:" + item for item in feed_gate["warnings"])
    warnings.extend("rule_gate:" + item for item in rule_gate["warnings"])

    underlying_blockers = {
        key: value["blockers"]
        for key, value in underlyings.items()
        if value.get("blockers")
    }
    missing_live_spot = [
        key for key, value in underlyings.items()
        if "missing_live_index_spot" in value.get("blockers", [])
    ]
    hard_underlying_blockers = {
        key: [item for item in values if item != "missing_live_index_spot"]
        for key, values in underlying_blockers.items()
    }
    hard_underlying_blockers = {key: values for key, values in hard_underlying_blockers.items() if values}
    if hard_underlying_blockers:
        blockers.append("underlying_validation_blocked")

    if blockers:
        status = "BLOCKED_GATES"
    elif missing_live_spot:
        status = "WAITING_FOR_LIVE_FO_FEED"
    elif all(value.get("status") == "PASS" for value in underlyings.values()):
        status = "PASS"
    else:
        status = "BLOCKED_OPTIONS"

    selected_candidates = [
        candidate
        for value in underlyings.values()
        if value.get("status") == "PASS"
        for candidate in value.get("candidates", [])
    ]
    payload = {
        "generated_at": as_of.isoformat(),
        "date": as_of.date().isoformat(),
        "date_key": as_of.strftime("%Y%m%d"),
        "status": status,
        "mode": "review_only",
        "no_config_mutation": True,
        "no_order_actions": True,
        "internal_api_url": base_url,
        "feed_gate": feed_gate,
        "rule_gate": rule_gate,
        "fo_ban_symbol_count": len(fo_ban_symbols),
        "spot_sources": spot_sources,
        "underlyings": underlyings,
        "candidate_count": len(selected_candidates),
        "candidate_options": selected_candidates,
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "next_action": next_action(status, missing_live_spot, blockers),
    }
    return payload


def next_action(status: str, missing_live_spot: list[str], blockers: list[str]) -> str:
    if status == "PASS":
        return "Review candidate_options, then use a separate paper-only config flow if the operator approves."
    if status == "WAITING_FOR_LIVE_FO_FEED":
        return "Subscribe paper validation to live index spot or F&O ATM contracts for: " + ", ".join(missing_live_spot)
    if any(item.startswith("feed_gate:") for item in blockers):
        return "Keep current paper session running until feed gate is stable, then rerun this validator."
    if any(item.startswith("rule_gate:") for item in blockers):
        return "Regenerate approved trading universe and review option dynamic rules before F&O validation."
    return "Resolve listed blockers and rerun in review-only mode."


def write_outputs(payload: dict[str, Any], *, signal_path: Path = DEFAULT_SIGNAL_PATH, analytics_dir: Path = DEFAULT_ANALYTICS_DIR) -> dict[str, str]:
    dated = analytics_dir / f"options_universe_validation_{payload['date_key']}.json"
    latest = analytics_dir / "options_universe_validation_latest.json"
    signal = signal_path
    write_report(dated, payload)
    write_report(latest, payload)
    write_report(signal, payload)
    return {"dated": str(dated), "latest": str(latest), "signal": str(signal)}


async def notify_if_needed(payload: dict[str, Any], paths: dict[str, str], *, no_telegram: bool) -> None:
    if no_telegram or os.getenv("AGENT_TEST_MODE") == "true":
        return
    status = payload.get("status")
    level = "INFO" if status in {"PASS", "WAITING_FOR_LIVE_FO_FEED"} else "WARNING"
    await telegram_send(
        "Options universe validation "
        f"{status}: candidates={payload.get('candidate_count', 0)} "
        f"blockers={len(payload.get('blockers', []))}. Review {paths['signal']}",
        level,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Review-only F&O/index-options universe validator.")
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--internal-api-url")
    parser.add_argument("--approved-universe", type=Path, default=DEFAULT_APPROVED_UNIVERSE)
    parser.add_argument("--atm-window", type=int, default=2)
    parser.add_argument("--min-instruments", type=int, default=5)
    parser.add_argument("--max-stale-seconds", type=float, default=15.0)
    parser.add_argument("--spot", action="append", default=[], help="Override live spot, e.g. --spot NIFTY=25000")
    parser.add_argument("--no-telegram", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    payload = asyncio.run(validate_options_universe(args))
    paths = write_outputs(payload)
    log_agent(
        AGENT,
        "INFO" if payload["status"] in {"PASS", "WAITING_FOR_LIVE_FO_FEED"} else "WARN",
        "options_universe_validation_complete",
        status=payload["status"],
        candidates=payload["candidate_count"],
        blockers=len(payload["blockers"]),
        paths=paths,
    )
    asyncio.run(notify_if_needed(payload, paths, no_telegram=args.no_telegram))
    print(json.dumps({"ok": True, "status": payload["status"], "candidate_count": payload["candidate_count"], "paths": paths}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
