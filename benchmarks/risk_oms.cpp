#include "markets/connectivity/gateway/execution_gateway.h"
#include "tests/perf/benchmark_report.h"
#include <fstream>
#include <numeric>
using namespace hft::prod;
using json = nlohmann::json;

struct Fixture {
    ProdConfig cfg;
    OrderManager oms;
    PositionPnL pnl;
    L2OrderBook book{"SIM_RISK"};
    Fixture() {
        std::array<Level, kBookDepth> bids{}, asks{};
        for (size_t i = 0; i < kBookDepth; ++i) {
            bids[i] = {10000 - static_cast<PriceTicks>(i) * 5, 1000};
            asks[i] = {10010 + static_cast<PriceTicks>(i) * 5, 1000};
        }
        bench::require(book.apply_snapshot(1, bids, asks, 0), "risk fixture invalid");
    }
    OrderIntent buy(Quantity qty = 10, PriceTicks price = 10000) {
        return {"SIM_RISK", Side::Buy, OrderType::Limit, qty, price, "benchmark"};
    }
};

int main(int argc, char** argv) {
    try {
        bench::require(argc == 2, "usage: benchmark_risk_oms OUTPUT_JSON");
        json cases = json::array();
        auto check = [&](const std::string& name, json actual, json expected) {
            cases.push_back({{"name", name}, {"actual", actual}, {"expected", expected}, {"passed", actual == expected}});
        };
        auto reject = [&](const char* name, Fixture& f, OrderIntent intent, RejectReason expected) {
            RiskGate risk(f.cfg);
            check(name, to_string(risk.check(intent, f.book, f.oms, f.pnl).reason), to_string(expected));
        };
        { Fixture f; reject("zero_quantity", f, f.buy(0), RejectReason::BadQuantity);
          reject("negative_quantity", f, f.buy(-1), RejectReason::BadQuantity);
          reject("zero_price", f, f.buy(10, 0), RejectReason::BadPrice);
          reject("negative_price", f, f.buy(10, -5), RejectReason::BadPrice);
          reject("valid_order", f, f.buy(), RejectReason::None);
          reject("single_order_limit", f, f.buy(301), RejectReason::MaxOrderSize); }
        { Fixture f; f.cfg.max_position_qty = 10;
          reject("position_boundary", f, f.buy(10), RejectReason::None);
          reject("position_over_boundary", f, f.buy(11), RejectReason::PositionLimit); }
        { Fixture f; f.cfg.max_gross_exposure_paise = 100000;
          reject("gross_boundary", f, f.buy(10), RejectReason::None);
          reject("gross_over_boundary", f, f.buy(11), RejectReason::GrossExposure); }
        { Fixture f; f.cfg.max_symbol_notional_paise = 100050;
          reject("symbol_exposure_boundary", f, f.buy(10), RejectReason::None);
          reject("symbol_exposure_over_boundary", f, f.buy(11), RejectReason::PositionLimit); }
        { Fixture f; f.cfg.max_order_value_paise = 100000;
          reject("notional_boundary", f, f.buy(10), RejectReason::None);
          reject("notional_over_boundary", f, f.buy(11), RejectReason::FatFinger); }
        { Fixture f; f.cfg.max_open_orders = 1;
          const auto id = f.oms.submit(f.buy());
          check("ack", f.oms.acknowledge(id, "LOCAL"), true);
          reject("resting_order_count", f, f.buy(), RejectReason::MaxOpenOrders);
          f.cfg.max_open_orders = 8; f.cfg.max_gross_exposure_paise = 150000;
          reject("resting_exposure_reserved", f, f.buy(), RejectReason::GrossExposure); }
        { Fixture f;
          const auto id = f.oms.submit(f.buy(100));
          f.oms.acknowledge(id, "LOCAL");
          auto first = f.oms.on_fill(id, 40, 10000);
          bench::require(bool(first), "partial fill missing");
          f.pnl.apply_fill(*first);
          check("partial_leaves", first->leaves_qty, 60);
          check("partial_position", f.pnl.net_qty("SIM_RISK"), 40);
          check("overfill_rejected", bool(f.oms.on_fill(id, 61, 10100)), false);
          auto second = f.oms.on_fill(id, 60, 10100);
          bench::require(bool(second), "final fill missing");
          f.pnl.apply_fill(*second);
          check("weighted_fill_price", f.oms.get(id)->avg_fill_price, 10060);
          check("filled_position", f.pnl.net_qty("SIM_RISK"), 100);
          check("duplicate_terminal_fill_rejected", bool(f.oms.on_fill(id, 60, 10100)), false);
          check("duplicate_terminal_ack_rejected", f.oms.acknowledge(id, "LOCAL"), false);
          const auto sell = f.oms.submit({"SIM_RISK", Side::Sell, OrderType::Limit, 50, 10200, "exit"});
          f.oms.acknowledge(sell, "SELL");
          f.pnl.apply_fill(*f.oms.on_fill(sell, 50, 10200));
          f.pnl.mark("SIM_RISK", 10150);
          check("fifo_realized_independent", f.pnl.realized_pnl(), 9000);
          check("fifo_unrealized_independent", f.pnl.unrealized_pnl(), 2500);
          check("remaining_position", f.pnl.net_qty("SIM_RISK"), 50); }
        { Fixture f;
          const auto id = f.oms.submit(f.buy(100)); f.oms.acknowledge(id, "LOCAL");
          f.oms.on_fill(id, 40, 10000);
          check("partial_cancel_request", f.oms.cancel(id), true);
          check("partial_cancel_ack", f.oms.cancelled(id), true);
          check("duplicate_cancel_rejected", f.oms.cancelled(id), false);
          check("cancel_leaves", f.oms.get(id)->leaves_qty(), 60);
          check("cancel_open_count", f.oms.open_order_count(), 0); }
        { Fixture f;
          check("duplicate_book_update_rejected", f.book.apply_update(1, Side::Buy, 10000, 10), false);
          check("duplicate_book_no_mutation", f.book.best_bid().qty, 1000); }
        std::vector<uint64_t> kills;
        for (int i = 0; i < 100; ++i) {
            Fixture f; RiskGate risk(f.cfg);
            PaperExecutionGateway gateway(f.oms, f.pnl, risk, nullptr, 1.0);
            const auto resting = f.oms.submit(f.buy(1, 9995)); f.oms.acknowledge(resting, "REST");
            f.pnl.apply_fill({42, "SIM_RISK", Side::Buy, 10, 10000, now_ns()});
            const auto t = bench::ns();
            risk.trigger_kill_switch("isolated_benchmark");
            gateway.cancel_all(); gateway.flatten_all(f.book);
            const auto elapsed = bench::ns() - t;
            kills.push_back(elapsed);
            check("kill_cancel_flatten_block_" + std::to_string(i),
                  json::array({f.oms.open_order_count(), f.pnl.net_qty("SIM_RISK"),
                    to_string(risk.check(f.buy(), f.book, f.oms, f.pnl).reason), elapsed < 100'000'000}),
                  json::array({0, 0, "KILL_SWITCH", true}));
        }
        bench::report("kill_switch_cancel_flatten", kills, std::accumulate(kills.begin(), kills.end(), uint64_t{0}), kills.size());
        const auto failed = std::count_if(cases.begin(), cases.end(), [](const auto& row) { return row.at("passed") == false; });
        json result = {{"schema", "void-risk-oracle-v1"}, {"cases", cases}, {"failed", failed}, {"total", cases.size()}};
        std::ofstream(argv[1]) << result.dump(2) << '\n';
        std::cout << result.dump() << '\n';
        return failed ? 1 : 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 2; }
}
