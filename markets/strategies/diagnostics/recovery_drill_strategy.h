// ============================================================================
// File: strategies/diagnostics/recovery_drill_strategy.h
// Purpose: Generate a known state for the restart-recovery drill (MFT-065).
//
// This strategy listens for a "drill-trigger" message (delivered as a book
// update for the symbol "DRILL_TRIGGER"). Upon trigger, it emits:
//   1. A limit order that rests (to test open-order recovery).
//   2. A marketable order that fills (to test position recovery).
// ============================================================================

#ifndef EVENT_STREET_STRATEGIES_DIAGNOSTICS_RECOVERY_DRILL_STRATEGY_H
#define EVENT_STREET_STRATEGIES_DIAGNOSTICS_RECOVERY_DRILL_STRATEGY_H

#include "markets/strategies/base/strategy.h"
#include <string>
#include <vector>

namespace hft::prod {

class RecoveryDrillStrategy final : public IStrategy {
public:
    static constexpr const char* kTriggerSymbol = "DRILL_TRIGGER";
    static constexpr const char* kOrderTag = "recovery_drill";

    explicit RecoveryDrillStrategy(ProdConfig cfg) : cfg_(std::move(cfg)) {}

    void update_config(ProdConfig cfg) override { cfg_ = std::move(cfg); }

    void on_session_phase(IndiaMarketPhase) override {}

    void on_book(const std::string& symbol, const L2OrderBook& book,
                 const PositionPnL& pnl, std::vector<OrderIntent>& out_intents) override {
        // (1) Trigger only on the specific drill symbol.
        if (symbol != kTriggerSymbol) return;

        // (2) Trigger only once per session.
        if (triggered_) return;

        const PriceTicks bid = book.best_bid().price;
        const PriceTicks ask = book.best_ask().price;

        // We need valid prices to create orders.
        if (bid <= 0 || ask <= 0) return;

        triggered_ = true;

        // (3) Emit a resting limit order (Buy far below bid).
        // This will remain open in the OMS.
        out_intents.push_back(OrderIntent(
            symbol, Side::Buy, OrderType::Limit,
            /*qty=*/1, bid - 100, kOrderTag));

        // (4) Emit a marketable limit order (Buy far above ask).
        // This will be filled immediately by the PaperExecutionGateway.
        out_intents.push_back(OrderIntent(
            symbol, Side::Buy, OrderType::Limit,
            /*qty=*/1, ask + 100, kOrderTag));
    }

private:
    ProdConfig cfg_;
    bool triggered_ = false;
};

} // namespace hft::prod

#endif // EVENT_STREET_STRATEGIES_DIAGNOSTICS_RECOVERY_DRILL_STRATEGY_H
