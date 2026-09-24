#include "markets/strategies/stat_arb/execution/SlippageModel.hpp"
#include <gtest/gtest.h>

using namespace void_systems::stat_arb;

TEST(SlippageModel, EstimatesCostsAndTracksRealisedSlippage) {
    SlippageModel model(0.2);
    SlippageInput in{99.95, 100.05, 100.0, 500.0, 1'000'000.0, 50.0, 0.5};
    const double notional_slip = model.estimate_notional_slippage(in);
    EXPECT_GT(model.estimate_price_slippage(in), 0.0);
    EXPECT_GT(notional_slip, 0.0);
    EXPECT_GT(model.transaction_cost(100000.0, true, notional_slip).total(), 20.0);
    model.record_fill(100.0, 100.1, Side::Buy, 100.0);
    EXPECT_GT(model.average_abs_slippage(), 0.0);
}
