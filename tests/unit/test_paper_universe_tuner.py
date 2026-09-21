from agents.research.paper_universe_tuner import build_scope


def test_paper_universe_prefers_approved_trading_universe():
    scope = build_scope(32, 1, 250.0, source="approved", include_currency=False)

    assert scope["instrument_count"] > 0
    assert scope["policy"]["source_mode"] == "approved_trading_universe"
    assert scope["by_segment"].get("NSE_FO", 0) > 0
    assert scope["policy"]["no_live_execution_change"] is True
    assert scope["instrument_keys"] == list(dict.fromkeys(scope["instrument_keys"]))


def test_paper_universe_carries_option_rules_for_dynamic_atm_selection():
    scope = build_scope(32, 1, 250.0, source="approved", include_currency=False)

    assert scope["option_rules"]
    assert all(rule["approval_status"] == "DYNAMIC_RULE" for rule in scope["option_rules"])
