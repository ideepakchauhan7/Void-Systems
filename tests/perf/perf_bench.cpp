#include "apps/trading-core/engine/trading_system.h"

#include <iostream>

using namespace hft::prod;

static std::array<Level, kBookDepth> bench_bids() {
    return {{{rupees_to_paise(100.00), 1000},
             {rupees_to_paise(99.95), 900},
             {rupees_to_paise(99.90), 800},
             {rupees_to_paise(99.85), 700},
             {rupees_to_paise(99.80), 600}}};
}

static std::array<Level, kBookDepth> bench_asks() {
    return {{{rupees_to_paise(100.10), 1000},
             {rupees_to_paise(100.15), 900},
             {rupees_to_paise(100.20), 800},
             {rupees_to_paise(100.25), 700},
             {rupees_to_paise(100.30), 600}}};
}

int main() {
    constexpr int iterations = 100000;

    SpscQueue<int, 1024> queue;
    int out = 0;
    const int64_t q0 = now_ns();
    for (int i = 0; i < iterations; ++i) {
        queue.push(i);
        queue.pop(out);
    }
    const int64_t q1 = now_ns();

    L2OrderBook book("SIM_PERF");
    book.apply_snapshot(1, bench_bids(), bench_asks(), 0);
    const int64_t b0 = now_ns();
    for (int i = 0; i < iterations; ++i) {
        book.apply_update(static_cast<uint64_t>(i + 2), Side::Buy, rupees_to_paise(99.95), 1000 + i % 100);
    }
    const int64_t b1 = now_ns();

    ProdConfig cfg;
    OrderManager oms;
    PositionPnL pnl;
    RiskGate risk(cfg);
    OrderIntent intent("SIM_PERF", Side::Buy, OrderType::Limit, cfg.order_qty, book.best_ask().price, "perf");
    const int64_t r0 = now_ns();
    for (int i = 0; i < iterations; ++i) {
        risk.check(intent, book, oms, pnl);
    }
    const int64_t r1 = now_ns();

    UpstoxOrderGatewayOptions options;
    options.product = "I";
    OrderIntent upstox_intent("NSE_EQ|INE002A01018", Side::Buy, OrderType::Limit, 1,
                              rupees_to_paise(100.05), "perf");
    const int64_t p0 = now_ns();
    for (int i = 0; i < iterations; ++i) {
        const auto payload = UpstoxOrderGateway::build_place_order_payload_string(
            upstox_intent, options, rupees_to_paise(100.05 + static_cast<double>(i % 10) * 0.05), "perf");
        (void)payload;
    }
    const int64_t p1 = now_ns();

    std::cout << "spsc_ns=" << (q1 - q0) / iterations
              << " book_update_ns=" << (b1 - b0) / iterations
              << " risk_check_ns=" << (r1 - r0) / iterations
              << " upstox_payload_ns=" << (p1 - p0) / iterations << "\n";
    return 0;
}
