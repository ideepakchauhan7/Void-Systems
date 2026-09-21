from agents.research.instrument_universe_agent import (
    INDEX_UNDERLYINGS,
    InstrumentCatalogSubAgent,
    PolicyClassificationSubAgent,
)


def test_instrument_universe_policy_generates_approved_and_signal_lists():
    catalog = InstrumentCatalogSubAgent().load()
    universe = PolicyClassificationSubAgent(catalog).build()

    assert universe["summary"]["instrument_master_count"] > 0
    assert universe["summary"]["approved_key_count"] > 0
    assert universe["summary"]["signal_key_count"] > 0
    assert universe["approved_trading_universe"]["index_futures"]
    assert universe["approved_trading_universe"]["large_cap_stock_futures"]


def test_index_options_are_dynamic_atm_rules_not_static_deep_otm_approval():
    catalog = InstrumentCatalogSubAgent().load()
    universe = PolicyClassificationSubAgent(catalog).build()
    rules = universe["approved_trading_universe"]["index_options_dynamic_rules"]

    assert {rule["underlying"] for rule in rules} == set(INDEX_UNDERLYINGS)
    for rule in rules:
        assert rule["approval_status"] == "DYNAMIC_RULE"
        assert "deep_otm_gt_3_strikes" in rule["blocks"]
        assert rule["trade_allowed_today"] is False
