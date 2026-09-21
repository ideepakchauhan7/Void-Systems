#include "markets/strategies/stat_arb/execution/SlippageModel.hpp"
#include <iostream>

using namespace void_systems::stat_arb;

int main() {
    SlippageModel model(0.2);
    SlippageInput in{99.95, 100.05, 100.0, 500.0, 1'000'000.0, 50.0, 0.5};
    const double price_slip = model.estimate_price_slippage(in);
    const double notional_slip = model.estimate_notional_slippage(in);
    if (price_slip <= 0.0) return 1;
    if (notional_slip <= 0.0) return 2;
    const auto cost = model.transaction_cost(100000.0, true, notional_slip);
    if (cost.total() <= 20.0) return 3;
    model.record_fill(100.0, 100.1, Side::Buy, 100.0);
    if (model.average_abs_slippage() <= 0.0) return 4;
    std::cout << "test_slippage_model passed\n";
    return 0;
}
