#include "markets/strategies/stat_arb/basis_arb/FairValueCalculator.hpp"

namespace void_systems::stat_arb {

void FairValueCalculator::set_dividends(std::string underlying, std::vector<DividendEvent> dividends) {
    dividends_[std::move(underlying)] = std::move(dividends);
}

double FairValueCalculator::expected_dividends(const std::string& underlying, uint64_t expiry_ns) const {
    auto it = dividends_.find(underlying);
    if (it == dividends_.end()) return 0.0;
    double total = 0.0;
    for (const auto& d : it->second) {
        if (d.ex_date_ns > 0 && d.ex_date_ns <= expiry_ns) {
            total += d.amount * std::max(0.0, d.index_weight);
        }
    }
    return total;
}

double FairValueCalculator::days_to_expiry(uint64_t timestamp_ns, uint64_t expiry_ns) const {
    if (expiry_ns <= timestamp_ns) return 0.0;
    return static_cast<double>(expiry_ns - timestamp_ns) / 86'400'000'000'000.0;
}

BasisSignal FairValueCalculator::calculate(const std::string& underlying, double spot_price, double actual_futures_price,
                                           uint64_t expiry_ns, int lots, uint64_t timestamp_ns) const {
    BasisSignal s;
    s.timestamp_ns = timestamp_ns;
    s.actual_futures_price = actual_futures_price;
    s.days_to_expiry = static_cast<int>(std::ceil(days_to_expiry(timestamp_ns, expiry_ns)));
    s.cost_of_carry_rate = cfg_.risk_free_rate;
    if (spot_price <= 0.0 || actual_futures_price <= 0.0 || lots <= 0 || cfg_.lot_size <= 0) return s;

    const double dte = days_to_expiry(timestamp_ns, expiry_ns);
    const double fair_basis = spot_price * cfg_.risk_free_rate * dte / 365.0 - expected_dividends(underlying, expiry_ns);
    s.fair_futures_price = spot_price + fair_basis;
    s.basis_deviation = actual_futures_price - s.fair_futures_price;
    s.basis_deviation_pct = safe_div(s.basis_deviation, s.fair_futures_price) * 100.0;

    const double quantity = static_cast<double>(lots * cfg_.lot_size);
    const double fut_notional = actual_futures_price * quantity;
    const double spot_notional = spot_price * quantity;
    const double fut_slip = fut_notional * cfg_.slippage_estimate_bps / 10000.0;
    const double spot_slip = spot_notional * cfg_.slippage_estimate_bps / 10000.0;
    const double entry_cost = slippage_.transaction_cost(fut_notional, s.basis_deviation > 0.0, fut_slip).total() +
                              slippage_.transaction_cost(spot_notional, s.basis_deviation < 0.0, spot_slip).total();
    const double round_trip_cost = entry_cost * 2.0;
    s.min_edge_required = safe_div(round_trip_cost * cfg_.min_edge_multiplier, quantity);
    s.net_edge_available = std::fabs(s.basis_deviation) - s.min_edge_required;
    s.signal_active = s.net_edge_available > 0.0 && dte > 0.0;
    s.direction = !s.signal_active ? 0 : (s.basis_deviation < 0.0 ? 1 : -1);
    s.confidence = safe_div(std::fabs(s.basis_deviation), s.min_edge_required);
    return s;
}

} // namespace void_systems::stat_arb
