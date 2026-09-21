#pragma once

#include "markets/strategies/stat_arb/StatArbTypes.hpp"
#include "markets/strategies/stat_arb/execution/SlippageModel.hpp"
#include <map>

namespace void_systems::stat_arb {

struct DividendEvent {
    uint64_t ex_date_ns = 0;
    double amount = 0.0;
    double index_weight = 0.0;
};

struct FairValueConfig {
    double risk_free_rate = 0.068;
    double min_edge_multiplier = 1.5;
    double slippage_estimate_bps = 0.5;
    int lot_size = 50;
};

class FairValueCalculator {
public:
    explicit FairValueCalculator(FairValueConfig cfg = {}) : cfg_(cfg) {}
    void set_dividends(std::string underlying, std::vector<DividendEvent> dividends);
    double expected_dividends(const std::string& underlying, uint64_t expiry_ns) const;
    double days_to_expiry(uint64_t timestamp_ns, uint64_t expiry_ns) const;
    BasisSignal calculate(const std::string& underlying, double spot_price, double actual_futures_price,
                          uint64_t expiry_ns, int lots, uint64_t timestamp_ns = now_ns()) const;

private:
    FairValueConfig cfg_;
    SlippageModel slippage_;
    std::map<std::string, std::vector<DividendEvent>> dividends_;
};

} // namespace void_systems::stat_arb
