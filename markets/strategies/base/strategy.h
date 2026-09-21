// ============================================================================
// File: strategies/base/strategy.h
// Purpose: Abstract strategy interface for converting book state into order intents.
// ============================================================================

#ifndef EVENT_STREET_STRATEGIES_BASE_STRATEGY_H
#define EVENT_STREET_STRATEGIES_BASE_STRATEGY_H

#include "apps/trading-core/orderbook/l2_book.h"
#include "apps/trading-core/oms/order_manager.h"
#include "apps/trading-core/pnl/pnl_engine.h"
#include "markets/connectivity/session/session_manager.h"
#include <string>
#include <vector>

namespace hft::prod {

class IStrategy {
public:
    virtual ~IStrategy() = default;
    virtual void update_config(ProdConfig) {}
    virtual void on_session_phase(IndiaMarketPhase) {}
    virtual void on_book(const std::string& symbol, const L2OrderBook& book,
                         const PositionPnL& pnl, std::vector<OrderIntent>& out_intents) = 0;
};

} // namespace hft::prod

#endif // EVENT_STREET_STRATEGIES_BASE_STRATEGY_H
