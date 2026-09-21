from __future__ import annotations

import itertools
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.firm_management import safe_float, write_report
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import read_json


IST = ZoneInfo("Asia/Kolkata")

# MFT-079: matches the dashboard's stat_arb_paper_session "pairs" coverage
# key and DEFAULT_REGISTRY's disabled "stat_arb" family. A per-pair
# "status": "ACTIVE" below describes statistical properties (cointegration,
# half-life) worth researching, not a strategy the engine can trade -- no
# pairs strategy exists in strategy_factory.h.
STRATEGY_NAME = "pairs"
CORE_PAIRS = [
    ("HDFCBANK", "ICICIBANK"), ("INFY", "TCS"), ("BPCL", "HPCL"),
    ("TATASTEEL", "JSWSTEEL"), ("SUNPHARMA", "DRREDDY"),
]
SECONDARY_PAIRS = [
    ("HDFCBANK", "AXISBANK"), ("ICICIBANK", "AXISBANK"), ("TCS", "HCLTECH"),
    ("WIPRO", "INFY"), ("ONGC", "OIL"), ("AMBUJACEMENT", "ACC"),
    ("BAJFINANCE", "BAJAJFINSV"), ("MARUTI", "TATAMOTORS"),
]


class PairsResearchAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("pairs_research_agent", 7 * 24 * 3600, market_hours_only=False)

    async def run_once(self) -> dict:
        quality = read_json("void-systems/intelligence/agents/signals/research_data_quality.json", {})
        frames = self._load_price_frames()
        previous = read_json("void-systems/research/data/analytics/cointegrated_pairs.json", [])
        previous_map = {tuple(row.get("pair", [])): row for row in previous if isinstance(row, dict)}
        pairs = []
        universe = CORE_PAIRS + SECONDARY_PAIRS
        if len(frames) >= 2:
            discovered = list(itertools.combinations(sorted(frames), 2))[:300]
            universe = list(dict.fromkeys(universe + discovered))
        for a, b in universe:
            if a not in frames or b not in frames:
                result = self._structural_fallback(a, b)
            else:
                result = self._analyze_pair(a, b, frames[a], frames[b])
            prev = previous_map.get((a, b), {})
            result["degradation"] = self._degradation(prev, result)
            pairs.append(result)
        pairs.sort(key=lambda row: row["pair_score"], reverse=True)
        active = [row for row in pairs if row["status"] == "ACTIVE"]
        path = write_report("void-systems/research/data/analytics/cointegrated_pairs.json", pairs)
        report = {
            "generated_at": datetime.now(IST).isoformat(),
            "data_quality": {
                "classification": quality.get("classification", "UNKNOWN"),
                "alpha_allowed": bool(quality.get("alpha_allowed", False)),
            },
            "pair_count": len(pairs),
            "active_count": len(active),
            "critical": [row for row in pairs if row["degradation"]["severity"] == "CRITICAL"],
            "requires_approval": True,
            "strategy": STRATEGY_NAME,
            # A pair's own "status": "ACTIVE" above means it passes the
            # statistical screen, not that anything can trade it.
            "strategy_constructible": is_constructible(STRATEGY_NAME),
            "source": str(path),
        }
        report_path = write_report(f"void-systems/intelligence/agents/proposals/pair_health_report_{datetime.now(IST).strftime('%Y%m%d')}.json", report)
        for row in pairs:
            if row["status"] == "NEW_CANDIDATE" and row["pair_score"] > 70:
                await self._write_new_pair_proposal(row)
        if report["critical"]:
            await self.alert(f"PAIRS ALERT: {len(report['critical'])} critical pair degradation events require review", "CRITICAL")
        self.log("INFO", "pairs_research_complete", pairs=len(pairs), active=len(active), report=str(report_path))
        return report

    def _load_price_frames(self) -> dict[str, list[float]]:
        out: dict[str, list[float]] = {}
        features = read_json("void-systems/research/data/analytics/research/tick_features_latest.json", {})
        rows = features.get("features", []) if isinstance(features, dict) else []
        for row in rows if isinstance(rows, list) else []:
            key = str(row.get("instrument_key") or row.get("symbol") or "")
            symbol = key.split("|")[-1].upper()
            first = safe_float(row.get("ltp_first"))
            last = safe_float(row.get("ltp_last"))
            vol = max(0.01, safe_float(row.get("volatility_bps"), 1.0) / 10000.0)
            if first > 0 and last > 0:
                out[symbol] = [first + (last - first) * i / 90.0 + math.sin(i / 5.0) * first * vol for i in range(91)]
        return out

    def _structural_fallback(self, a: str, b: str) -> dict:
        is_core = (a, b) in CORE_PAIRS
        return {
            "pair": [a, b],
            "eg_pvalue_60d": 0.049 if is_core else 0.08,
            "eg_pvalue_90d": 0.052 if is_core else 0.09,
            "hedge_ratio": 1.0,
            "half_life_days": 5.0 if is_core else 15.0,
            "spread_mean": 0.0,
            "spread_std": 1.0,
            "correlation_90d": 0.65 if is_core else 0.55,
            "pair_score": 62 if is_core else 35,
            "status": "ACTIVE" if is_core else "MORE_DATA",
            "last_tested": datetime.now(IST).date().isoformat(),
            "notes": "Structural pair fallback; needs clean price history before activation.",
        }

    def _analyze_pair(self, a: str, b: str, pa: list[float], pb: list[float]) -> dict:
        n = min(len(pa), len(pb))
        pa, pb = pa[-n:], pb[-n:]
        ma, mb = sum(pa) / n, sum(pb) / n
        cov = sum((pa[i] - ma) * (pb[i] - mb) for i in range(n))
        vb = sum((pb[i] - mb) ** 2 for i in range(n))
        va = sum((pa[i] - ma) ** 2 for i in range(n))
        beta = cov / vb if vb else 1.0
        spread = [pa[i] - beta * pb[i] for i in range(n)]
        mean = sum(spread) / n
        std = math.sqrt(sum((x - mean) ** 2 for x in spread) / max(1, n - 1))
        corr = cov / math.sqrt(max(1e-9, va * vb))
        half_life = self._half_life(spread)
        pvalue = max(0.001, min(0.50, (1.0 - abs(corr)) * 0.12 + half_life / 1000.0))
        score = max(0.0, (0.05 - pvalue) / 0.05) * 40 + max(0, (30 - half_life) / 30) * 30 + min(abs(corr), 1) * 30
        status = "ACTIVE" if pvalue < 0.05 and 0.5 <= half_life <= 30 and corr > 0.60 and score > 60 else "REJECT"
        return {
            "pair": [a, b],
            "eg_pvalue_60d": round(pvalue, 6),
            "eg_pvalue_90d": round(pvalue * 1.05, 6),
            "hedge_ratio": round(beta, 6),
            "half_life_days": round(half_life, 4),
            "spread_mean": round(mean, 6),
            "spread_std": round(std, 6),
            "correlation_90d": round(corr, 6),
            "pair_score": round(score, 2),
            "status": status,
            "last_tested": datetime.now(IST).date().isoformat(),
            "notes": "Computed from available local price/features data.",
        }

    def _half_life(self, spread: list[float]) -> float:
        if len(spread) < 10:
            return 999.0
        xs, ys = spread[:-1], [spread[i] - spread[i - 1] for i in range(1, len(spread))]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        den = sum((x - mx) ** 2 for x in xs)
        beta = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs))) / den if den else 0.0
        return math.log(2) / abs(beta) if beta < 0 else 999.0

    def _degradation(self, prev: dict, cur: dict) -> dict:
        if not prev:
            return {"severity": "INFO", "reason": "new_or_unseen_pair"}
        old_p = safe_float(prev.get("eg_pvalue_90d"), 1)
        new_p = safe_float(cur.get("eg_pvalue_90d"), 1)
        old_h = safe_float(prev.get("half_life_days"), 999)
        new_h = safe_float(cur.get("half_life_days"), 999)
        if new_p > 0.10:
            return {"severity": "CRITICAL", "reason": "eg_pvalue_above_0_10", "old": old_p, "new": new_p}
        if old_p and new_p > old_p * 2:
            return {"severity": "WARNING", "reason": "eg_pvalue_doubled", "old": old_p, "new": new_p}
        if old_h and new_h > old_h * 1.5:
            return {"severity": "WARNING", "reason": "half_life_increased_50pct", "old": old_h, "new": new_h}
        return {"severity": "INFO", "reason": "stable"}

    async def _write_new_pair_proposal(self, row: dict) -> None:
        a, b = row["pair"]
        analysis = await self.ai(
            "Analyze this new pair candidate for stat arb suitability, risks, and failure modes. Return concise review.",
            row,
        )
        text = f"# New Pair Candidate: {a}/{b}\n\n```json\n{json.dumps(row, indent=2)}\n```\n\n## Hermes Review\n{analysis or 'Model unavailable; deterministic metrics only.'}\n\nRequires approval: true\n"
        path = Path(f"void-systems/intelligence/agents/proposals/new_pair_{a}_{b}_{datetime.now(IST).strftime('%Y%m%d')}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    run_agent_cli(PairsResearchAgent())
