#include "markets/strategies/stat_arb/execution/PositionSizer.hpp"

namespace void_systems::stat_arb {

SizingResult PositionSizer::size(const SizingInput& input) const {
    SizingResult out;
    if (input.instrument_price <= 0.0 || input.lot_size <= 0 || cfg_.total_capital <= 0.0) {
        out.reason = "invalid_inputs";
        return out;
    }
    const double p = clamp(input.win_rate, 0.0, 1.0);
    const double q = 1.0 - p;
    const double avg_win = std::max(1e-9, input.avg_win);
    const double avg_loss = std::max(1e-9, input.avg_loss);
    const double b = avg_win / avg_loss;
    out.kelly_full = clamp((b * p - q) / b, 0.0, 1.0);
    out.kelly_used = out.kelly_full * clamp(cfg_.half_kelly_fraction, 0.0, 0.5) * std::max(0.0, input.signal_strength);
    out.vol_scale = clamp(safe_div(cfg_.target_vol_annual, std::max(1e-6, input.current_vol_annual), 1.0), 0.1, 2.0);
    const double strategy_cap = cfg_.total_capital * cfg_.max_single_strategy_pct - input.current_strategy_exposure;
    const double pair_cap = cfg_.total_capital * cfg_.max_single_pair_pct;
    const double gross_cap = cfg_.total_capital * cfg_.max_gross_leverage - input.current_gross_exposure;
    const double budget = std::max(0.0, std::min({strategy_cap, pair_cap, gross_cap}));
    const double target_notional = std::min(budget, cfg_.total_capital * out.kelly_used * out.vol_scale);
    const double lot_notional = input.instrument_price * static_cast<double>(input.lot_size);
    out.lots = static_cast<int>(std::floor(target_notional / std::max(1e-9, lot_notional)));
    out.notional = static_cast<double>(out.lots) * lot_notional;
    out.allowed = out.lots > 0;
    out.reason = out.allowed ? "half_kelly_sized" : "below_min_lot_after_limits";
    return out;
}

} // namespace void_systems::stat_arb
