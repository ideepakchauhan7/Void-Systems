#include "markets/strategies/stat_arb/execution/SlippageModel.hpp"

namespace void_systems::stat_arb {

double SlippageModel::estimate_price_slippage(const SlippageInput& input) const {
    const double mid = input.mid > 0.0 ? input.mid : (input.bid + input.ask) * 0.5;
    const double half_spread = input.ask > input.bid && input.bid > 0.0 ? (input.ask - input.bid) * 0.5 : 0.0;
    const double adv = std::max(1.0, input.adv_30d_qty);
    const double participation = std::max(0.0, input.order_qty) / adv;
    const double impact_bps = lambda_ * std::pow(participation, 0.6);
    const double impact = mid * impact_bps / 10000.0;
    const double timing = mid * input.realized_vol_bps_per_sec / 10000.0 * std::max(0.0, input.latency_us) / 1'000'000.0;
    return std::max(0.0, half_spread + impact + timing);
}

double SlippageModel::estimate_notional_slippage(const SlippageInput& input) const {
    return estimate_price_slippage(input) * std::max(0.0, input.order_qty);
}

CostBreakdown SlippageModel::transaction_cost(double notional, bool sell_side, double slippage_notional,
                                             costs::InstrumentClass instrument_class) const {
    // Delegates to the canonical schedule in strategies/costs/india_transaction_costs.h.
    // This previously charged STT at a flat 0.0001 (1 bp) regardless of instrument,
    // against a true 2.5 bps for equity intraday and 15 bps on options premium --
    // understating cost by enough to make sub-threshold strategies look viable.
    const auto c = costs::one_side(notional, sell_side, instrument_class, slippage_notional);
    CostBreakdown out;
    out.brokerage = c.brokerage;
    out.stt = c.stt;
    out.exchange = c.exchange;
    out.gst = c.gst;
    out.sebi = c.sebi;
    out.stamp_duty = c.stamp_duty;
    out.slippage = c.slippage;
    out.dp = c.dp;
    return out;
}

void SlippageModel::record_fill(double expected_price, double actual_price, Side side, double signed_qty) {
    if (!finite(expected_price) || !finite(actual_price) || expected_price <= 0.0 || actual_price <= 0.0) return;
    const double direction = side == Side::Buy ? 1.0 : -1.0;
    const double realized = (actual_price - expected_price) * direction;
    actual_slippage_.push_back(std::fabs(realized));
    while (actual_slippage_.size() > kMaxSamples) actual_slippage_.pop_front();
    if (std::fabs(signed_qty) > 0.0) {
        const double response = std::fabs(realized / expected_price) * 10000.0;
        lambda_ = 0.98 * lambda_ + 0.02 * clamp(response, 0.01, 5.0);
    }
}

double SlippageModel::average_abs_slippage() const {
    if (actual_slippage_.empty()) return 0.0;
    return std::accumulate(actual_slippage_.begin(), actual_slippage_.end(), 0.0) /
           static_cast<double>(actual_slippage_.size());
}

} // namespace void_systems::stat_arb
