from __future__ import annotations

from datetime import date
from pathlib import Path

from data.research.data_lake import DataLakeWriter
from data.research.feature_store import (
    build_alpha_feature_store,
    build_market_features,
    build_symbol_features,
    classify_flow_bias,
    classify_macro_bias,
    write_feature_store,
)


def test_build_symbol_features_ranks_eventful_symbols() -> None:
    rows = build_symbol_features(
        announcements=[
            {"symbol": "ABC", "desc": "Dividend", "attchmntText": "ABC declared dividend and investor presentation", "sort_date": "2026-05-13 10:00:00"},
            {"symbol": "XYZ", "desc": "General Update", "attchmntText": "Routine communication", "sort_date": "2026-05-13 11:00:00"},
        ],
        earnings_results=[
            {"symbol": "ABC", "companyName": "ABC Limited", "filingDate": "13-May-2026 12:00"},
        ],
        sentiment_summary={
            "top_entities": [{"entity": "ABC", "count": 3}],
            "notable_events": [{"symbol": "ABC", "headline": "Dividend"}],
        },
    )
    assert rows[0]["symbol"] == "ABC"
    assert rows[0]["announcement_count"] == 1
    assert rows[0]["earnings_result_count"] == 1
    assert rows[0]["theme_counts"]["capital_action"] == 1
    assert rows[0]["theme_counts"]["earnings"] == 1
    assert rows[0]["sentiment_mentions"] == 3
    assert rows[0]["notable_event_count"] == 1
    assert rows[0]["event_score"] > rows[1]["event_score"]


def test_build_market_features_joins_flows_and_macro() -> None:
    features = build_market_features(
        {
            "fii_dii": [
                {"category": "FII/FPI", "date": "11-May-2026", "netValue": "-8437.56"},
                {"category": "DII", "date": "11-May-2026", "netValue": "5939.65"},
            ],
            "fii_derivatives": [
                {
                    "trade_date": "2026-05-12",
                    "fii_index_futures_net": -192572.0,
                    "fii_options_net": 131768.0,
                    "fii_long_short_ratio": 1.15162025,
                }
            ],
            "brent": [
                {"observation_date": "2026-05-01", "usd_per_barrel": 100.0},
                {"observation_date": "2026-05-06", "usd_per_barrel": 108.0},
                {"observation_date": "2026-05-13", "usd_per_barrel": 112.0},
            ],
            "credit_spreads": [{"asof_date": "2026-05-13", "spread_bps": 180.0}],
            "repo_rate": [{"asof_date": "2026-05-13", "repo_rate_pct": 5.5}],
            "inr_usd": [{"asof_date": "2026-05-13", "usd_inr": 84.1}],
            "gsec_yields": [{"asof_date": "2026-05-13", "yield_pct": 6.9}],
            "gold": [{"asof_date": "2026-05-13", "purity": "999", "pm_rate_per_10g_inr": 151632}],
            "sentiment_summary": {"theme_counts": {"earnings": 4}, "source_counts": {"nse_filings": 5}},
        }
    )
    assert features["fii_cash_net"] == -8437.56
    assert features["dii_cash_net"] == 5939.65
    assert features["fii_index_futures_net"] == -192572.0
    assert features["brent_change_5d_pct"] == 12.0
    assert features["gold_999_pm_rate_inr"] == 151632.0
    assert features["repo_rate_pct"] == 5.5
    assert features["flow_bias"] == "MIXED"
    assert features["macro_bias"] == "WATCH"


def test_feature_store_writes_artifacts(tmp_path: Path) -> None:
    payload = build_alpha_feature_store(
        {
            "announcements": [{"symbol": "ABC", "desc": "Dividend", "attchmntText": "Dividend declared"}],
            "earnings_results": [],
            "fii_derivatives": [],
            "fii_dii": [],
            "brent": [],
            "credit_spreads": [],
            "repo_rate": [],
            "inr_usd": [],
            "gsec_yields": [],
            "gold": [],
            "sentiment_summary": {},
        },
        asof=date(2026, 5, 13),
    )
    writes = write_feature_store(
        payload,
        lake=DataLakeWriter(tmp_path / "lake"),
        analytics_root=tmp_path / "analytics",
        signal_path=tmp_path / "signals" / "research_alpha_features.json",
    )
    assert writes.analytics_path.exists()
    assert writes.signal_path.exists()
    assert writes.summary_write.rows == 1
    assert writes.market_write.rows == 1
    assert writes.symbol_write.rows == 1


def test_bias_classifiers_are_stable() -> None:
    assert classify_flow_bias(fii_cash_net=10, dii_cash_net=5, fii_index_futures_net=3, fii_options_net=None) == "ACCUMULATION"
    assert classify_flow_bias(fii_cash_net=-10, dii_cash_net=-5, fii_index_futures_net=None, fii_options_net=-2) == "DISTRIBUTION"
    assert classify_macro_bias(brent_change_5d_pct=6.0, credit_spread_bps=260.0, inr_usd=84.0) == "RISK_OFF"
    assert classify_macro_bias(brent_change_5d_pct=None, credit_spread_bps=120.0, inr_usd=84.0) == "NEUTRAL"
