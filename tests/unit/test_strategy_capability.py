from __future__ import annotations

from agents.shared.strategy_capability import is_constructible


def test_non_trading_sentinels_are_always_constructible() -> None:
    for name in ("observe_only", "no_strategy", "none", "disabled"):
        assert is_constructible(name) is True
        assert is_constructible(name, paper_trade=False) is True
        assert is_constructible(name, paper_trade=True) is True


def test_paper_smoke_is_constructible_only_in_paper_mode() -> None:
    assert is_constructible("paper_smoke", paper_trade=True) is True
    assert is_constructible("paper_smoke", paper_trade=False) is False
    assert is_constructible("paper_smoke") is False


def test_every_alpha_strategy_name_referenced_by_layer6_agents_is_not_constructible() -> None:
    # MFT-079: these are exactly the names the ~11 agents.layer6_strategy
    # agents reference. None of them exist in strategy_factory.h -- the
    # HFT-era strategy library was removed in the mid-frequency rebase and
    # nothing has been re-registered since. This test pins that fact so an
    # agent silently claiming one of these is live would be caught here
    # rather than only on a dashboard someone happens to be looking at.
    alpha_names = (
        "market_making",
        "cash_futures_arb",
        "momentum",
        "stat_arb",
        "pairs",
        "basis_arb",
        "intraday_mr",
        "options_theta",
        "etf_arb",
    )
    for name in alpha_names:
        assert is_constructible(name) is False
        assert is_constructible(name, paper_trade=True) is False


def test_unknown_name_is_not_constructible() -> None:
    assert is_constructible("some_typo_or_future_strategy") is False
    assert is_constructible("") is False
