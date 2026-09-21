from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from data.research.backfill import load_latest_lake_records, write_atomic_json
from data.research.data_lake import DataLakeWriter, LakeWriteResult


IST = ZoneInfo("Asia/Kolkata")

ANNOUNCEMENT_THEMES: dict[str, tuple[str, ...]] = {
    "earnings": ("result", "financial results", "earnings", "quarter"),
    "capital_action": ("dividend", "bonus", "split", "rights", "record date"),
    "management": ("resignation", "appointment", "director", "management", "kmp"),
    "deal_activity": ("acquisition", "merger", "amalgamation", "investment", "order", "contract"),
    "regulatory": ("sebi", "circular", "regulation", "lodr", "insider"),
    "investor_event": ("investor presentation", "analyst", "conference call", "transcript", "recording"),
}

THEME_WEIGHTS: dict[str, float] = {
    "earnings": 1.2,
    "capital_action": 1.3,
    "management": 1.1,
    "deal_activity": 1.5,
    "regulatory": 1.4,
    "investor_event": 0.8,
}


@dataclass(frozen=True)
class FeatureStoreWriteResult:
    analytics_path: Path
    signal_path: Path
    summary_write: LakeWriteResult
    market_write: LakeWriteResult
    symbol_write: LakeWriteResult


def load_default_sources() -> dict[str, Any]:
    """Load the latest available local research datasets without network I/O."""

    return {
        "announcements": load_latest_lake_records(Path("research/data/lake/normalized/corporate/announcements_raw")),
        "earnings_results": load_latest_lake_records(Path("research/data/lake/normalized/corporate/earnings_results")),
        "fii_derivatives": load_latest_lake_records(Path("research/data/lake/normalized/institutional/fii_derivatives")),
        "fii_dii": load_latest_lake_records(Path("research/data/lake/raw/alternative/fii_dii")),
        "brent": load_latest_lake_records(Path("research/data/lake/normalized/macro/brent_crude")),
        "credit_spreads": load_latest_lake_records(Path("research/data/lake/normalized/macro/credit_spreads")),
        "repo_rate": load_latest_lake_records(Path("research/data/lake/normalized/macro/rbi_repo_rate")),
        "inr_usd": load_latest_lake_records(Path("research/data/lake/normalized/macro/inr_usd")),
        "gsec_yields": load_latest_lake_records(Path("research/data/lake/normalized/macro/gsec_yields")),
        "gold": load_latest_lake_records(Path("research/data/lake/normalized/macro/gold")),
        "sentiment_summary": load_latest_json_payload(Path("research/data/lake/raw/features/sentiment_event_summary")),
    }


def load_latest_json_payload(root: Path) -> dict[str, Any]:
    if not root.exists():
        return {}
    files = [path for path in root.rglob("*.json") if path.is_file()]
    if not files:
        return {}
    latest = max(files, key=lambda path: path.stat().st_mtime_ns)
    try:
        payload = json.loads(latest.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def build_alpha_feature_store(sources: dict[str, Any], *, asof: date) -> dict[str, Any]:
    symbol_features = build_symbol_features(
        announcements=_records(sources.get("announcements")),
        earnings_results=_records(sources.get("earnings_results")),
        sentiment_summary=_mapping(sources.get("sentiment_summary")),
    )
    market_features = build_market_features(sources)
    cross_section = summarize_cross_section(symbol_features)
    source_rows = {
        "announcements": len(_records(sources.get("announcements"))),
        "earnings_results": len(_records(sources.get("earnings_results"))),
        "fii_derivatives": len(_records(sources.get("fii_derivatives"))),
        "fii_dii": len(_records(sources.get("fii_dii"))),
        "brent": len(_records(sources.get("brent"))),
        "credit_spreads": len(_records(sources.get("credit_spreads"))),
        "repo_rate": len(_records(sources.get("repo_rate"))),
        "inr_usd": len(_records(sources.get("inr_usd"))),
        "gsec_yields": len(_records(sources.get("gsec_yields"))),
        "gold": len(_records(sources.get("gold"))),
        "sentiment_summary": 1 if _mapping(sources.get("sentiment_summary")) else 0,
    }
    return {
        "asof_date": asof.isoformat(),
        "ts_ns": time.time_ns(),
        "coverage": {
            "source_rows": source_rows,
            "symbol_feature_rows": len(symbol_features),
            "sources_available": sorted(name for name, rows in source_rows.items() if rows > 0),
            "sources_missing": sorted(name for name, rows in source_rows.items() if rows == 0),
        },
        "market_features": market_features,
        "cross_section": cross_section,
        "symbol_features": symbol_features,
    }


def build_symbol_features(
    *,
    announcements: list[dict[str, Any]],
    earnings_results: list[dict[str, Any]],
    sentiment_summary: dict[str, Any],
) -> list[dict[str, Any]]:
    per_symbol: dict[str, dict[str, Any]] = {}
    latest_headlines: dict[str, str] = {}
    latest_dates: dict[str, str] = {}
    sentiment_mentions = {
        str(row.get("entity", "")).strip().upper(): int(_as_float(row.get("count")) or 0)
        for row in _records(sentiment_summary.get("top_entities"))
        if str(row.get("entity", "")).strip()
    }

    for row in announcements:
        symbol = _symbol(row)
        if not symbol:
            continue
        bucket = per_symbol.setdefault(symbol, _new_symbol_bucket(symbol))
        bucket["announcement_count"] += 1
        text = _row_text(row)
        for theme, tokens in ANNOUNCEMENT_THEMES.items():
            if any(token in text for token in tokens):
                bucket["theme_counts"][theme] += 1
        candidate_headline = _first_text(row, ("desc", "subject", "headline", "title"))
        if candidate_headline:
            latest_headlines[symbol] = candidate_headline[:240]
        observed = _first_text(row, ("sort_date", "an_dt", "dt", "filingDate"))
        if observed:
            latest_dates[symbol] = observed

    for row in earnings_results:
        symbol = _symbol(row)
        if not symbol:
            continue
        bucket = per_symbol.setdefault(symbol, _new_symbol_bucket(symbol))
        bucket["earnings_result_count"] += 1
        bucket["theme_counts"]["earnings"] += 1
        observed = _first_text(row, ("filingDate", "broadCastDate", "toDate"))
        if observed:
            latest_dates[symbol] = observed
        if not latest_headlines.get(symbol):
            company = _first_text(row, ("companyName",))
            latest_headlines[symbol] = f"{company or symbol} earnings result filed".strip()

    notable_by_symbol: Counter[str] = Counter()
    for event in _records(sentiment_summary.get("notable_events")):
        symbol = str(event.get("symbol", "")).strip().upper()
        if symbol:
            notable_by_symbol[symbol] += 1

    rows: list[dict[str, Any]] = []
    for symbol, bucket in per_symbol.items():
        theme_counts: Counter[str] = bucket["theme_counts"]
        weighted_theme_score = sum(THEME_WEIGHTS.get(theme, 1.0) * count for theme, count in theme_counts.items())
        event_score = (
            weighted_theme_score
            + 0.5 * bucket["announcement_count"]
            + 0.75 * bucket["earnings_result_count"]
            + 0.4 * sentiment_mentions.get(symbol, 0)
            + 0.6 * notable_by_symbol.get(symbol, 0)
        )
        rows.append(
            {
                "symbol": symbol,
                "event_score": round(event_score, 4),
                "announcement_count": bucket["announcement_count"],
                "earnings_result_count": bucket["earnings_result_count"],
                "sentiment_mentions": sentiment_mentions.get(symbol, 0),
                "notable_event_count": notable_by_symbol.get(symbol, 0),
                "theme_counts": dict(sorted(theme_counts.items())),
                "theme_score": round(weighted_theme_score, 4),
                "latest_event_at": latest_dates.get(symbol, ""),
                "latest_headline": latest_headlines.get(symbol, ""),
                "research_tags": _research_tags(theme_counts),
            }
        )
    rows.sort(key=lambda row: (-float(row["event_score"]), row["symbol"]))
    return rows


def build_market_features(sources: dict[str, Any]) -> dict[str, Any]:
    flow_rows = _records(sources.get("fii_dii"))
    derivatives_rows = _records(sources.get("fii_derivatives"))
    brent_rows = _records(sources.get("brent"))
    spread_rows = _records(sources.get("credit_spreads"))
    repo_rows = _records(sources.get("repo_rate"))
    inr_rows = _records(sources.get("inr_usd"))
    gsec_rows = _records(sources.get("gsec_yields"))
    gold_rows = _records(sources.get("gold"))
    sentiment_summary = _mapping(sources.get("sentiment_summary"))

    latest_flows = _latest_flow_snapshot(flow_rows)
    latest_derivatives = _latest_record(derivatives_rows, ("trade_date", "date"))
    latest_brent = _latest_record(brent_rows, ("observation_date", "date"))
    latest_spread = _latest_record(spread_rows, ("asof_date", "observation_date", "date"))
    latest_repo = _latest_record(repo_rows, ("asof_date", "date"))
    latest_inr = _latest_record(inr_rows, ("asof_date", "date"))
    latest_gsec = _latest_record(gsec_rows, ("asof_date", "date"))
    latest_gold = _latest_gold_snapshot(gold_rows)

    brent_change_5d_pct = _rolling_change_pct(brent_rows, ("observation_date", "date"), ("usd_per_barrel",), lookback=5)
    flow_bias = classify_flow_bias(
        fii_cash_net=_as_float(latest_flows.get("fii_cash_net")),
        dii_cash_net=_as_float(latest_flows.get("dii_cash_net")),
        fii_index_futures_net=_as_float(latest_derivatives.get("fii_index_futures_net")),
        fii_options_net=_as_float(latest_derivatives.get("fii_options_net")),
    )
    macro_bias = classify_macro_bias(
        brent_change_5d_pct=brent_change_5d_pct,
        credit_spread_bps=_as_float(latest_spread.get("spread_bps")),
        inr_usd=_first_number(latest_inr, ("usd_inr", "rate", "value")),
    )

    return {
        "flow_snapshot_date": latest_flows.get("date", ""),
        "fii_cash_net": _round_or_none(latest_flows.get("fii_cash_net")),
        "dii_cash_net": _round_or_none(latest_flows.get("dii_cash_net")),
        "fii_index_futures_net": _round_or_none(latest_derivatives.get("fii_index_futures_net")),
        "fii_options_net": _round_or_none(latest_derivatives.get("fii_options_net")),
        "fii_long_short_ratio": _round_or_none(latest_derivatives.get("fii_long_short_ratio"), 6),
        "flow_bias": flow_bias,
        "repo_rate_pct": _first_number(latest_repo, ("repo_rate_pct", "rate_pct", "repo_rate")),
        "inr_usd": _first_number(latest_inr, ("usd_inr", "rate", "value")),
        "gsec_yield_pct": _first_number(latest_gsec, ("yield_pct", "yield", "rate_pct")),
        "credit_spread_bps": _round_or_none(latest_spread.get("spread_bps")),
        "brent_usd_per_barrel": _round_or_none(latest_brent.get("usd_per_barrel")),
        "brent_change_5d_pct": brent_change_5d_pct,
        "gold_999_pm_rate_inr": latest_gold.get("gold_999_pm_rate_inr"),
        "macro_bias": macro_bias,
        "sentiment_theme_counts": _mapping(sentiment_summary.get("theme_counts")),
        "sentiment_source_counts": _mapping(sentiment_summary.get("source_counts")),
    }


def summarize_cross_section(symbol_features: list[dict[str, Any]]) -> dict[str, Any]:
    top_rows = symbol_features[:20]
    theme_totals: Counter[str] = Counter()
    for row in symbol_features:
        theme_totals.update(_mapping(row.get("theme_counts")))
    return {
        "ranked_symbols": [{"symbol": row["symbol"], "event_score": row["event_score"]} for row in top_rows],
        "theme_totals": dict(sorted(theme_totals.items())),
        "high_signal_symbol_count": sum(1 for row in symbol_features if float(row["event_score"]) >= 3.0),
    }


def write_feature_store(
    payload: dict[str, Any],
    *,
    lake: DataLakeWriter | None = None,
    analytics_root: Path = Path("research/data/analytics/research"),
    signal_path: Path = Path("intelligence/agents/signals/research_alpha_features.json"),
) -> FeatureStoreWriteResult:
    lake = lake or DataLakeWriter()
    date_key = str(payload.get("asof_date", "")).replace("-", "") or datetime.now(IST).strftime("%Y%m%d")
    analytics_path = analytics_root / f"alpha_feature_store_{date_key}.json"
    write_atomic_json(analytics_path, payload)
    write_atomic_json(signal_path, payload)
    summary_write = lake.write_json("features/alpha_feature_store", payload, name=f"snapshot_{date_key}")
    market_write = lake.write_parquet_or_jsonl(
        "features/alpha_market_daily",
        [{"asof_date": payload.get("asof_date", ""), **_mapping(payload.get("market_features"))}],
        name=f"snapshot_{date_key}",
    )
    symbol_write = lake.write_parquet_or_jsonl(
        "features/alpha_symbol_daily",
        [
            {"asof_date": payload.get("asof_date", ""), **row}
            for row in _records(payload.get("symbol_features"))
        ],
        name=f"snapshot_{date_key}",
    )
    return FeatureStoreWriteResult(analytics_path, signal_path, summary_write, market_write, symbol_write)


def classify_flow_bias(
    *,
    fii_cash_net: float | None,
    dii_cash_net: float | None,
    fii_index_futures_net: float | None,
    fii_options_net: float | None,
) -> str:
    score = 0
    for value in (fii_cash_net, dii_cash_net, fii_index_futures_net, fii_options_net):
        if value is None:
            continue
        score += 1 if value > 0 else -1 if value < 0 else 0
    if score >= 2:
        return "ACCUMULATION"
    if score <= -2:
        return "DISTRIBUTION"
    return "MIXED"


def classify_macro_bias(
    *,
    brent_change_5d_pct: float | None,
    credit_spread_bps: float | None,
    inr_usd: float | None,
) -> str:
    risk_flags = 0
    if brent_change_5d_pct is not None and brent_change_5d_pct >= 5.0:
        risk_flags += 1
    if credit_spread_bps is not None and credit_spread_bps >= 250.0:
        risk_flags += 1
    if inr_usd is not None and inr_usd >= 90.0:
        risk_flags += 1
    if risk_flags >= 2:
        return "RISK_OFF"
    if risk_flags == 1:
        return "WATCH"
    return "NEUTRAL"


def _latest_flow_snapshot(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latest_date = ""
    parsed: dict[str, float | str] = {}
    for row in rows:
        row_date = _first_text(row, ("date", "trade_date", "asof_date"))
        if row_date and (not latest_date or _sort_key(row_date) >= _sort_key(latest_date)):
            if row_date != latest_date:
                parsed = {"date": row_date}
                latest_date = row_date
        if row_date != latest_date:
            continue
        category = _first_text(row, ("category", "client_type")).upper()
        net_value = _first_number(row, ("netValue", "net_value", "value"))
        if "FII" in category:
            parsed["fii_cash_net"] = net_value
        elif "DII" in category:
            parsed["dii_cash_net"] = net_value
    return parsed


def _latest_gold_snapshot(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latest_rows = _records_by_latest_key(rows, ("asof_date", "date"))
    gold_999 = next((row for row in latest_rows if str(row.get("purity", "")).strip() == "999"), {})
    return {"gold_999_pm_rate_inr": _first_number(gold_999, ("pm_rate_per_10g_inr", "am_rate_per_10g_inr"))}


def _rolling_change_pct(
    rows: list[dict[str, Any]],
    date_keys: tuple[str, ...],
    value_keys: tuple[str, ...],
    *,
    lookback: int,
) -> float | None:
    points: list[tuple[str, float]] = []
    for row in rows:
        observed = _first_text(row, date_keys)
        value = _first_number(row, value_keys)
        if observed and value is not None:
            points.append((observed, value))
    if len(points) < 2:
        return None
    points.sort(key=lambda item: _sort_key(item[0]))
    current = points[-1][1]
    prior = points[max(0, len(points) - 1 - lookback)][1]
    if prior == 0:
        return None
    return round(((current - prior) / prior) * 100.0, 4)


def _latest_record(rows: list[dict[str, Any]], date_keys: tuple[str, ...]) -> dict[str, Any]:
    latest_rows = _records_by_latest_key(rows, date_keys)
    return latest_rows[-1] if latest_rows else {}


def _records_by_latest_key(rows: list[dict[str, Any]], date_keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if not rows:
        return []
    sorted_rows = sorted(
        (row for row in rows if _first_text(row, date_keys)),
        key=lambda row: _sort_key(_first_text(row, date_keys)),
    )
    if not sorted_rows:
        return []
    latest_key = _sort_key(_first_text(sorted_rows[-1], date_keys))
    return [row for row in sorted_rows if _sort_key(_first_text(row, date_keys)) == latest_key]


def _new_symbol_bucket(symbol: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "announcement_count": 0,
        "earnings_result_count": 0,
        "theme_counts": Counter(),
    }


def _research_tags(theme_counts: Counter[str]) -> list[str]:
    ordered = [theme for theme, count in theme_counts.most_common() if count > 0]
    if len(ordered) >= 3:
        return ordered[:3]
    return ordered


def _symbol(row: dict[str, Any]) -> str:
    return _first_text(row, ("symbol", "ticker", "scrip", "Security", "issuer")).upper()


def _row_text(row: dict[str, Any]) -> str:
    text = " ".join(
        _first_text(row, (key,))
        for key in ("desc", "attchmntText", "subject", "title", "headline", "summary", "companyName")
    )
    return text.lower()


def _first_text(row: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def _first_number(row: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        parsed = _as_float(row.get(key))
        if parsed is not None:
            return round(parsed, 6)
    return None


def _round_or_none(value: Any, digits: int = 4) -> float | None:
    parsed = _as_float(value)
    return round(parsed, digits) if parsed is not None else None


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).strip().replace(",", ""))
    except ValueError:
        return None


def _sort_key(value: str) -> str:
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%b-%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y%m%d%H%M%S")
        except ValueError:
            continue
    return text


def _records(value: Any) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def build_from_local_lake(*, asof: date | None = None) -> tuple[dict[str, Any], FeatureStoreWriteResult]:
    payload = build_alpha_feature_store(load_default_sources(), asof=asof or datetime.now(IST).date())
    return payload, write_feature_store(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the research-only alpha feature store from the local data lake.")
    parser.add_argument("--asof", help="Override as-of date in YYYY-MM-DD format.")
    args = parser.parse_args(argv)
    asof = datetime.strptime(args.asof, "%Y-%m-%d").date() if args.asof else None
    payload, writes = build_from_local_lake(asof=asof)
    print(
        json.dumps(
            {
                "status": "OK",
                "asof_date": payload["asof_date"],
                "symbol_rows": payload["coverage"]["symbol_feature_rows"],
                "analytics_path": str(writes.analytics_path),
                "signal_path": str(writes.signal_path),
                "lake_summary_path": str(writes.summary_write.path),
                "lake_market_path": str(writes.market_write.path),
                "lake_symbol_path": str(writes.symbol_write.path),
            },
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
