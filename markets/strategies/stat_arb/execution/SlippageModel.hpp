#pragma once

#include "markets/strategies/costs/india_transaction_costs.h"
#include "markets/strategies/stat_arb/StatArbTypes.hpp"
#include <deque>

namespace void_systems::stat_arb {

struct SlippageInput {
    double bid = 0.0;
    double ask = 0.0;
    double mid = 0.0;
    double order_qty = 0.0;
    double adv_30d_qty = 1.0;
    double latency_us = 50.0;
    double realized_vol_bps_per_sec = 0.5;
};

class SlippageModel {
public:
    explicit SlippageModel(double lambda = 0.2) : lambda_(lambda) {}

    double estimate_price_slippage(const SlippageInput& input) const;
    double estimate_notional_slippage(const SlippageInput& input) const;
    CostBreakdown transaction_cost(double notional, bool sell_side, double slippage_notional,
                                   costs::InstrumentClass instrument_class = costs::InstrumentClass::EquityIntraday) const;
    void record_fill(double expected_price, double actual_price, Side side, double signed_qty);

    double lambda() const { return lambda_; }
    double average_abs_slippage() const;

private:
    double lambda_ = 0.2;
    std::deque<double> actual_slippage_;
    static constexpr size_t kMaxSamples = 256;
};

} // namespace void_systems::stat_arb
