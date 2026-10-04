from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data.research.data_lake import DataLakeWriter


IST = ZoneInfo("Asia/Kolkata")
INDEX_UNDERLYINGS = {
    "NIFTY",
    "BANKNIFTY",
    "FINNIFTY",
    "MIDCPNIFTY",
    "NIFTYNXT50",
    "SENSEX",
    "BANKEX",
}
LIQUID_UNDERLYINGS = {
    "NIFTY",
    "BANKNIFTY",
    "FINNIFTY",
    "MIDCPNIFTY",
    "RELIANCE",
    "HDFCBANK",
    "ICICIBANK",
    "INFY",
    "TCS",
    "SBIN",
    "AXISBANK",
    "KOTAKBANK",
    "BHARTIARTL",
    "LT",
    "ITC",
    "TATAMOTORS",
    "ADANIENT",
    "TATASTEEL",
    "MARUTI",
}
ETF_HINTS = (
    "BEES",
    "ETF",
    "IETF",
    "LIQUID",
    "SETF",
    "GOLDBEES",
    "SILVERBEES",
    "NIFTYBEES",
    "BANKBEES",
)
NON_EQUITY_CASH_TYPES = {"SG", "TB", "GS", "GB", "B", "N0", "N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8", "N9"}


@dataclass(frozen=True)
class UniverseBuildResult:
    report_path: Path
    signal_path: Path
    sqlite_path: Path
    total_instruments: int
    category_counts: dict[str, int]
    tier_counts: dict[str, int]


class UniverseManager:
    def __init__(
        self,
        instruments_path: str | Path = "research/data/reference_data/instruments.json",
        output_dir: str | Path = "research/data/universe",
        lake_root: str | Path = "research/data/lake",
        signal_dir: str | Path = "intelligence/agents/signals",
        market_stats_path: str | Path = "research/data/market_data/stats.json",
    ) -> None:
        self.instruments_path = Path(instruments_path)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.sqlite_path = self.output_dir / "instrument_catalog.sqlite"
        self.lake = DataLakeWriter(lake_root)
        self.signal_dir = Path(signal_dir)
        self.market_stats_path = Path(market_stats_path)

    def build(
        self,
        *,
        max_tier_a: int = 500,
        max_tier_b: int = 5000,
        per_category_limit: int = 100,
    ) -> UniverseBuildResult:
        rows = self.load_instruments()
        stats = self._load_market_stats()
        enriched = [self._enrich(row, stats) for row in rows]
        enriched.sort(key=lambda row: (-float(row["research_score"]), str(row["instrument_key"])))
        self._assign_tiers(enriched, max_tier_a=max_tier_a, max_tier_b=max_tier_b)
        self._write_sqlite(enriched)
        self.lake.write_parquet_or_jsonl("instrument_master", enriched, name="instrument_master")

        now = datetime.now(IST)
        date_key = now.strftime("%Y%m%d")
        category_counts = dict(Counter(str(row["research_category"]) for row in enriched))
        tier_counts = dict(Counter(str(row["research_tier"]) for row in enriched))
        top_by_category = self._top_by_category(enriched, limit=per_category_limit)
        tier_a_keys = [str(row["instrument_key"]) for row in enriched if row["research_tier"] == "A"]
        tier_b_keys = [str(row["instrument_key"]) for row in enriched if row["research_tier"] == "B"]
        option_chain_summary = self.option_chain_summary(enriched)

        report = {
            "ts_ns": time.time_ns(),
            "ts_ist": now.isoformat(),
            "source": str(self.instruments_path),
            "policy": {
                "tier_a": "live tick/L2 recording and paper-candidate pool",
                "tier_b": "research collection pool with OHLC/options/news joins",
                "tier_c": "catalog-only archive until promoted by liquidity/event score",
                "max_tier_a": max_tier_a,
                "max_tier_b": max_tier_b,
            },
            "total_instruments": len(enriched),
            "category_counts": category_counts,
            "tier_counts": tier_counts,
            "top_by_category": top_by_category,
            "option_chain_summary": option_chain_summary,
            "tier_a_instrument_keys": tier_a_keys,
            "tier_b_instrument_keys": tier_b_keys[: max(0, min(len(tier_b_keys), 2000))],
        }
        report_path = self.output_dir / f"research_universe_{date_key}.json"
        self._write_json(report_path, report)
        self._write_json(self.output_dir / "research_universe_latest.json", report)

        signal = {
            "ts_ns": report["ts_ns"],
            "ts_ist": report["ts_ist"],
            "total_instruments": len(enriched),
            "category_counts": category_counts,
            "tier_counts": tier_counts,
            "tier_a_instrument_keys": tier_a_keys,
            "top_by_category": top_by_category,
            "note": "Research universe is broad; live/paper execution should consume only configured trading universe unless explicitly promoted.",
        }
        signal_path = self.signal_dir / "research_universe.json"
        self._write_json(signal_path, signal)
        return UniverseBuildResult(report_path, signal_path, self.sqlite_path, len(enriched), category_counts, tier_counts)

    def load_instruments(self) -> list[dict[str, Any]]:
        if not self.instruments_path.exists():
            return []
        try:
            payload = json.loads(self.instruments_path.read_text(encoding="utf-8"))
        except Exception:
            return []
        rows = payload.get("instruments", payload) if isinstance(payload, dict) else payload
        return [row for row in rows if isinstance(row, dict) and row.get("instrument_key")]

    def option_chain_summary(self, rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        source = rows if rows is not None else [self._enrich(row, {}) for row in self.load_instruments()]
        chains: dict[str, dict[str, Any]] = {}
        for row in source:
            if row.get("derivative_kind") != "option":
                continue
            underlying = str(row.get("underlying") or "UNKNOWN")
            expiry = str(row.get("expiry") or "")
            key = f"{underlying}|{expiry}"
            chain = chains.setdefault(
                key,
                {
                    "underlying": underlying,
                    "expiry": expiry,
                    "segment": row.get("segment", ""),
                    "ce": 0,
                    "pe": 0,
                    "strikes": set(),
                    "lot_size": row.get("lot_size", 0),
                    "nearest_expiry_days": row.get("expiry_days"),
                },
            )
            option_type = str(row.get("type") or "").upper()
            if option_type == "CE":
                chain["ce"] += 1
            elif option_type == "PE":
                chain["pe"] += 1
            strike = self._float(row.get("strike"), 0.0)
            if strike:
                chain["strikes"].add(strike)
            days = row.get("expiry_days")
            if isinstance(days, int) and (chain["nearest_expiry_days"] is None or days < chain["nearest_expiry_days"]):
                chain["nearest_expiry_days"] = days
        compact = []
        for chain in chains.values():
            strikes = sorted(chain.pop("strikes"))
            chain["strike_count"] = len(strikes)
            chain["min_strike"] = strikes[0] if strikes else 0.0
            chain["max_strike"] = strikes[-1] if strikes else 0.0
            compact.append(chain)
        compact.sort(key=lambda item: (str(item["underlying"]), item.get("nearest_expiry_days") or 99999, str(item["expiry"])))
        by_underlying = Counter(str(item["underlying"]) for item in compact)
        return {
            "chains": len(compact),
            "underlyings": len(by_underlying),
            "top_underlyings": dict(by_underlying.most_common(30)),
            "samples": compact[:200],
        }

    def _enrich(self, row: dict[str, Any], stats: dict[str, Any]) -> dict[str, Any]:
        enriched = dict(row)
        symbol = str(enriched.get("symbol") or "").upper().strip()
        segment = str(enriched.get("segment") or "").upper()
        inst_type = str(enriched.get("type") or "").upper()
        underlying = self._underlying(symbol, inst_type)
        expiry_days = self._expiry_days(enriched.get("expiry"))
        category = self._category(segment, inst_type, symbol, underlying, self._float(enriched.get("strike"), 0.0))
        derivative_kind = "option" if inst_type in {"CE", "PE"} else "future" if inst_type in {"F", "FUT"} else ""
        score = self._score(enriched, category, symbol, underlying, expiry_days, stats)
        enriched.update(
            {
                "symbol": symbol,
                "segment": segment,
                "type": inst_type,
                "underlying": underlying,
                "research_category": category,
                "research_score": round(score, 3),
                "research_tier": "C",
                "derivative_kind": derivative_kind,
                "expiry_days": expiry_days,
                "tradability_reason": self._tradability_reason(category, symbol, underlying, expiry_days),
            }
        )
        return enriched

    def _category(self, segment: str, inst_type: str, symbol: str, underlying: str, strike: float) -> str:
        if segment in {"NSE_INDEX", "BSE_INDEX", "GLOBAL_INDEX", "GLOBAL_INDICATOR"}:
            return "index"
        if segment in {"NSE_COM", "MCX_FO"}:
            return "commodity_derivatives"
        if segment in {"BCD_FO", "NCD_FO"}:
            return "currency_derivatives"
        if segment in {"NSE_EQ", "BSE_EQ"}:
            if any(hint in symbol for hint in ETF_HINTS):
                return "etf"
            if inst_type in NON_EQUITY_CASH_TYPES:
                return "cash_other"
            return "nse_cash" if segment == "NSE_EQ" else "bse_cash"
        if segment in {"NSE_FO", "BSE_FO"}:
            index_like = underlying in INDEX_UNDERLYINGS or any(underlying.startswith(x) for x in INDEX_UNDERLYINGS)
            if inst_type in {"CE", "PE"}:
                return "index_options" if index_like else "stock_options"
            if inst_type in {"F", "FUT"} or strike == 0:
                return "index_futures" if index_like else "stock_futures"
            return "fo_other"
        return "other"

    def _score(
        self,
        row: dict[str, Any],
        category: str,
        symbol: str,
        underlying: str,
        expiry_days: int | None,
        stats: dict[str, Any],
    ) -> float:
        base = {
            "index_options": 88,
            "index_futures": 84,
            "nse_cash": 72,
            "etf": 70,
            "stock_futures": 66,
            "stock_options": 62,
            "bse_cash": 50,
            "currency_derivatives": 48,
            "commodity_derivatives": 45,
            "index": 42,
            "cash_other": 10,
        }.get(category, 20)
        score = float(base)
        if underlying in LIQUID_UNDERLYINGS or symbol in LIQUID_UNDERLYINGS:
            score += 12
        if any(hint in symbol for hint in ("NIFTYBEES", "BANKBEES", "GOLDBEES", "SILVERBEES")):
            score += 10
        if expiry_days is not None:
            if 0 <= expiry_days <= 14:
                score += 12
            elif expiry_days <= 45:
                score += 8
            elif expiry_days <= 120:
                score += 3
            else:
                score -= 8
        lot_size = self._float(row.get("lot_size"), 1.0)
        if lot_size <= 0:
            score -= 15
        elif lot_size > 5000:
            score -= 8
        tick_size = self._float(row.get("tick_size"), 0.05)
        if tick_size <= 0:
            score -= 8
        if category == "cash_other":
            score -= 40
        instrument_key = str(row.get("instrument_key") or "")
        stat = stats.get(instrument_key, {})
        adv = self._float(stat.get("average_daily_volume"), 0.0) if isinstance(stat, dict) else 0.0
        vol = self._float(stat.get("rolling_20d_vol"), 0.0) if isinstance(stat, dict) else 0.0
        if adv > 0:
            score += min(15.0, math.log10(max(1.0, adv)) * 2.0)
        if 0.005 <= vol <= 0.06:
            score += 4
        elif vol > 0.12:
            score -= 5
        return max(0.0, min(score, 100.0))

    def _assign_tiers(self, rows: list[dict[str, Any]], *, max_tier_a: int, max_tier_b: int) -> None:
        for row in rows:
            row["research_tier"] = "C"

        tier_a_quota = {
            "index_options": 120,
            "stock_options": 90,
            "nse_cash": 80,
            "bse_cash": 35,
            "etf": 35,
            "index_futures": 20,
            "stock_futures": 80,
            "currency_derivatives": 20,
            "commodity_derivatives": 20,
        }
        tier_a_min_score = {
            "index_options": 70,
            "stock_options": 58,
            "nse_cash": 60,
            "bse_cash": 48,
            "etf": 50,
            "index_futures": 65,
            "stock_futures": 58,
            "currency_derivatives": 42,
            "commodity_derivatives": 40,
        }
        assigned_a = self._assign_by_quota(
            rows,
            tier="A",
            total_limit=max_tier_a,
            quotas=tier_a_quota,
            minimum_scores=tier_a_min_score,
        )
        if assigned_a < max_tier_a:
            for row in rows:
                if assigned_a >= max_tier_a:
                    break
                if row["research_tier"] != "C":
                    continue
                category = str(row["research_category"])
                score = float(row["research_score"])
                if category not in {"cash_other", "other"} and score >= 70:
                    row["research_tier"] = "A"
                    assigned_a += 1

        tier_b_quota = {
            "index_options": 1100,
            "stock_options": 1200,
            "nse_cash": 700,
            "bse_cash": 350,
            "etf": 120,
            "index_futures": 60,
            "stock_futures": 500,
            "currency_derivatives": 500,
            "commodity_derivatives": 470,
        }
        assigned_b = self._assign_by_quota(
            rows,
            tier="B",
            total_limit=max_tier_b,
            quotas=tier_b_quota,
            minimum_scores={category: 35 for category in tier_b_quota},
        )
        if assigned_b < max_tier_b:
            for row in rows:
                if assigned_b >= max_tier_b:
                    break
                if row["research_tier"] != "C":
                    continue
                category = str(row["research_category"])
                score = float(row["research_score"])
                if category not in {"cash_other", "other"} and score >= 45:
                    row["research_tier"] = "B"
                    assigned_b += 1

    def _assign_by_quota(
        self,
        rows: list[dict[str, Any]],
        *,
        tier: str,
        total_limit: int,
        quotas: dict[str, int],
        minimum_scores: dict[str, float],
    ) -> int:
        assigned = 0
        by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            if row["research_tier"] == "C":
                by_category[str(row["research_category"])].append(row)
        for category, quota in quotas.items():
            taken = 0
            for row in by_category.get(category, []):
                if assigned >= total_limit or taken >= quota:
                    break
                if row["research_tier"] != "C":
                    continue
                if float(row["research_score"]) < float(minimum_scores.get(category, 0)):
                    continue
                row["research_tier"] = tier
                assigned += 1
                taken += 1
        return assigned

    def _write_sqlite(self, rows: list[dict[str, Any]]) -> None:
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.sqlite_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS instruments (
                  instrument_key TEXT PRIMARY KEY,
                  symbol TEXT,
                  segment TEXT,
                  instrument_type TEXT,
                  underlying TEXT,
                  expiry TEXT,
                  expiry_days INTEGER,
                  strike REAL,
                  lot_size INTEGER,
                  tick_size REAL,
                  category TEXT,
                  tier TEXT,
                  score REAL,
                  payload TEXT NOT NULL,
                  updated_ns INTEGER NOT NULL
                )
                """
            )
            conn.execute("DELETE FROM instruments")
            conn.executemany(
                """
                INSERT OR REPLACE INTO instruments
                (instrument_key,symbol,segment,instrument_type,underlying,expiry,expiry_days,strike,lot_size,tick_size,category,tier,score,payload,updated_ns)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                [
                    (
                        str(row.get("instrument_key") or ""),
                        str(row.get("symbol") or ""),
                        str(row.get("segment") or ""),
                        str(row.get("type") or ""),
                        str(row.get("underlying") or ""),
                        str(row.get("expiry") or ""),
                        row.get("expiry_days"),
                        self._float(row.get("strike"), 0.0),
                        int(self._float(row.get("lot_size"), 0.0)),
                        self._float(row.get("tick_size"), 0.0),
                        str(row.get("research_category") or ""),
                        str(row.get("research_tier") or ""),
                        self._float(row.get("research_score"), 0.0),
                        json.dumps(row, separators=(",", ":")),
                        time.time_ns(),
                    )
                    for row in rows
                ],
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_instruments_category ON instruments(category)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_instruments_tier ON instruments(tier)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_instruments_underlying ON instruments(underlying)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_instruments_expiry ON instruments(expiry)")

    def _top_by_category(self, rows: list[dict[str, Any]], *, limit: int) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            bucket = grouped[str(row["research_category"])]
            if len(bucket) < limit:
                bucket.append(
                    {
                        "instrument_key": row.get("instrument_key"),
                        "symbol": row.get("symbol"),
                        "underlying": row.get("underlying"),
                        "segment": row.get("segment"),
                        "type": row.get("type"),
                        "expiry": row.get("expiry"),
                        "expiry_days": row.get("expiry_days"),
                        "strike": row.get("strike"),
                        "tier": row.get("research_tier"),
                        "score": row.get("research_score"),
                    }
                )
        return dict(sorted(grouped.items()))

    def _load_market_stats(self) -> dict[str, Any]:
        path = self.market_stats_path
        if not path.exists():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            stats = payload.get("stats", payload)
            return stats if isinstance(stats, dict) else {}
        except Exception:
            return {}

    def _tradability_reason(self, category: str, symbol: str, underlying: str, expiry_days: int | None) -> str:
        parts = [category]
        if underlying in LIQUID_UNDERLYINGS or symbol in LIQUID_UNDERLYINGS:
            parts.append("liquid_underlying")
        if expiry_days is not None and expiry_days <= 45:
            parts.append("near_expiry")
        return ",".join(parts)

    def _underlying(self, symbol: str, inst_type: str) -> str:
        if not symbol:
            return ""
        if inst_type in {"F", "FUT"}:
            return symbol.split(" FUT ", 1)[0].strip()
        if inst_type in {"CE", "PE"}:
            match = re.match(r"^(.+?)\s+\d+(?:\.\d+)?\s+(CE|PE)\b", symbol)
            if match:
                return match.group(1).strip()
        if " " in symbol:
            return symbol.split(" ", 1)[0].strip()
        return symbol.strip()

    def _expiry_days(self, value: Any) -> int | None:
        if value in (None, ""):
            return None
        text = str(value)
        try:
            raw = float(text)
            if raw > 10_000_000_000:
                dt = datetime.fromtimestamp(raw / 1000.0, tz=timezone.utc).astimezone(IST)
                return (dt.date() - datetime.now(IST).date()).days
        except Exception:
            pass
        for fmt in ("%Y-%m-%d", "%d %b %y", "%d %b %Y"):
            try:
                dt = datetime.strptime(text, fmt).replace(tzinfo=IST)
                return (dt.date() - datetime.now(IST).date()).days
            except Exception:
                continue
        return None

    @staticmethod
    def _float(value: Any, default: float) -> float:
        try:
            return float(value)
        except Exception:
            return default

    def _write_json(self, path: str | Path, payload: Any) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(p)
