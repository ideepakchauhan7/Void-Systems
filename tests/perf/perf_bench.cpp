#include "apps/trading-core/engine/trading_system.h"
#include "tests/perf/benchmark_report.h"
using namespace hft::prod;
int main() {
    try {
        for (bench::run = 1; bench::run <= 5; ++bench::run) {
            bench::pin_single_cpu();
            constexpr std::uint64_t n = 100000;
            SpscQueue<std::uint64_t, 1024> queue;
            std::uint64_t out = 0;
            bench::measure("spsc_same_thread_pair", n, [&](auto i) {
                bench::require(queue.push(i) && queue.pop(out) && out == i, "queue event mismatch");
            });
            L2OrderBook book("SIM_PERF");
            std::array<Level, kBookDepth> bids{}, asks{};
            for (size_t i = 0; i < kBookDepth; ++i) {
                bids[i] = {10000 - static_cast<PriceTicks>(i) * 5, 1000};
                asks[i] = {10010 + static_cast<PriceTicks>(i) * 5, 1000};
            }
            bench::require(book.apply_snapshot(1, bids, asks, 0), "snapshot rejected");
            bench::measure("book_update", n, [&](auto i) {
                bench::require(book.apply_update(i + 2, Side::Buy, 9995, 1000 + i % 100), "update rejected");
            });
            ProdConfig cfg;
            OrderManager oms;
            PositionPnL pnl;
            RiskGate risk(cfg);
            OrderIntent intent("SIM_PERF", Side::Buy, OrderType::Limit, cfg.order_qty, 10010, "perf");
            bench::measure("risk_check", n, [&](auto) {
                bench::require(risk.check(intent, book, oms, pnl).allowed(), "unexpected risk rejection");
            });
            UpstoxOrderGatewayOptions options;
            options.product = "I";
            OrderIntent pi("NSE_EQ|INE002A01018", Side::Buy, OrderType::Limit, 1, 10005, "perf");
            std::uint64_t bytes = 0;
            bench::measure("payload_serialization_only", n, [&](auto i) {
                const auto payload = UpstoxOrderGateway::build_place_order_payload_string(pi, options, 10005 + (i % 10) * 5, "perf");
                bench::require(!payload.empty(), "empty payload");
                bytes += payload.size();
            });
            bench::require(bytes > n, "payload not consumed");
        }
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
