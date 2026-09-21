from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[4]))

from agents.shared.firm_management import log_agent, write_report
from agents.shared.utils import read_json, write_json


IST = ZoneInfo("Asia/Kolkata")
AGENT = "stat_arb_capture_profile"
REPO_ROOT = Path(__file__).resolve().parents[4]

CORE_UNDERLYINGS = [
    "NIFTY",
    "BANKNIFTY",
    "FINNIFTY",
    "MIDCPNIFTY",
    "RELIANCE",
    "HDFCBANK",
    "ICICIBANK",
    "TCS",
    "INFY",
    "AXISBANK",
    "KOTAKBANK",
    "SBIN",
    "BAJFINANCE",
    "TATAMOTORS",
    "WIPRO",
    "MARUTI",
    "SUNPHARMA",
    "DRREDDY",
    "ONGC",
    "BPCL",
    "TITAN",
    "ULTRACEMCO",
    "HINDALCO",
    "TATASTEEL",
]

PAIR_UNDERLYINGS = [
    "HDFCBANK",
    "ICICIBANK",
    "INFY",
    "TCS",
    "BPCL",
    "HPCL",
    "TATASTEEL",
    "JSWSTEEL",
    "SUNPHARMA",
    "DRREDDY",
    "AXISBANK",
    "HCLTECH",
    "WIPRO",
    "ONGC",
    "OIL",
    "AMBUJACEMENT",
    "ACC",
    "BAJFINANCE",
    "BAJAJFINSV",
    "MARUTI",
    "TATAMOTORS",
]

ETF_SYMBOLS = ["NIFTYBEES", "BANKBEES", "JUNIORBEES", "GOLDBEES", "LIQUIDBEES"]
SIGNAL_UNDERLYINGS = ["USDINR", "CRUDEOIL", "GOLD"]
OPTION_UNDERLYINGS = ["NIFTY", "BANKNIFTY", "FINNIFTY"]
REFERENCE_STRIKES = {
    "NIFTY": 22000.0,
    "BANKNIFTY": 46500.0,
    "FINNIFTY": 22000.0,
    "MIDCPNIFTY": 11000.0,
}


@dataclass(frozen=True)
class Instrument:
    instrument_key: str
    symbol: str
    segment: str
    instrument_type: str | None
    underlying: str | None
    expiry: str | None
    expiry_days: int | None
    strike: float | None
    lot_size: int | None
    category: str | None
    tier: str | None
    score: float | None
    role: str
    priority: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "instrument_key": self.instrument_key,
            "symbol": self.symbol,
            "segment": self.segment,
            "instrument_type": self.instrument_type,
            "underlying": self.underlying,
            "expiry": self.expiry,
            "expiry_days": self.expiry_days,
            "strike": self.strike,
            "lot_size": self.lot_size,
            "category": self.category,
            "tier": self.tier,
            "score": self.score,
            "role": self.role,
            "priority": self.priority,
        }


def now_ist() -> datetime:
    return datetime.now(IST)


def default_session_date() -> str:
    # This is a recorder-prep profile; default to the next calendar day.
    return (now_ist().date() + timedelta(days=1)).strftime("%Y%m%d")


def compact_date(value: str) -> str:
    value = str(value).strip()
    return value.replace("-", "") if len(value) == 10 else value


def iso_date(value: str) -> str:
    key = compact_date(value)
    return f"{key[:4]}-{key[4:6]}-{key[6:]}" if len(key) == 8 else key


def parse_expiry_ms(value: Any) -> datetime | None:
    try:
        raw = int(float(value))
    except Exception:
        return None
    if raw <= 0:
        return None
    if raw > 10_000_000_000:
        raw = raw // 1000
    return datetime.fromtimestamp(raw, tz=IST)


def target_date(value: str) -> date:
    key = compact_date(value)
    return date(int(key[:4]), int(key[4:6]), int(key[6:8]))


def db_rows() -> list[dict[str, Any]]:
    db_path = REPO_ROOT / "void-systems/research/data/universe/instrument_catalog.sqlite"
    if not db_path.exists():
        return []
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute("select * from instruments")]
    finally:
        con.close()


def row_to_instrument(row: dict[str, Any], role: str, priority: int) -> Instrument:
    return Instrument(
        instrument_key=str(row.get("instrument_key") or ""),
        symbol=str(row.get("symbol") or ""),
        segment=str(row.get("segment") or ""),
        instrument_type=row.get("instrument_type"),
        underlying=row.get("underlying"),
        expiry=row.get("expiry"),
        expiry_days=safe_int(row.get("expiry_days")),
        strike=safe_float_or_none(row.get("strike")),
        lot_size=safe_int(row.get("lot_size")),
        category=row.get("category"),
        tier=row.get("tier"),
        score=safe_float_or_none(row.get("score")),
        role=role,
        priority=priority,
    )


def safe_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except Exception:
        return None


def safe_float_or_none(value: Any) -> float | None:
    try:
        out = float(value)
        return out if out == out else None
    except Exception:
        return None


def active_not_expired(row: dict[str, Any], session_date: str) -> bool:
    expiry = parse_expiry_ms(row.get("expiry"))
    if expiry is None:
        return True
    return expiry.date() >= target_date(session_date)


def select_front_future(rows: list[dict[str, Any]], underlying: str) -> dict[str, Any] | None:
    candidates = [
        row
        for row in rows
        if str(row.get("underlying") or "").upper() == underlying
        and str(row.get("category") or "").endswith("futures")
        and str(row.get("segment") or "") in {"NSE_FO", "NCD_FO", "NSE_COM"}
    ]
    candidates.sort(key=lambda row: (safe_int(row.get("expiry_days")) or 9999, -float(row.get("score") or 0.0), str(row.get("instrument_key"))))
    return candidates[0] if candidates else None


def select_equity_or_etf(rows: list[dict[str, Any]], symbol: str) -> dict[str, Any] | None:
    symbol = symbol.upper()
    candidates = [
        row
        for row in rows
        if str(row.get("symbol") or "").upper() == symbol
        and str(row.get("segment") or "") in {"NSE_EQ", "BSE_EQ"}
    ]
    candidates.sort(key=lambda row: (0 if str(row.get("segment")) == "NSE_EQ" else 1, -float(row.get("score") or 0.0), str(row.get("instrument_key"))))
    return candidates[0] if candidates else None


def select_options(rows: list[dict[str, Any]], underlying: str, session_date: str, reference_strike: float, width: int) -> list[dict[str, Any]]:
    candidates = [
        row
        for row in rows
        if str(row.get("underlying") or "").upper() == underlying
        and str(row.get("category") or "") == "index_options"
        and str(row.get("instrument_type") or "") in {"CE", "PE"}
        and active_not_expired(row, session_date)
    ]
    if not candidates:
        return []
    expiry_values = sorted({str(row.get("expiry") or "") for row in candidates}, key=lambda value: parse_expiry_ms(value) or datetime.max.replace(tzinfo=IST))
    front_expiry = expiry_values[0]
    front = [row for row in candidates if str(row.get("expiry") or "") == front_expiry]
    strikes = sorted({float(row.get("strike")) for row in front if safe_float_or_none(row.get("strike")) is not None})
    if not strikes:
        return []
    atm = min(strikes, key=lambda strike: abs(strike - reference_strike))
    atm_index = strikes.index(atm)
    selected_strikes = set(strikes[max(0, atm_index - width) : min(len(strikes), atm_index + width + 1)])
    selected = [row for row in front if safe_float_or_none(row.get("strike")) in selected_strikes]
    selected.sort(key=lambda row: (float(row.get("strike") or 0.0), str(row.get("instrument_type") or ""), str(row.get("instrument_key"))))
    return selected


def parse_reference_overrides(values: list[str]) -> dict[str, float]:
    out = dict(REFERENCE_STRIKES)
    for value in values:
        if "=" not in value:
            continue
        key, raw = value.split("=", 1)
        try:
            out[key.strip().upper()] = float(raw)
        except ValueError:
            continue
    return out


def dedupe(instruments: list[Instrument]) -> list[Instrument]:
    seen: set[str] = set()
    out: list[Instrument] = []
    for inst in sorted(instruments, key=lambda item: (item.priority, item.instrument_key)):
        if not inst.instrument_key or inst.instrument_key in seen:
            continue
        seen.add(inst.instrument_key)
        out.append(inst)
    return out


def chunks(values: list[str], size: int) -> list[list[str]]:
    return [values[i : i + size] for i in range(0, len(values), size)]


def build_profile(session_date: str, *, max_instruments: int, batch_size: int, option_width: int, reference_strikes: dict[str, float]) -> dict[str, Any]:
    rows = [row for row in db_rows() if active_not_expired(row, session_date)]
    selected: list[Instrument] = []
    missing: list[dict[str, str]] = []

    for i, underlying in enumerate(CORE_UNDERLYINGS):
        row = select_front_future(rows, underlying)
        if row:
            selected.append(row_to_instrument(row, "core_future" if underlying in {"NIFTY", "BANKNIFTY"} else "pair_or_signal_future", 10 + i))
        elif underlying in {"NIFTY", "BANKNIFTY", "HDFCBANK", "ICICIBANK"}:
            missing.append({"role": "front_future", "underlying": underlying})

    for i, underlying in enumerate(PAIR_UNDERLYINGS):
        row = select_front_future(rows, underlying)
        if row:
            selected.append(row_to_instrument(row, "pairs_future", 100 + i))

    for i, symbol in enumerate(ETF_SYMBOLS):
        row = select_equity_or_etf(rows, symbol)
        if row:
            selected.append(row_to_instrument(row, "etf_arb_or_signal", 200 + i))
        elif symbol in {"NIFTYBEES", "BANKBEES"}:
            missing.append({"role": "etf", "underlying": symbol})

    for i, underlying in enumerate(SIGNAL_UNDERLYINGS):
        row = select_front_future(rows, underlying)
        if row:
            selected.append(row_to_instrument(row, "cross_asset_signal", 250 + i))

    for i, underlying in enumerate(OPTION_UNDERLYINGS):
        for row in select_options(rows, underlying, session_date, reference_strikes.get(underlying, 0.0), option_width):
            selected.append(row_to_instrument(row, "atm_option_monitor", 300 + i))

    selected = dedupe(selected)[:max_instruments]
    keys = [inst.instrument_key for inst in selected]
    key_batches = chunks(keys, batch_size)
    by_role = Counter(inst.role for inst in selected)
    by_segment = Counter(inst.segment for inst in selected)
    clean_viable = len(key_batches) == 1 and not missing and len(keys) >= 30
    return {
        "profile": "stat_arb_clean",
        "session_date": compact_date(session_date),
        "session_date_iso": iso_date(session_date),
        "generated_at": now_ist().isoformat(),
        "advisory_only": True,
        "activation_allowed": False,
        "clean_capture_viable": clean_viable,
        "clean_capture_blockers": [] if clean_viable else clean_blockers(key_batches, missing, len(keys)),
        "selection_policy": {
            "purpose": "Clean continuous stat-arb validation capture, not broad full-universe discovery.",
            "single_batch_required": True,
            "batch_size": batch_size,
            "max_instruments": max_instruments,
            "option_underlyings": OPTION_UNDERLYINGS,
            "option_width_each_side": option_width,
            "reference_strikes": reference_strikes,
            "research_gate": "Output is data capture only. Strategy activation remains blocked until RESEARCH_CLEAN and backtests pass.",
        },
        "instrument_count": len(keys),
        "instrument_keys": keys,
        "instruments": [inst.as_dict() for inst in selected],
        "by_role": dict(sorted(by_role.items())),
        "by_segment": dict(sorted(by_segment.items())),
        "missing_required": missing,
        "batches": [
            {
                "scope": "stat_arb_clean",
                "batch_index": index + 1,
                "batch_count": len(key_batches),
                "instrument_count": len(batch),
                "instrument_keys": batch,
            }
            for index, batch in enumerate(key_batches)
        ],
    }


def clean_blockers(key_batches: list[list[str]], missing: list[dict[str, str]], key_count: int) -> list[str]:
    blockers = []
    if len(key_batches) != 1:
        blockers.append(f"profile_split_into_{len(key_batches)}_batches; reduce universe or increase batch_size")
    if missing:
        blockers.append(f"missing_required_instruments={missing}")
    if key_count < 30:
        blockers.append(f"instrument_count={key_count}_below_minimum_30")
    return blockers


def write_batches(profile: dict[str, Any]) -> list[str]:
    session_date = profile["session_date"]
    root = REPO_ROOT / "void-systems/research/data/market_data/recording_batches" / session_date / "stat_arb_clean"
    root.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for batch in profile["batches"]:
        path = root / f"batch_{int(batch['batch_index']):04d}.json"
        payload = {
            **batch,
            "profile": profile["profile"],
            "session_date": session_date,
            "created_ns": time.time_ns(),
            "status": "READY" if profile["clean_capture_viable"] else "REVIEW_REQUIRED",
            "notes": [
                "Use with data.research.full_universe_batch_recorder --scope=stat_arb_clean.",
                "Observe-only paper recorder config; does not enable stat-arb strategies.",
            ],
        }
        write_json(path, payload)
        paths.append(str(path))
    return paths


def readiness(profile: dict[str, Any], batch_paths: list[str]) -> dict[str, Any]:
    base_config = REPO_ROOT / "config.yaml"
    engine = REPO_ROOT / "build/trading_firm"
    latest_validation = read_json(REPO_ROOT / "void-systems/intelligence/agents/signals/stat_arb_validation_latest.json", {})
    env_exists = (REPO_ROOT / ".env").exists()
    gates = {
        "profile_single_batch": {
            "status": "PASS" if len(profile["batches"]) == 1 else "BLOCKED",
            "detail": f"{len(profile['batches'])} batch(es)",
        },
        "profile_size": {
            "status": "PASS" if 30 <= int(profile["instrument_count"]) <= int(profile["selection_policy"]["batch_size"]) else "BLOCKED",
            "detail": f"{profile['instrument_count']} instruments",
        },
        "required_instruments": {
            "status": "PASS" if not profile["missing_required"] else "BLOCKED",
            "detail": profile["missing_required"],
        },
        "base_config_present": {
            "status": "PASS" if base_config.exists() else "BLOCKED",
            "detail": str(base_config),
        },
        "trading_firm_binary_present": {
            "status": "PASS" if engine.exists() else "BLOCKED",
            "detail": str(engine),
        },
        "env_file_present_no_secret_read": {
            "status": "PASS" if env_exists else "WARN",
            "detail": ".env exists" if env_exists else ".env missing; token refresh may be needed before session",
        },
        "stat_arb_activation_blocked": {
            "status": "PASS" if latest_validation.get("activation_recommendation") == "KEEP_BLOCKED" else "WARN",
            "detail": latest_validation.get("activation_recommendation", "UNKNOWN"),
        },
    }
    blocked = [name for name, gate in gates.items() if gate["status"] == "BLOCKED"]
    status = "READY_FOR_RECORDER" if not blocked else "REVIEW_REQUIRED"
    return {
        "status": status,
        "generated_at": now_ist().isoformat(),
        "session_date": profile["session_date"],
        "profile": profile["profile"],
        "instrument_count": profile["instrument_count"],
        "batch_paths": batch_paths,
        "gates": gates,
        "blocked_gates": blocked,
        "recommended_start_command": (
            f"void-systems/infrastructure/ops/scripts/start_stat_arb_clean_recorder.sh --date {profile['session_date']} --wait-for-market-open"
        ),
        "post_session_gate_command": f"python3 void-systems/intelligence/agents/research/stat_arb_capture_quality_gate.py --date {profile['session_date']}",
    }


def write_markdown(profile: dict[str, Any], readiness_payload: dict[str, Any], path: Path) -> None:
    lines = [
        "# Stat-Arb Clean Capture Profile",
        "",
        f"Generated: {profile['generated_at']}",
        f"Session date: {profile['session_date_iso']}",
        f"Status: **{readiness_payload['status']}**",
        f"Instruments: {profile['instrument_count']}",
        "",
        "## Why This Profile Exists",
        "",
        "This is a narrow liquid-first recorder profile for stat-arb validation. It is not a strategy activation file and does not enable live or paper stat-arb execution.",
        "",
        "## Composition",
        "",
        "```json",
        json.dumps({"by_role": profile["by_role"], "by_segment": profile["by_segment"], "batch_count": len(profile["batches"])}, indent=2, sort_keys=True),
        "```",
        "",
        "## Readiness Gates",
        "",
        "| Gate | Status | Detail |",
        "| --- | --- | --- |",
    ]
    for name, gate in readiness_payload["gates"].items():
        lines.append(f"| {name} | {gate['status']} | {gate['detail']} |")
    lines.extend(
        [
            "",
            "## Commands",
            "",
            f"Start recorder tomorrow: `{readiness_payload['recommended_start_command']}`",
            f"After session data gate: `{readiness_payload['post_session_gate_command']}`",
            "",
            "## First 20 Instruments",
            "",
        ]
    )
    for inst in profile["instruments"][:20]:
        lines.append(f"- `{inst['instrument_key']}` {inst['symbol']} [{inst['role']}]")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(session_date: str, *, max_instruments: int, batch_size: int, option_width: int, reference_strikes: dict[str, float]) -> dict[str, Any]:
    profile = build_profile(session_date, max_instruments=max_instruments, batch_size=batch_size, option_width=option_width, reference_strikes=reference_strikes)
    batch_paths = write_batches(profile)
    readiness_payload = readiness(profile, batch_paths)
    session_key = profile["session_date"]
    profile_path = write_report(f"void-systems/research/data/universe/stat_arb_clean_capture_profile_{session_key}.json", profile)
    write_json(REPO_ROOT / "void-systems/research/data/universe/stat_arb_clean_capture_profile_latest.json", profile)
    write_json(REPO_ROOT / "void-systems/intelligence/agents/signals/stat_arb_clean_capture_profile.json", profile)
    readiness_path = write_report(f"void-systems/intelligence/agents/reports/stat_arb_clean_capture_readiness_{session_key}.json", readiness_payload)
    md_path = REPO_ROOT / "void-systems/intelligence/agents/reports" / f"stat_arb_clean_capture_readiness_{session_key}.md"
    write_markdown(profile, readiness_payload, md_path)
    log_agent(
        AGENT,
        "INFO",
        "stat_arb_clean_capture_profile_generated",
        session_date=session_key,
        instruments=profile["instrument_count"],
        status=readiness_payload["status"],
        profile=str(profile_path),
        readiness=str(readiness_path),
    )
    return {
        "status": readiness_payload["status"],
        "session_date": session_key,
        "instrument_count": profile["instrument_count"],
        "batch_count": len(profile["batches"]),
        "profile_path": str(profile_path),
        "latest_profile": "void-systems/research/data/universe/stat_arb_clean_capture_profile_latest.json",
        "signal": "void-systems/intelligence/agents/signals/stat_arb_clean_capture_profile.json",
        "readiness_path": str(readiness_path),
        "readiness_markdown": str(md_path),
        "batch_paths": batch_paths,
        "blocked_gates": readiness_payload["blocked_gates"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a liquid-first stat-arb clean capture profile.")
    parser.add_argument("--date", default=default_session_date(), help="Session date YYYYMMDD; default is next calendar day.")
    parser.add_argument("--max-instruments", type=int, default=64)
    parser.add_argument("--batch-size", type=int, default=72)
    parser.add_argument("--option-width", type=int, default=2, help="ATM strikes each side for CE/PE monitor selection.")
    parser.add_argument("--reference-strike", action="append", default=[], help="Override ATM reference, e.g. NIFTY=22000.")
    parser.add_argument("--run-once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args(argv)
    refs = parse_reference_overrides(args.reference_strike)
    payload = run(
        args.date,
        max_instruments=max(30, args.max_instruments),
        batch_size=max(30, args.batch_size),
        option_width=max(0, args.option_width),
        reference_strikes=refs,
    )
    print(json.dumps(payload, separators=(",", ":")))
    if args.test:
        return 0 if payload["status"] in {"READY_FOR_RECORDER", "REVIEW_REQUIRED"} else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
