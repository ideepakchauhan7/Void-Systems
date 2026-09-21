#pragma once

#include "markets/strategies/stat_arb/StatArbTypes.hpp"
#include <deque>

namespace void_systems::stat_arb {

struct TradePrint {
    uint64_t timestamp_ns = 0;
    double price = 0.0;
    double qty = 0.0;
    double bid = 0.0;
    double ask = 0.0;
};

struct OrderFlowSnapshot {
    double ofi_l1 = 0.0;
    double ofi_weighted = 0.0;
    double delta_30s = 0.0;
    double delta_60s = 0.0;
    double delta_300s = 0.0;
    double cumulative_delta = 0.0;
    bool large_impact_trade = false;
    double absorption_score = 0.0;
};

class OrderFlowAnalyzer {
public:
    OrderFlowSnapshot update(const MarketSnapshot& book, const TradePrint* trade = nullptr);

private:
    static double weighted_ofi(const MarketSnapshot& book);
    static double signed_volume(const TradePrint& trade);
    double rolling_delta(uint64_t now, uint64_t window_ns) const;

    std::deque<TradePrint> trades_;
    double cumulative_delta_ = 0.0;
    double avg_trade_size_ = 1.0;
    int post_impact_trades_ = 0;
    double impact_direction_ = 0.0;
};

} // namespace void_systems::stat_arb
