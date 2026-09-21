#pragma once

#include "markets/strategies/stat_arb/StatArbTypes.hpp"

namespace void_systems::stat_arb {

struct SizingConfig {
    double total_capital = 1'000'000.0;
    double half_kelly_fraction = 0.5;
    double max_single_strategy_pct = 0.40;
    double max_single_pair_pct = 0.15;
    double max_gross_leverage = 5.0;
    double target_vol_annual = 0.15;
};

struct SizingInput {
    double win_rate = 0.55;
    double avg_win = 1.0;
    double avg_loss = 1.0;
    double signal_strength = 1.0;
    double instrument_price = 1.0;
    int lot_size = 1;
    double current_vol_annual = 0.15;
    double current_strategy_exposure = 0.0;
    double current_gross_exposure = 0.0;
};

struct SizingResult {
    int lots = 0;
    double notional = 0.0;
    double kelly_full = 0.0;
    double kelly_used = 0.0;
    double vol_scale = 1.0;
    bool allowed = false;
    std::string reason;
};

class PositionSizer {
public:
    explicit PositionSizer(SizingConfig cfg = {}) : cfg_(cfg) {}
    SizingResult size(const SizingInput& input) const;

private:
    SizingConfig cfg_;
};

} // namespace void_systems::stat_arb
