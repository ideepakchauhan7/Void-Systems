#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")
CORE_PAIRS = [("HDFCBANK", "ICICIBANK"), ("INFY", "TCS")]
PAIR_PRIORS_PATH = Path("void-systems/research/data/analytics/cointegrated_pairs.json")
BASIS_CASH_SYMBOL = "HDFCBANK"
BASIS_FUTURE_UNDERLYING = "HDFCBANK"
ETF_SYMBOL = "NIFTYBEES"
ETF_FUTURE_UNDERLYING = "NIFTY"
INTRADAY_MR_UNDERLYINGS = ("NIFTY", "BANKNIFTY")


def load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"failed to read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"{path} must contain a JSON object")
    return data


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def fetch_health(api_url: str) -> dict[str, Any]:
    url = api_url.rstrip("/") + "/internal/health"
    try:
        with urllib.request.urlopen(url, timeout=1.0) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def fetch_health_with_fallback(api_url: str) -> dict[str, Any]:
    health = fetch_health(api_url)
    instruments = health.get("instruments", {}) if isinstance(health, dict) else {}
    if instruments:
        return health
    for fallback in ("http://127.0.0.1:18120", "http://127.0.0.1:18081"):
        if fallback.rstrip("/") == api_url.rstrip("/"):
            continue
        health = fetch_health(fallback)
        instruments = health.get("instruments", {}) if isinstance(health, dict) else {}
        if instruments:
            health["fallback_source_api_url"] = fallback
            return health
    return {}


def resolve_cash_symbols(catalog: Path, symbols: set[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    if not catalog.exists():
        raise SystemExit(f"missing instrument catalog: {catalog}")
    with sqlite3.connect(catalog) as conn:
        for symbol in sorted(symbols):
            row = conn.execute(
                """
                SELECT instrument_key
                FROM instruments
                WHERE segment='NSE_EQ'
                  AND instrument_type='EQ'
                  AND (symbol=? OR underlying=?)
                ORDER BY score DESC
                LIMIT 1
                """,
                (symbol, symbol),
            ).fetchone()
            if row:
                out[symbol] = str(row[0])
    return out


def resolve_future_symbols(catalog: Path, underlyings: set[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not catalog.exists():
        raise SystemExit(f"missing instrument catalog: {catalog}")
    now_ms = int(time.time() * 1000)
    with sqlite3.connect(catalog) as conn:
        for underlying in sorted(underlyings):
            row = conn.execute(
                """
                SELECT instrument_key, symbol, expiry, lot_size
                FROM instruments
                WHERE segment='NSE_FO'
                  AND instrument_type='FUT'
                  AND underlying=?
                  AND CAST(COALESCE(NULLIF(expiry, ''), '0') AS INTEGER) > ?
                ORDER BY CAST(expiry AS INTEGER) ASC, score DESC
                LIMIT 1
                """,
                (underlying, now_ms),
            ).fetchone()
            if row:
                out[underlying] = {
                    "instrument_key": str(row[0]),
                    "symbol": str(row[1] or underlying),
                    "expiry": str(row[2] or ""),
                    "lot_size": int(row[3] or 1),
                }
    return out


def price_for(instruments: dict[str, Any], key: str) -> float:
    row = instruments.get(key)
    if not isinstance(row, dict):
        return 0.0
    for field in ("mid", "ltp", "last_price"):
        try:
            value = float(row.get(field) or 0.0)
        except Exception:
            value = 0.0
        if value > 0:
            return value
    return 0.0


def load_pair_priors(path: Path = PAIR_PRIORS_PATH) -> dict[tuple[str, str], dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    rows = data if isinstance(data, list) else data.get("pairs", []) if isinstance(data, dict) else []
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        pair = row.get("pair")
        if not (isinstance(pair, list) and len(pair) >= 2):
            continue
        lhs = str(pair[0]).strip().upper()
        rhs = str(pair[1]).strip().upper()
        if not lhs or not rhs:
            continue
        out[(lhs, rhs)] = row
        out[(rhs, lhs)] = row
    return out


def build_pairs(
    symbol_to_key: dict[str, str],
    instruments: dict[str, Any],
    priors: dict[tuple[str, str], dict[str, Any]],
) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    for lhs_symbol, rhs_symbol in CORE_PAIRS:
        lhs = symbol_to_key.get(lhs_symbol)
        rhs = symbol_to_key.get(rhs_symbol)
        if not lhs or not rhs:
            continue
        lhs_price = price_for(instruments, lhs)
        rhs_price = price_for(instruments, rhs)
        prior = priors.get((lhs_symbol, rhs_symbol), {})
        live_priced = lhs_price > 0 and rhs_price > 0
        if live_priced:
            beta = lhs_price / rhs_price
            stdev = max(0.50, lhs_price * 0.002)
            source = "live_price"
        elif prior:
            beta = float(prior.get("hedge_ratio") or 1.0)
            stdev = max(0.50, float(prior.get("spread_std") or 1.0))
            source = "research_prior_unpriced"
        else:
            beta = 1.0
            stdev = 1.0
            source = "structural_prior_unpriced"
        pairs.append(
            {
                "lhs_symbol": lhs_symbol,
                "rhs_symbol": rhs_symbol,
                "lhs": lhs,
                "rhs": rhs,
                "beta": round(beta, 8),
                "mean": round(float(prior.get("spread_mean") or 0.0), 6) if prior else 0.0,
                "stdev": round(stdev, 6),
                "lhs_price": lhs_price,
                "rhs_price": rhs_price,
                "initialization_source": source,
                "paper_only_requires_live_warmup": not live_priced,
            }
        )
    return pairs


def write_pairs_csv(path: Path, pairs: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["lhs,rhs,beta,mean,stdev"]
    for pair in pairs:
        lines.append(f"{pair['lhs']},{pair['rhs']},{pair['beta']},{pair['mean']},{pair['stdev']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_strategy_instrument_keys(
    *,
    strategy: str,
    pairs: list[dict[str, Any]],
    basis_cash_key: str | None,
    basis_future_key: str | None,
    etf_key: str | None,
    etf_future_key: str | None,
    future_to_meta: dict[str, dict[str, Any]],
) -> list[str]:
    instrument_keys: list[str] = []

    def add_key(key: str | None) -> None:
        if key and key not in instrument_keys:
            instrument_keys.append(key)

    if strategy in {"stat_arb_all", "stat_arb_pairs"}:
        for pair in pairs:
            for key in (pair["lhs"], pair["rhs"]):
                add_key(key)
    if strategy in {"stat_arb_all", "stat_arb_basis"}:
        add_key(basis_cash_key)
        add_key(basis_future_key)
    if strategy in {"stat_arb_all", "stat_arb_etf"}:
        add_key(etf_key)
        add_key(etf_future_key)
    if strategy in {"stat_arb_all", "stat_arb_intraday_mr"}:
        for underlying in INTRADAY_MR_UNDERLYINGS:
            add_key(future_to_meta.get(underlying, {}).get("instrument_key"))
    return instrument_keys


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare isolated stat-arb paper validation config.")
    parser.add_argument("--base-config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--catalog", type=Path, default=Path("void-systems/research/data/universe/instrument_catalog.sqlite"))
    parser.add_argument("--api-url", default="http://127.0.0.1:18081")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--duration-sec", type=int, default=7200)
    parser.add_argument("--health-port", type=int, default=18120)
    parser.add_argument("--strategy", default="stat_arb_all",
                        choices=["stat_arb_all", "stat_arb_pairs", "stat_arb_basis", "stat_arb_intraday_mr", "stat_arb_etf"])
    args = parser.parse_args()

    stamp = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    run_dir = args.run_dir or Path("runtime/stat_arb_paper") / stamp
    health = fetch_health_with_fallback(args.api_url)
    instruments = health.get("instruments", {}) if isinstance(health.get("instruments"), dict) else {}
    symbols = {item for pair in CORE_PAIRS for item in pair}
    symbols.update({BASIS_CASH_SYMBOL, ETF_SYMBOL})
    symbol_to_key = resolve_cash_symbols(args.catalog, symbols)
    future_to_meta = resolve_future_symbols(args.catalog, {BASIS_FUTURE_UNDERLYING, ETF_FUTURE_UNDERLYING, *INTRADAY_MR_UNDERLYINGS})
    pair_priors = load_pair_priors()
    pairs = build_pairs(symbol_to_key, instruments, pair_priors)
    if args.strategy in {"stat_arb_all", "stat_arb_pairs"} and not pairs:
        raise SystemExit("no stat-arb pair keys available; leaving paper trading blocked")

    basis_cash_key = symbol_to_key.get(BASIS_CASH_SYMBOL)
    basis_future_key = future_to_meta.get(BASIS_FUTURE_UNDERLYING, {}).get("instrument_key")
    etf_key = symbol_to_key.get(ETF_SYMBOL)
    etf_future_key = future_to_meta.get(ETF_FUTURE_UNDERLYING, {}).get("instrument_key")
    instrument_keys = build_strategy_instrument_keys(
        strategy=args.strategy,
        pairs=pairs,
        basis_cash_key=basis_cash_key,
        basis_future_key=basis_future_key,
        etf_key=etf_key,
        etf_future_key=etf_future_key,
        future_to_meta=future_to_meta,
    )

    if not instrument_keys:
        raise SystemExit("no stat-arb instruments resolved; leaving paper trading blocked")

    cfg = load_json(args.base_config)
    pairs_path = run_dir / "pairs.csv"
    config_path = run_dir / "config.json"
    log_dir = run_dir / "logs"
    recording_dir = run_dir / "ticks"

    cfg.update(
        {
            "active_strategy": args.strategy,
            "mode": "paper",
            "paper_trade": True,
            "use_live_feed": True,
            "upstox_market_data_mode": "full",
            "enable_live_execution": False,
            "execution_reports_enabled": False,
            "observe_only": False,
            "instrument_keys": instrument_keys,
            "symbol": instrument_keys[0],
            "stat_arb_pairs_path": str(pairs_path),
            "cash_fut_cash_symbol": basis_cash_key or cfg.get("cash_fut_cash_symbol", ""),
            "cash_fut_future_symbol": basis_future_key or cfg.get("cash_fut_future_symbol", ""),
            "index_arb_etf_symbol": etf_key or cfg.get("index_arb_etf_symbol", ""),
            "option_mm_futures_symbol": etf_future_key or cfg.get("option_mm_futures_symbol", ""),
            "stat_arb_entry_z": 3.0,
            "stat_arb_exit_z": 0.5,
            "stat_arb_stop_z": 3.5,
            "order_qty": 1,
            "max_single_order_qty": 1,
            "max_position_qty": 2,
            "max_open_orders": 4,
            "max_orders_per_second": 2,
            "burst_orders": 2,
            "daily_loss_limit": 500.0,
            "max_order_value": 100000.0,
            "max_gross_exposure": 100000.0,
            "enforce_fo_lot_size": False,
            "stat_arb_paper_single_symbol_validation": True,
            "stat_arb_replay_fill_validation": True,
            "stat_arb_paper_validation_mode": "paper_micro_lot_single_symbol_risk_safe",
            "market_data_recording_enabled": True,
            "market_data_recording_dir": str(recording_dir),
            "log_dir": str(log_dir),
            "metrics_path": str(run_dir / "metrics.csv"),
            "duration_sec": max(1, int(args.duration_sec)),
            "health_port": int(args.health_port),
            "quote_cooldown_ms": 60000,
            "stat_arb_paper_validation": {
                "started_at": datetime.now(IST).isoformat(),
                "advisory_live_gate_unchanged": True,
                "live_activation_allowed": False,
                "source_api_url": args.api_url,
                "source_api_url_effective": health.get("fallback_source_api_url", args.api_url),
                "active_strategy": args.strategy,
                "pair_prior_path": str(PAIR_PRIORS_PATH),
                "pair_initialization_note": "Paper validation can start from research priors when base API has not subscribed cash pair legs yet.",
                "pairs": pairs,
                "basis": {
                    "cash_symbol": BASIS_CASH_SYMBOL,
                    "cash_key": basis_cash_key,
                    "future_underlying": BASIS_FUTURE_UNDERLYING,
                    "future_key": basis_future_key,
                    "future_meta": future_to_meta.get(BASIS_FUTURE_UNDERLYING, {}),
                },
                "etf_arb": {
                    "etf_symbol": ETF_SYMBOL,
                    "etf_key": etf_key,
                    "future_underlying": ETF_FUTURE_UNDERLYING,
                    "future_key": etf_future_key,
                    "future_meta": future_to_meta.get(ETF_FUTURE_UNDERLYING, {}),
                },
                "intraday_mr": {
                    "underlyings": list(INTRADAY_MR_UNDERLYINGS),
                    "instrument_keys": [
                        future_to_meta[item]["instrument_key"]
                        for item in INTRADAY_MR_UNDERLYINGS
                        if item in future_to_meta
                    ],
                },
            },
        }
    )
    if isinstance(cfg.get("stat_arb"), dict):
        cfg["stat_arb"]["activation_allowed"] = False
        cfg["stat_arb"]["paper_validation_active"] = True
        cfg["stat_arb"]["paper_validation_started_at"] = datetime.now(IST).isoformat()

    write_pairs_csv(pairs_path, pairs)
    write_json(config_path, cfg)
    manifest = {
        "ts_ns": time.time_ns(),
        "run_dir": str(run_dir),
        "config_path": str(config_path),
        "pairs_path": str(pairs_path),
        "health_port": int(args.health_port),
        "duration_sec": max(1, int(args.duration_sec)),
        "pairs": pairs,
        "instrument_keys": instrument_keys,
        "instrument_key_count": len(instrument_keys),
        "status": "READY",
        "active_strategy": args.strategy,
        "safety": {
            "mode": "paper",
            "enable_live_execution": False,
            "execution_reports_enabled": False,
            "order_qty": 1,
            "max_order_value": 100000.0,
            "max_gross_exposure": 100000.0,
            "max_orders_per_second": 2,
            "max_open_orders": 4,
            "stat_arb_paper_single_symbol_validation": True,
            "stat_arb_replay_fill_validation": True,
            "stat_arb_paper_validation_mode": "paper_micro_lot_single_symbol_risk_safe",
            "config_yaml_mutated": False,
        },
        "strategy_coverage": {
            "pairs": bool(pairs),
            "basis_arb": bool(basis_cash_key and basis_future_key),
            "intraday_mr": any(item in future_to_meta for item in INTRADAY_MR_UNDERLYINGS),
            "etf_arb": bool(etf_key and etf_future_key),
            "cross_instrument": "advisory_overlay_only",
            "regime": "paper_runtime_gate_live_blocked",
        },
    }
    write_json(run_dir / "manifest.json", manifest)
    write_json(Path("void-systems/intelligence/agents/signals/stat_arb_paper_session.json"), manifest)
    print(json.dumps(manifest, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
