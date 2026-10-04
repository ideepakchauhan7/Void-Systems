"""Python-side mirror of markets/strategies/base/strategy_factory.h's constructibility
rule -- MFT-079. The C++ factory is the single source of truth for what can
actually trade; this module lets Python agents and dashboards ask the same
question without re-implementing the string comparisons and getting them out
of sync.

strategy_factory.h::make_strategy() returns ObserveOnlyStrategy for every
name except the non-trading sentinels and, in paper mode only, the
three diagnostics. Every alpha strategy an agent below might reference
by name (market_making, cash_futures_arb, momentum, stat_arb, pairs,
basis_arb, intraday_mr, options_theta, etf_arb, ...) is therefore NOT
constructible today, regardless of what an agent's own signal computation
concludes. Keep this file's two sets exactly in sync with
is_non_trading_strategy()/is_diagnostic_strategy() in
markets/strategies/base/strategy_factory.h if that file ever changes.
tests/unit/test_mft_phase3.py checks the two sets against that header.
"""

from __future__ import annotations

# Mirrors strategy_factory.h::is_non_trading_strategy(). Emits no order
# intents under any market condition and is always constructible.
NON_TRADING_STRATEGIES = frozenset({"observe_only", "no_strategy", "none", "disabled"})

# Mirrors strategy_factory.h::is_diagnostic_strategy(). Constructible only
# when the engine is running in paper mode; a live config naming one of
# these falls through to ObserveOnlyStrategy. None is alpha evidence.
DIAGNOSTIC_STRATEGIES = frozenset({"paper_smoke", "recovery_drill", "basket_replay"})


def is_constructible(name: str, paper_trade: bool = False) -> bool:
    """True only for a strategy name this build can actually run.

    Mirrors strategy_factory.h::is_supported_strategy(name, paper_trade).
    Every research/alpha strategy name (market_making, cash_futures_arb,
    momentum, stat_arb, pairs, basis_arb, intraday_mr, options_theta,
    etf_arb, and anything else not in the two sets above) returns False --
    the HFT-era strategy library was removed in the mid-frequency rebase and
    nothing has been re-registered in the factory since.
    """
    if name in NON_TRADING_STRATEGIES:
        return True
    return paper_trade and name in DIAGNOSTIC_STRATEGIES
