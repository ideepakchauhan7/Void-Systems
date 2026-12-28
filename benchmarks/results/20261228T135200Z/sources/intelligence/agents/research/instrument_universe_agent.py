#!/usr/bin/env python3
"""
Daily instrument universe builder for alpha research and paper/live approval.

The agent is deliberately advisory. It writes generated universe config files and
review artifacts, but it does not place orders and does not mutate the active
trading instrument list unless a human runs it with --apply-config.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pytz

try:
    from agents.shared.agent_base import AgentBase, load_dotenv
    from agents.shared.config_manager import ConfigManager
    from agents.shared.hermes.skill_registry import HermesSkillRegistry
    from agents.shared.models.model_router import ModelRouter
except Exception:  # pragma: no cover - keeps import errors readable in CLI use
    ROOT = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(ROOT / "intelligence"))
    sys.path.insert(0, str(ROOT / "research"))
    from agents.shared.agent_base import AgentBase
    from agents.shared.config_manager import ConfigManager
    from agents.shared.hermes.skill_registry import HermesSkillRegistry
    from agents.shared.models.model_router import ModelRouter


IST = pytz.timezone("Asia/Kolkata")
ROOT = Path(__file__).resolve().parents[3]

POLICY_VERSION = "2026.05.india_liquidity_v1"

INDEX_UNDERLYINGS = ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY")
LIQUID_STOCK_FUTURES = (
    "RELIANCE",
    "HDFCBANK",
    "ICICIBANK",
    "TCS",
    "INFY",
    "WIPRO",
    "AXISBANK",
    "KOTAKBANK",
    "SBIN",
    "BAJFINANCE",
    "TATAMOTORS",
    "MARUTI",
    "SUNPHARMA",
    "DRREDDY",
    "ONGC",
    "BPCL",
    "TITAN",
    "ULTRACEMCO",
    "HINDALCO",
    "TATASTEEL",
)
ETF_SYMBOLS = ("NIFTYBEES", "BANKBEES", "JUNIORBEES", "GOLDBEES", "LIQUIDBEES")
COMMODITY_SIGNAL_SYMBOLS = ("CRUDEOIL", "GOLD", "SILVER", "NATURALGAS", "COPPER")
SECTOR_SIGNAL_SYMBOLS = (
    "NIFTY IT",
    "NIFTY PHARMA",
    "NIFTY AUTO",
    "NIFTY METAL",
    "NIFTY ENERGY",
    "NIFTY FMCG",
    "NIFTY REALTY",
    "NIFTY INFRA",
)

LIQUIDITY_THRESHOLDS = {
    "min_daily_turnover_cr": 50.0,
    "max_bid_ask_spread_pct": 0.05,
    "max_bid_ask_spread_bps": 5.0,
    "max_spread_ticks": 5.0,
    "min_oi_lots": 1000,
    "max_impact_cost_pct": 0.10,
    "min_tick_count_for_live_activation": 100,
    "max_stale_rate": 0.25,
}


def now_ist() -> datetime:
    return datetime.now(IST)


def today_key() -> str:
    return now_ist().strftime("%Y%m%d")


def iso_now() -> str:
    return now_ist().isoformat()


def sanitize_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): sanitize_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_json(v) for v in value]
    if isinstance(value, tuple):
        return [sanitize_json(v) for v in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
    return value


def safe_read_json(path: Path, default: Any) -> Any:
    try:
        if not path.exists():
            return default
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(sanitize_json(payload), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def parse_expiry(value: Any) -> Optional[datetime]:
    if value in (None, "", 0, "0"):
        return None
    try:
        raw = float(value)
        if raw > 10_000_000_000:
            raw /= 1000.0
        return datetime.fromtimestamp(raw, IST)
    except Exception:
        return None


def expiry_sort_key(row: Dict[str, Any]) -> Tuple[int, float, str]:
    exp = parse_expiry(row.get("expiry"))
    if exp is None:
        return (1, float("inf"), row.get("symbol", ""))
    return (0, exp.timestamp(), row.get("symbol", ""))


def is_future(row: Dict[str, Any]) -> bool:
    t = str(row.get("type", "")).upper()
    sym = str(row.get("symbol", "")).upper()
    return t in {"FUT", "F"} or " FUT " in f" {sym} "


def is_option(row: Dict[str, Any]) -> bool:
    return str(row.get("type", "")).upper() in {"CE", "PE"}


def option_side(row: Dict[str, Any]) -> str:
    t = str(row.get("type", "")).upper()
    if t in {"CE", "PE"}:
        return t
    sym = str(row.get("symbol", "")).upper()
    if " CE " in f" {sym} ":
        return "CE"
    if " PE " in f" {sym} ":
        return "PE"
    return ""


def normalize_symbol(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").upper()).strip()


def infer_underlying(row: Dict[str, Any]) -> str:
    sym = normalize_symbol(row.get("symbol"))
    if " FUT " in f" {sym} ":
        return sym.split(" FUT ", 1)[0].strip()
    match = re.match(r"(.+?)\s+\d+(?:\.\d+)?\s+(CE|PE)\s+", sym)
    if match:
        return match.group(1).strip()
    return sym


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except Exception:
        return default


def compact_instrument(row: Dict[str, Any]) -> Dict[str, Any]:
    exp = parse_expiry(row.get("expiry"))
    return {
        "instrument_key": row.get("instrument_key"),
        "symbol": row.get("symbol"),
        "segment": row.get("segment"),
        "exchange": row.get("exchange"),
        "type": row.get("type"),
        "underlying": infer_underlying(row),
        "expiry": exp.date().isoformat() if exp else None,
        "strike": row.get("strike"),
        "lot_size": row.get("lot_size"),
        "tick_size": row.get("tick_size"),
        "isin": row.get("isin"),
    }


@dataclass
class Catalog:
    instruments: List[Dict[str, Any]]
    by_key: Dict[str, Dict[str, Any]]
    features_by_key: Dict[str, Dict[str, Any]]
    data_quality: Dict[str, Any]
    fo_ban_symbols: List[str]


class InstrumentCatalogSubAgent:
    """Loads instrument master, latest feature ranking, data quality and ban lists."""

    def __init__(self, root: Path = ROOT):
        self.root = root

    def load(self) -> Catalog:
        instruments = self._load_instruments()
        by_key = {str(row.get("instrument_key")): row for row in instruments if row.get("instrument_key")}
        features = self._load_latest_features()
        data_quality = self._load_latest_data_quality()
        fo_ban_symbols = self._load_fo_ban_symbols()
        return Catalog(
            instruments=instruments,
            by_key=by_key,
            features_by_key=features,
            data_quality=data_quality,
            fo_ban_symbols=fo_ban_symbols,
        )

    def _load_instruments(self) -> List[Dict[str, Any]]:
        candidates = [
            self.root / "research/data/reference_data/instruments.json",
            self.root / "research/data/universe/all_market_universe_latest.json",
        ]
        for path in candidates:
            payload = safe_read_json(path, None)
            if isinstance(payload, list):
                return [row for row in payload if isinstance(row, dict)]
            if isinstance(payload, dict) and isinstance(payload.get("instruments"), list):
                return [row for row in payload["instruments"] if isinstance(row, dict)]
            if isinstance(payload, dict) and isinstance(payload.get("instrument_index"), dict):
                rows = []
                for key, value in payload["instrument_index"].items():
                    if isinstance(value, dict):
                        row = dict(value)
                        row.setdefault("instrument_key", key)
                        rows.append(row)
                return rows
        return []

    def _load_latest_features(self) -> Dict[str, Dict[str, Any]]:
        paths = sorted((self.root / "research/data/analytics/research").glob("tick_features_*.json"))
        if not paths:
            paths = sorted((self.root / "intelligence/agents/signals").glob("active_instrument_ranking.json"))
        features: Dict[str, Dict[str, Any]] = {}
        for path in reversed(paths[-5:]):
            payload = safe_read_json(path, {})
            rows = payload.get("features") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                rows = payload.get("ranking") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                key = row.get("instrument_key") or row.get("key")
                if key and str(key) not in features:
                    features[str(key)] = row
            if features:
                break
        return features

    def _load_latest_data_quality(self) -> Dict[str, Any]:
        paths = sorted((self.root / "research/data/analytics/research").glob("data_quality_*.json"))
        if not paths:
            return {"classification": "UNKNOWN", "alpha_allowed": False, "reason": "No data quality report found"}
        return safe_read_json(paths[-1], {"classification": "UNKNOWN", "alpha_allowed": False})

    def _load_fo_ban_symbols(self) -> List[str]:
        candidates = [
            self.root / "intelligence/agents/signals/fo_ban_list.json",
            self.root / "research/data/market_data/fo_ban_list.json",
        ]
        symbols: List[str] = []
        for path in candidates:
            payload = safe_read_json(path, {})
            rows = payload.get("symbols") if isinstance(payload, dict) else None
            if rows is None and isinstance(payload, list):
                rows = payload
            if isinstance(rows, list):
                for item in rows:
                    if isinstance(item, str):
                        symbols.append(normalize_symbol(item))
                    elif isinstance(item, dict):
                        symbols.append(normalize_symbol(item.get("symbol") or item.get("underlying")))
        return sorted(set(s for s in symbols if s))


class LiquidityScreenSubAgent:
    """Applies spread, activity and stale-rate screens with graceful missing-data handling."""

    def screen(self, row: Dict[str, Any], feature: Optional[Dict[str, Any]], fo_ban_symbols: Sequence[str]) -> Dict[str, Any]:
        underlying = infer_underlying(row)
        tick_size = as_float(row.get("tick_size"), 0.0)
        spread_bps = self._first_float(feature, ("avg_spread_bps", "spread_bps", "median_spread_bps"), None)
        spread_ticks = self._first_float(feature, ("avg_spread_ticks", "spread_ticks"), None)
        if spread_ticks is None and spread_bps is not None and tick_size > 0:
            ltp = self._first_float(feature, ("ltp_last", "last_price", "avg_ltp"), 0.0)
            if ltp and ltp > 0:
                spread_ticks = (spread_bps / 10000.0 * ltp) / tick_size
        tick_count = self._first_float(feature, ("tick_count", "ticks", "updates"), 0.0)
        stale_rate = self._first_float(feature, ("stale_rate", "stale_ratio"), 0.0)
        turnover_cr = self._first_float(feature, ("turnover_cr", "estimated_turnover_cr"), None)
        oi_lots = self._first_float(feature, ("oi_lots", "open_interest_lots"), None)

        failures: List[str] = []
        warnings: List[str] = []
        if normalize_symbol(underlying) in fo_ban_symbols:
            failures.append("fno_ban_list")
        if spread_bps is not None and spread_bps > LIQUIDITY_THRESHOLDS["max_bid_ask_spread_bps"]:
            failures.append("spread_bps_gt_5")
        if spread_ticks is not None and spread_ticks > LIQUIDITY_THRESHOLDS["max_spread_ticks"]:
            failures.append("spread_ticks_gt_5")
        if tick_count and tick_count < LIQUIDITY_THRESHOLDS["min_tick_count_for_live_activation"]:
            warnings.append("low_tick_count")
        if stale_rate and stale_rate > LIQUIDITY_THRESHOLDS["max_stale_rate"]:
            failures.append("stale_rate_high")
        if turnover_cr is not None and turnover_cr < LIQUIDITY_THRESHOLDS["min_daily_turnover_cr"]:
            warnings.append("turnover_below_threshold")
        if oi_lots is not None and oi_lots < LIQUIDITY_THRESHOLDS["min_oi_lots"]:
            warnings.append("oi_below_threshold")
        if feature is None:
            warnings.append("liquidity_unverified_no_tick_features")

        if failures:
            status = "FAIL"
        elif warnings:
            status = "CONDITIONAL"
        else:
            status = "PASS"

        return {
            "status": status,
            "failures": failures,
            "warnings": warnings,
            "metrics": {
                "spread_bps": spread_bps,
                "spread_ticks": spread_ticks,
                "tick_count": tick_count,
                "stale_rate": stale_rate,
                "turnover_cr": turnover_cr,
                "oi_lots": oi_lots,
            },
        }

    @staticmethod
    def _first_float(feature: Optional[Dict[str, Any]], keys: Iterable[str], default: Optional[float]) -> Optional[float]:
        if not feature:
            return default
        for key in keys:
            if key in feature and feature.get(key) not in (None, ""):
                return as_float(feature.get(key), default if default is not None else 0.0)
        return default


class PolicyClassificationSubAgent:
    """Builds approved, signal-only, historical-only and blocked universes."""

    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self.screen = LiquidityScreenSubAgent()
        self.now = now_ist()

    def build(self) -> Dict[str, Any]:
        quality = self.catalog.data_quality or {}
        quality_class = str(quality.get("classification", "UNKNOWN"))
        clean_for_alpha = bool(quality.get("alpha_allowed")) and quality_class == "RESEARCH_CLEAN"

        index_futures = [self._approved_row(row, "TIER_A_CORE", "index_future") for row in self._nearest_futures(INDEX_UNDERLYINGS, ("NSE_FO",))]
        stock_futures = [self._approved_row(row, "TIER_A_CORE", "large_cap_stock_future") for row in self._nearest_futures(LIQUID_STOCK_FUTURES, ("NSE_FO",))]
        currency = [self._approved_row(row, "TIER_A_CONDITIONAL", "currency_future_signal_or_trade") for row in self._nearest_futures(("USDINR",), ("NCD_FO", "BCD_FO"))]
        etfs = [self._approved_row(row, "TIER_B_SIGNAL", "etf_arb_signal") for row in self._cash_symbols(ETF_SYMBOLS, ("NSE_EQ",))]

        option_rules = [self._dynamic_option_rule(underlying) for underlying in INDEX_UNDERLYINGS]
        commodity_signals = [self._signal_row(row, "cross_asset_signal") for row in self._nearest_futures(COMMODITY_SIGNAL_SYMBOLS, ("MCX_FO", "NSE_COM"))]

        blocked = self._build_blocked_summary()

        approved_keys = sorted({r["instrument_key"] for r in index_futures + stock_futures + currency if r.get("instrument_key")})
        signal_keys = sorted({r["instrument_key"] for r in etfs + commodity_signals if r.get("instrument_key")})

        activation_allowed = clean_for_alpha and bool(index_futures) and not quality.get("critical_gaps")
        payload = {
            "policy_version": POLICY_VERSION,
            "generated_at": iso_now(),
            "data_quality": {
                "classification": quality_class,
                "alpha_allowed": bool(quality.get("alpha_allowed", False)),
                "activation_allowed": activation_allowed,
                "reason": quality.get("reason") or quality.get("summary") or "",
                "source_report": quality.get("artifact_path") or quality.get("path"),
            },
            "liquidity_thresholds": LIQUIDITY_THRESHOLDS,
            "approved_trading_universe": {
                "tier_a_core": index_futures + stock_futures,
                "index_futures": index_futures,
                "index_options_dynamic_rules": option_rules,
                "large_cap_stock_futures": stock_futures,
                "currency": currency,
                "approved_keys": approved_keys,
                "activation_policy": {
                    "default_mode": "paper",
                    "requires_clean_data_quality": True,
                    "requires_fo_ban_clear": True,
                    "requires_spread_lte_ticks": LIQUIDITY_THRESHOLDS["max_spread_ticks"],
                    "deep_otm_options_blocked": True,
                    "auto_apply_to_live_execution": False,
                },
            },
            "research_signal_universe": {
                "etf_arb": etfs,
                "currency": currency,
                "commodity_cross_asset": commodity_signals,
                "sector_indices": [{"symbol": s, "role": "sector_rotation_signal", "trade_allowed": False} for s in SECTOR_SIGNAL_SYMBOLS],
                "signal_keys": signal_keys,
            },
            "historical_research_only": {
                "all_nse_cash": self._count_segment("NSE_EQ"),
                "all_bse_cash": self._count_segment("BSE_EQ"),
                "all_options_all_strikes": self._count_options(),
                "all_broad_fo": self._count_segment("NSE_FO"),
                "note": "Use for backtests, IV surfaces, breadth and cross-sectional research. Do not route directly to live trading.",
            },
            "blocked_universe": blocked,
            "summary": {
                "approved_key_count": len(approved_keys),
                "tier_a_count": len(index_futures) + len(stock_futures),
                "signal_key_count": len(signal_keys),
                "option_rule_count": len(option_rules),
                "fo_ban_symbol_count": len(self.catalog.fo_ban_symbols),
                "instrument_master_count": len(self.catalog.instruments),
            },
        }
        return payload

    def _nearest_futures(self, underlyings: Sequence[str], allowed_segments: Sequence[str]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for underlying in underlyings:
            matches = [
                row for row in self.catalog.instruments
                if is_future(row)
                and str(row.get("segment", "")).upper() in allowed_segments
                and infer_underlying(row) == normalize_symbol(underlying)
                and self._not_expired(row)
            ]
            matches.sort(key=expiry_sort_key)
            if matches:
                rows.append(matches[0])
        return rows

    def _cash_symbols(self, symbols: Sequence[str], allowed_segments: Sequence[str]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for symbol in symbols:
            matches = [
                row for row in self.catalog.instruments
                if normalize_symbol(row.get("symbol")) == normalize_symbol(symbol)
                and str(row.get("segment", "")).upper() in allowed_segments
            ]
            if matches:
                out.append(matches[0])
        return out

    def _not_expired(self, row: Dict[str, Any]) -> bool:
        exp = parse_expiry(row.get("expiry"))
        return exp is None or exp.date() >= self.now.date()

    def _approved_row(self, row: Dict[str, Any], tier: str, role: str) -> Dict[str, Any]:
        base = compact_instrument(row)
        key = str(base.get("instrument_key") or "")
        liquidity = self.screen.screen(row, self.catalog.features_by_key.get(key), self.catalog.fo_ban_symbols)
        quality_clean = (
            bool(self.catalog.data_quality.get("alpha_allowed"))
            and str(self.catalog.data_quality.get("classification")) == "RESEARCH_CLEAN"
        )
        hard_failures = [f for f in liquidity.get("failures", []) if f == "fno_ban_list"]
        if hard_failures:
            approval = "BLOCKED_BY_RULE"
        elif liquidity["status"] == "FAIL" and quality_clean:
            approval = "BLOCKED_BY_LIQUIDITY"
        elif liquidity["status"] == "FAIL":
            approval = "CONDITIONAL_DATA_QUALITY"
        elif liquidity["status"] == "PASS":
            approval = "APPROVED"
        else:
            approval = "CONDITIONAL"
        base.update({
            "tier": tier,
            "role": role,
            "approval_status": approval,
            "trade_approved_policy": approval in {"APPROVED", "CONDITIONAL", "CONDITIONAL_DATA_QUALITY"},
            "trade_allowed_today": approval == "APPROVED" and quality_clean,
            "liquidity": liquidity,
            "reason": (
                f"{role} remains in the priority universe, but today's data quality is partial; "
                "refresh clean liquidity before activation."
                if approval == "CONDITIONAL_DATA_QUALITY"
                else self._approval_reason(role, liquidity)
            ),
        })
        return base

    def _signal_row(self, row: Dict[str, Any], role: str) -> Dict[str, Any]:
        base = compact_instrument(row)
        base.update({
            "tier": "TIER_B_SIGNAL",
            "role": role,
            "approval_status": "SIGNAL_ONLY",
            "trade_approved_policy": False,
            "trade_allowed_today": False,
            "liquidity": self.screen.screen(row, self.catalog.features_by_key.get(str(base.get("instrument_key"))), self.catalog.fo_ban_symbols),
            "reason": "Signal input only; not routed to the HFT execution universe.",
        })
        return base

    def _dynamic_option_rule(self, underlying: str) -> Dict[str, Any]:
        options = [
            row for row in self.catalog.instruments
            if is_option(row)
            and str(row.get("segment", "")).upper() == "NSE_FO"
            and infer_underlying(row) == normalize_symbol(underlying)
            and self._not_expired(row)
        ]
        expiries = sorted({parse_expiry(row.get("expiry")).date().isoformat() for row in options if parse_expiry(row.get("expiry"))})
        strikes = sorted({as_float(row.get("strike"), 0.0) for row in options if as_float(row.get("strike"), 0.0) > 0})
        return {
            "underlying": underlying,
            "tier": "TIER_A_CORE",
            "role": "index_options_atm_window",
            "approval_status": "DYNAMIC_RULE",
            "trade_approved_policy": True,
            "trade_allowed_today": False,
            "rule": "At session start choose nearest weekly/monthly expiry ATM +/- 2 strikes for CE and PE only.",
            "blocks": ["deep_otm_gt_3_strikes", "spread_gt_5_ticks", "fno_ban", "stale_or_missing_feed"],
            "available_expiries_sample": expiries[:6],
            "strike_count": len(strikes),
            "instrument_count": len(options),
        }

    def _build_blocked_summary(self) -> Dict[str, Any]:
        option_count = self._count_options()
        bse_cash = self._count_segment("BSE_EQ")
        return {
            "never_trade_rules": [
                "Below Nifty 500 market-cap cash names unless explicitly approved after liquidity review.",
                "F&O banned instruments.",
                "Deep OTM options beyond ATM +/- 3 strikes.",
                "Any instrument with spread above 5 ticks or 5 bps.",
                "SME IPO, penny stock and manipulated/low-liquidity cash names.",
                "Illiquid sector futures except BANKNIFTY and FINNIFTY.",
                "BSE cash for direct HFT, except cross-exchange research signals.",
            ],
            "counts": {
                "all_options_all_strikes_research_only": option_count,
                "bse_cash_research_or_cross_exchange_only": bse_cash,
                "fo_ban_symbols": len(self.catalog.fo_ban_symbols),
            },
            "fo_ban_symbols": self.catalog.fo_ban_symbols[:200],
        }

    def _count_segment(self, segment: str) -> int:
        return sum(1 for row in self.catalog.instruments if str(row.get("segment", "")).upper() == segment.upper())

    def _count_options(self) -> int:
        return sum(1 for row in self.catalog.instruments if is_option(row))

    @staticmethod
    def _approval_reason(role: str, liquidity: Dict[str, Any]) -> str:
        if liquidity.get("status") == "PASS":
            return f"{role} is in the structural priority universe and passes available liquidity checks."
        if liquidity.get("status") == "FAIL":
            return f"{role} is structurally relevant but blocked: {', '.join(liquidity.get('failures', []))}."
        return f"{role} is structurally relevant but needs live liquidity confirmation: {', '.join(liquidity.get('warnings', []))}."


class HermesUniverseReviewSubAgent:
    """Uses the configured model stack through ModelRouter; falls back deterministically."""

    def __init__(self, test_mode: bool = False):
        self.test_mode = test_mode or os.getenv("AGENT_TEST_MODE", "false").lower() == "true"

    async def review(self, universe: Dict[str, Any]) -> Dict[str, Any]:
        summary = universe.get("summary", {})
        quality = universe.get("data_quality", {})
        deterministic = (
            f"Universe generated with {summary.get('approved_key_count', 0)} approved keys, "
            f"{summary.get('signal_key_count', 0)} signal keys, and data quality "
            f"{quality.get('classification', 'UNKNOWN')}. Live activation remains disabled unless "
            "data quality and liquidity checks are clean."
        )
        if self.test_mode:
            return {"status": "SKIPPED_TEST_MODE", "summary": deterministic, "model_route": "deterministic"}

        prompt = (
            "You are Hermes, the self-evolving review layer for an Indian AI prop firm. "
            "Review this generated instrument universe. Return a concise JSON object with "
            "exactly these fields: summary (a nonempty string stating the approved key count, "
            "signal key count, and data quality classification), top_risks (an array of strings), "
            "recommended_next_checks (an array of strings), and approval_note (a nonempty string). "
            "Return raw JSON only, without markdown or code fences. Do not invent missing facts. "
            "This is review-only: live activation remains disabled pending independent risk, "
            "data-quality and liquidity validation and explicit operator approval. Never suggest "
            "auto-enabling live order placement.\n\n"
            f"UNIVERSE_SUMMARY={json.dumps(summary, sort_keys=True)}\n"
            f"DATA_QUALITY={json.dumps(quality, sort_keys=True)}"
        )
        try:
            response = await ModelRouter().call("instrument_universe_agent", prompt)
            text = str(response).strip()
            if not text:
                raise ValueError("Model route returned no review; model unavailable or generation failed")
            review = json.loads(text)
            if not isinstance(review, dict) or set(review) != {
                "summary", "top_risks", "recommended_next_checks", "approval_note"
            }:
                raise ValueError("Model review does not match the required JSON fields")
            if any(not isinstance(review[key], str) or not review[key].strip()
                   for key in ("summary", "approval_note")):
                raise ValueError("Model review summary and approval_note must be nonempty strings")
            if any(not isinstance(review[key], list) or any(not isinstance(item, str) for item in review[key])
                   for key in ("top_risks", "recommended_next_checks")):
                raise ValueError("Model review risks and checks must be arrays of strings")
            # Truncating raw JSON at 3000 characters could turn a valid review into
            # malformed output. The model route already bounds output tokens.
            return {"status": "REVIEWED", "summary": json.dumps(review, sort_keys=True),
                    "model_route": "instrument_universe_agent"}
        except Exception as exc:
            return {"status": "FALLBACK", "summary": deterministic, "model_route": "deterministic", "error": str(exc)[:300]}


class OpenClawUniverseReviewSubAgent:
    """Writes an OpenClaw review artifact for human review."""

    def __init__(self, root: Path = ROOT, test_mode: bool = False):
        self.root = root
        self.test_mode = test_mode or os.getenv("AGENT_TEST_MODE", "false").lower() == "true"

    def review(self, universe: Dict[str, Any], hermes: Dict[str, Any]) -> Dict[str, Any]:
        if self.test_mode:
            return {"status": "SKIPPED_TEST_MODE"}
        script = self.root / "infrastructure/ops/scripts/openclaw_bridge.py"
        if not script.exists():
            return {"status": "MISSING_OPENCLAW_BRIDGE"}
        summary = universe.get("summary", {})
        quality = universe.get("data_quality", {})
        body = (
            f"Policy: {POLICY_VERSION}\n"
            f"Approved keys: {summary.get('approved_key_count', 0)}\n"
            f"Signal keys: {summary.get('signal_key_count', 0)}\n"
            f"Data quality: {quality.get('classification', 'UNKNOWN')}\n"
            f"Hermes: {hermes.get('summary', '')[:1200]}\n"
            "Decision: review-only. No generated universe is auto-routed to live execution."
        )
        cmd = [
            sys.executable,
            str(script),
            "review",
            "--title",
            f"Instrument Universe Review {today_key()}",
            "--body",
            body,
            "--source",
            "instrument_universe_agent",
            "--decision",
            "OBSERVATION",
            "--tags",
            "universe,alpha,research,risk",
        ]
        try:
            result = subprocess.run(cmd, cwd=str(self.root), text=True, capture_output=True, timeout=20)
            return {
                "status": "OK" if result.returncode == 0 else "FAILED",
                "returncode": result.returncode,
                "stdout": result.stdout.strip()[-1000:],
                "stderr": result.stderr.strip()[-1000:],
            }
        except Exception as exc:
            return {"status": "FAILED", "error": str(exc)[:300]}


class InstrumentUniverseAgent(AgentBase):
    """Daily approved trading universe builder with Hermes and OpenClaw review."""

    def __init__(self, *, apply_config: bool = False, openclaw: bool = True):
        super().__init__(
            name="instrument_universe_agent",
            interval_seconds=24 * 60 * 60,
            market_hours_only=False,
        )
        self.apply_config = apply_config
        self.openclaw_enabled = openclaw
        self.config_manager = ConfigManager()
        self.test_mode = os.getenv("AGENT_TEST_MODE", "false").lower() == "true"

    async def run_once(self) -> Dict[str, Any]:
        catalog = InstrumentCatalogSubAgent().load()
        universe = PolicyClassificationSubAgent(catalog).build()
        hermes = await HermesUniverseReviewSubAgent(test_mode=self.test_mode).review(universe)
        universe["hermes_review"] = hermes

        openclaw = {"status": "DISABLED"}
        if self.openclaw_enabled:
            openclaw = OpenClawUniverseReviewSubAgent(test_mode=self.test_mode).review(universe, hermes)
        universe["openclaw_review"] = openclaw

        artifacts = self._write_artifacts(universe)
        universe["artifacts"] = artifacts
        skill = self._propose_hermes_skill(universe) if not self.test_mode else {"status": "SKIPPED_TEST_MODE"}
        universe["hermes_skill_proposal"] = skill
        artifacts = self._write_artifacts(universe)
        universe["artifacts"] = artifacts
        config_update = self._apply_config_reference(artifacts, universe) if self.apply_config else {"status": "NOT_APPLIED_REVIEW_ONLY"}
        universe["config_update"] = config_update

        self.log_event("instrument_universe_generated", "Generated approved trading universe", {
            "approved_key_count": universe["summary"]["approved_key_count"],
            "signal_key_count": universe["summary"]["signal_key_count"],
            "data_quality": universe["data_quality"]["classification"],
            "config_update": config_update.get("status"),
        })
        return universe

    def _write_artifacts(self, universe: Dict[str, Any]) -> Dict[str, str]:
        day = today_key()
        paths = {
            "dated_universe": ROOT / f"research/data/universe/approved_trading_universe_{day}.json",
            "latest_universe": ROOT / "research/data/universe/approved_trading_universe_latest.json",
            "generated_config": ROOT / "config/instrument_universe.generated.json",
            "signal": ROOT / "intelligence/agents/signals/approved_trading_universe.json",
            "report": ROOT / f"intelligence/agents/reports/instrument_universe_{day}.json",
            "proposal": ROOT / f"intelligence/agents/proposals/instrument_universe_changes_{day}.json",
        }
        for key, path in paths.items():
            write_json(path, universe)
        return {key: str(path.relative_to(ROOT)) for key, path in paths.items()}

    def _apply_config_reference(self, artifacts: Dict[str, str], universe: Dict[str, Any]) -> Dict[str, Any]:
        try:
            self.config_manager.write_param("root", "approved_trading_universe_source", artifacts["generated_config"])
            self.config_manager.write_param("root", "approved_trading_universe_policy_version", POLICY_VERSION)
            self.config_manager.write_param("root", "approved_trading_universe_generated_at", universe.get("generated_at"))
            self.config_manager.write_param("root", "approved_trading_universe_approved_count", universe["summary"]["approved_key_count"])
            return {"status": "APPLIED_REFERENCE_ONLY", "path": artifacts["generated_config"]}
        except Exception as exc:
            return {"status": "FAILED", "error": str(exc)[:300]}

    def _propose_hermes_skill(self, universe: Dict[str, Any]) -> Dict[str, Any]:
        try:
            registry = HermesSkillRegistry()
            summary = universe.get("summary", {})
            result = registry.propose({
                "title": "Instrument Universe Governance Playbook",
                "category": "research_risk",
                "source_agents": ["instrument_universe_agent", "hermes", "openclaw"],
                "evidence_paths": list((universe.get("artifacts") or {}).values()),
                "problem_pattern": "Broad universe collection creates noisy alpha candidates unless liquid tradeable instruments are separated from signal-only and research-only instruments.",
                "proposed_skill": (
                    "Before paper or live activation, generate the approved trading universe from instrument master, "
                    "liquidity features, F&O ban status, and data-quality gates. Keep direct trading limited to "
                    "index futures, ATM option windows, and liquid large-cap stock futures."
                ),
                "safe_usage": "Review-only. It may generate config artifacts, but must not place orders or auto-enable live execution.",
                "test_plan": "Run instrument_universe_agent --test, then --run-once. Verify generated config and OpenClaw review artifacts.",
                "risk_level": "medium",
                "confidence": 0.82 if summary.get("approved_key_count", 0) else 0.45,
            })
            return {
                "status": "PROPOSED",
                "path": f"intelligence/agents/proposals/hermes_skills/{result.get('id')}/skill.json",
                "id": result.get("id"),
            }
        except Exception as exc:
            return {"status": "FAILED", "error": str(exc)[:300]}


async def _run_cli(args: argparse.Namespace) -> int:
    load_dotenv(ROOT / ".env")
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = InstrumentUniverseAgent(apply_config=args.apply_config, openclaw=not args.no_openclaw)
    result = await agent.run_once()
    if args.test:
        assert result["summary"]["instrument_master_count"] >= 0
        assert "approved_trading_universe" in result
        assert result["config_update"]["status"] in {"NOT_APPLIED_REVIEW_ONLY", "APPLIED_REFERENCE_ONLY"}
        print("instrument_universe_agent test passed")
    else:
        print(json.dumps({
            "status": "OK",
            "approved_key_count": result["summary"]["approved_key_count"],
            "signal_key_count": result["summary"]["signal_key_count"],
            "data_quality": result["data_quality"]["classification"],
            "config": result["artifacts"]["generated_config"],
            "report": result["artifacts"]["report"],
            "openclaw": result["openclaw_review"].get("status"),
            "config_update": result["config_update"].get("status"),
        }, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate approved trading universe config with Hermes/OpenClaw review")
    parser.add_argument("--run-once", action="store_true", help="Generate artifacts once")
    parser.add_argument("--test", action="store_true", help="Run smoke test")
    parser.add_argument("--apply-config", action="store_true", help="Write generated-universe reference metadata into config.yaml")
    parser.add_argument("--no-openclaw", action="store_true", help="Skip OpenClaw review artifact")
    args = parser.parse_args()
    if not args.run_once and not args.test:
        args.run_once = True
    return asyncio.run(_run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
