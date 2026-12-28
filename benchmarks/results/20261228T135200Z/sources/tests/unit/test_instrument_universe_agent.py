from agents.research.instrument_universe_agent import (
    INDEX_UNDERLYINGS,
    InstrumentCatalogSubAgent,
    PolicyClassificationSubAgent,
)
import json
from datetime import datetime
import pytest


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    """Frozen synthetic catalog: CI must not depend on today's contract expiry."""
    from agents.research import instrument_universe_agent as module
    fixed_now = module.IST.localize(datetime(2026, 9, 22, 10))
    monkeypatch.setattr(module, "now_ist", lambda: fixed_now)
    expiry = int(module.IST.localize(datetime(2026, 9, 29)).timestamp() * 1000)
    rows = [
        {"instrument_key": "NSE_FO|SIM_NIFTY", "symbol": "NIFTY FUT 29 SEP 2026", "type": "FUT", "segment": "NSE_FO", "expiry": expiry},
        {"instrument_key": "NSE_FO|SIM_RELIANCE", "symbol": "RELIANCE FUT 29 SEP 2026", "type": "FUT", "segment": "NSE_FO", "expiry": expiry},
        {"instrument_key": "NSE_EQ|SIM_ETF", "symbol": "NIFTYBEES", "type": "EQ", "segment": "NSE_EQ"},
        {"instrument_key": "MCX_FO|SIM_GOLD", "symbol": "GOLD FUT 29 SEP 2026", "type": "FUT", "segment": "MCX_FO", "expiry": expiry},
    ]
    path = tmp_path / "research/data/reference_data/instruments.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(rows))
    return InstrumentCatalogSubAgent(root=tmp_path).load()


def test_unavailable_model_is_fallback_not_success(monkeypatch):
    import asyncio
    from agents.research import instrument_universe_agent as module

    class UnavailableRouter:
        async def call(self, *args):
            return ""

    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setattr(module, "ModelRouter", UnavailableRouter)
    result = asyncio.run(module.HermesUniverseReviewSubAgent().review({
        "summary": {"approved_key_count": 8, "signal_key_count": 2},
        "data_quality": {"classification": "PARTIAL"},
    }))
    assert result["status"] == "FALLBACK"
    assert result["model_route"] == "deterministic"
    assert "8 approved keys" in result["summary"]
    assert "PARTIAL" in result["summary"]
    assert "Live activation remains disabled" in result["summary"]


@pytest.mark.parametrize("response", [
    "not JSON",
    '{"summary":"partial"}',
    '{"summary":{},"top_risks":[],"recommended_next_checks":[],"approval_note":"review only"}',
    '{"summary":"review","top_risks":"not a list","recommended_next_checks":[],"approval_note":"review only"}',
    '{"summary":"review","top_risks":[],"recommended_next_checks":[],"approval_note":""}',
])
def test_malformed_model_review_fails_closed(monkeypatch, response):
    import asyncio
    from agents.research import instrument_universe_agent as module

    class Router:
        async def call(self, *args):
            return response

    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setattr(module, "ModelRouter", Router)
    result = asyncio.run(module.HermesUniverseReviewSubAgent().review({}))
    assert result["status"] == "FALLBACK"
    assert result["model_route"] == "deterministic"
    assert "Live activation remains disabled" in result["summary"]


def test_valid_model_review_preserves_complete_json(monkeypatch):
    import asyncio
    from agents.research import instrument_universe_agent as module
    review = {"summary": "review " * 600, "top_risks": ["missing liquidity"],
              "recommended_next_checks": ["independent validation"], "approval_note": "review only"}

    class Router:
        async def call(self, *args):
            return json.dumps(review)

    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setattr(module, "ModelRouter", Router)
    result = asyncio.run(module.HermesUniverseReviewSubAgent().review({}))
    assert result["status"] == "REVIEWED"
    assert json.loads(result["summary"]) == review


def test_instrument_universe_policy_generates_approved_and_signal_lists(catalog):
    universe = PolicyClassificationSubAgent(catalog).build()

    assert universe["summary"]["instrument_master_count"] > 0
    assert universe["summary"]["approved_key_count"] > 0
    assert universe["summary"]["signal_key_count"] > 0
    assert universe["approved_trading_universe"]["index_futures"]
    assert universe["approved_trading_universe"]["large_cap_stock_futures"]


def test_index_options_are_dynamic_atm_rules_not_static_deep_otm_approval(catalog):
    universe = PolicyClassificationSubAgent(catalog).build()
    rules = universe["approved_trading_universe"]["index_options_dynamic_rules"]

    assert {rule["underlying"] for rule in rules} == set(INDEX_UNDERLYINGS)
    for rule in rules:
        assert rule["approval_status"] == "DYNAMIC_RULE"
        assert "deep_otm_gt_3_strikes" in rule["blocks"]
        assert rule["trade_allowed_today"] is False
