from __future__ import annotations

import json
from pathlib import Path

from data.research.universe_manager import UniverseManager
from data.research.coverage import build_coverage_report
from data.research.source_registry import REQUIRED_DATASETS


def write_instruments(path: Path) -> None:
    payload = {
        "ts_ns": 1,
        "instruments": [
            {
                "exchange": "NSE",
                "instrument_key": "NSE_EQ|INE002A01018",
                "symbol": "RELIANCE",
                "segment": "NSE_EQ",
                "type": "EQ",
                "lot_size": 1,
                "tick_size": 0.05,
                "expiry": "",
                "strike": 0,
            },
            {
                "exchange": "NSE",
                "instrument_key": "NSE_FO|NIFTYCE",
                "symbol": "NIFTY 25000 CE 26 MAY 26",
                "segment": "NSE_FO",
                "type": "CE",
                "lot_size": 65,
                "tick_size": 0.05,
                "expiry": "1779820199000",
                "strike": 25000,
            },
            {
                "exchange": "NSE",
                "instrument_key": "NSE_FO|NIFTYPE",
                "symbol": "NIFTY 25000 PE 26 MAY 26",
                "segment": "NSE_FO",
                "type": "PE",
                "lot_size": 65,
                "tick_size": 0.05,
                "expiry": "1779820199000",
                "strike": 25000,
            },
            {
                "exchange": "MCX",
                "instrument_key": "MCX_FO|GOLD",
                "symbol": "GOLD 156800 CE 29 MAR 27",
                "segment": "MCX_FO",
                "type": "CE",
                "lot_size": 1,
                "tick_size": 0.5,
                "expiry": "1806344999000",
                "strike": 156800,
            },
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_universe_manager_classifies_full_market_segments(tmp_path: Path) -> None:
    instruments = tmp_path / "instruments.json"
    write_instruments(instruments)
    manager = UniverseManager(instruments, tmp_path / "universe", tmp_path / "lake", tmp_path / "signals")
    result = manager.build(max_tier_a=10, max_tier_b=10, per_category_limit=10)
    report = json.loads(result.report_path.read_text(encoding="utf-8"))
    assert report["total_instruments"] == 4
    assert report["category_counts"]["nse_cash"] == 1
    assert report["category_counts"]["index_options"] == 2
    assert report["category_counts"]["commodity_derivatives"] == 1
    assert result.sqlite_path.exists()
    assert result.signal_path.exists()
    assert report["option_chain_summary"]["chains"] >= 1


def test_data_requirement_registry_covers_all_research_domains(tmp_path: Path) -> None:
    categories = {item.category for item in REQUIRED_DATASETS}
    assert {"institutional_flow", "corporate_events", "macro_economic", "sentiment_news"} <= categories
    report = build_coverage_report(
        catalog_db=tmp_path / "missing.sqlite",
        out_path=tmp_path / "coverage.json",
        signal_path=tmp_path / "signals" / "research_data_coverage.json",
        registry_path=tmp_path / "data_requirements_registry.json",
    )
    assert report["dataset_count"] == len(REQUIRED_DATASETS)
    assert report["category_counts"]["institutional_flow"] >= 10
    assert (tmp_path / "coverage.json").exists()
