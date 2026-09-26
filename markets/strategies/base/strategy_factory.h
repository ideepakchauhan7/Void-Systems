// ============================================================================
// File: strategies/base/strategy_factory.h
// Purpose: Strategy factory for paper, backtest, and optimizer execution.
//
// The HFT-era strategy library (market making, OBI momentum, index/cash-futures
// arbitrage, ETF arb, pairs, intraday MR) was removed when the firm was rebased
// as a mid-frequency desk: without DMA the binding constraints are a ~45 ms
// broker round trip and a 10 orders/sec cap, and every one of those strategies
// needed microsecond-to-millisecond execution to be profitable.
//
// This factory is deliberately fail-safe: an unrecognised name yields a
// non-trading strategy rather than an error. New ALPHA strategies must be
// registered here explicitly, and none may be registered until it clears the
// research gates in CLAUDE.md.
//
// Three DIAGNOSTIC strategies are registered: `recovery_drill` (MFT-065),
// `basket_replay` (MFT-143, a recorded MFT-022 exception) and `paper_smoke`. It is not an alpha, it
// makes no claim to profitability, and it is constructible only when the config
// is in paper mode -- a live config naming it falls through to observe-only. It
// exists because the order path had never been exercised by anything that emits
// an intent, which left the engine's requote/amend and quote-cooldown logic
// live and untested.
// ============================================================================

#ifndef EVENT_STREET_STRATEGIES_BASE_STRATEGY_FACTORY_H
#define EVENT_STREET_STRATEGIES_BASE_STRATEGY_FACTORY_H

#include "markets/strategies/base/strategy.h"
#include "markets/strategies/diagnostics/basket_replay_strategy.h"
#include "markets/strategies/diagnostics/paper_smoke_strategy.h"
#include "markets/strategies/diagnostics/recovery_drill_strategy.h"

#include <memory>
#include <string_view>

namespace hft::prod {

// Emits no order intents under any market condition. This is the only strategy
// the engine can currently construct.
class ObserveOnlyStrategy final : public IStrategy {
public:
    void on_book(const std::string&, const L2OrderBook&,
                 const PositionPnL&, std::vector<OrderIntent>&) override {}
};

// Names that emit no intents under any condition.
inline bool is_non_trading_strategy(std::string_view name) noexcept {
    return name == "observe_only" || name == "no_strategy" ||
           name == "none" || name == "disabled";
}

// `paper_smoke` exercises the order path end to end and is NOT an alpha. It is
// supported only when the config is in paper mode, so a live config naming it
// is unsupported and falls through to observe-only below.
inline bool is_diagnostic_strategy(std::string_view name) noexcept {
    return name == "paper_smoke" || name == "recovery_drill" || name == "basket_replay";
}

// True only for names this build can actually run. Callers use this to surface a
// loud warning rather than let a stale config silently run observe-only forever.
inline bool is_supported_strategy(std::string_view name, bool paper_trade) noexcept {
    if (is_non_trading_strategy(name)) return true;
    return paper_trade && is_diagnostic_strategy(name);
}

// Retained for callers that have no config to hand. A diagnostic strategy is
// never supported without one, because supportedness depends on paper mode.
inline bool is_supported_strategy(std::string_view name) noexcept {
    return is_supported_strategy(name, /*paper_trade=*/false);
}

// Fail-safe by construction: an unrecognised name -- or a diagnostic name in a
// LIVE config -- yields ObserveOnlyStrategy rather than an error, so a stale or
// hostile config can never make this build trade something it does not know.
inline std::unique_ptr<IStrategy> make_strategy(std::string_view name, const ProdConfig& cfg) {
    if (cfg.paper_trade) {
        if (name == "paper_smoke") return std::make_unique<PaperSmokeStrategy>(cfg);
        if (name == "recovery_drill") return std::make_unique<RecoveryDrillStrategy>(cfg);
        // MFT-143: paper-only replay of a frozen basket file, a recorded MFT-022
        // exception (MFT-141). Not a strategy name; never in strategy_registry.
        if (name == "basket_replay") return std::make_unique<BasketReplayStrategy>(cfg);
    }
    return std::make_unique<ObserveOnlyStrategy>();
}

inline std::unique_ptr<IStrategy> make_strategy(const ProdConfig& cfg) {
    return make_strategy(cfg.active_strategy, cfg);
}

} // namespace hft::prod

#endif // EVENT_STREET_STRATEGIES_BASE_STRATEGY_FACTORY_H
