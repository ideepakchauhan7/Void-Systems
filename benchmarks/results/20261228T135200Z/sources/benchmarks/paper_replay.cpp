// Offline only: constructs TradingSystem directly with synthetic input and private paths.
#include "apps/trading-core/engine/trading_system.h"
#include "tests/perf/benchmark_report.h"
#include <fstream>
#include <sys/resource.h>
#include <thread>
using namespace hft::prod;
using json = nlohmann::json;

class SyntheticSource final : public IMarketDataSource {
    uint64_t index_ = 0, count_;
    std::chrono::steady_clock::time_point start_ = std::chrono::steady_clock::now();
    bool paced_;
public:
    explicit SyntheticSource(uint64_t count, bool paced) : count_(count), paced_(paced) {}
    bool next(NormalizedMessage& msg) override {
        if (index_ == count_) {
            if (paced_) std::this_thread::sleep_until(start_ + std::chrono::milliseconds(count_));
            return false;
        }
        // A batch of 100 ticks every 100ms: 1,000 ticks/sec for the soak.
        if (paced_ && index_ % 100 == 0)
            std::this_thread::sleep_until(start_ + std::chrono::milliseconds(index_));
        const auto symbol = "SIM_BENCH_" + std::to_string(index_ % 8);
        const uint64_t seq = index_ / 8 + 1;
        msg = NormalizedMessage(NormalizedMessage::Type::Snapshot, symbol);
        msg.seq = seq;
        msg.ts_ns = now_ns();  // arrival clock; excluded from deterministic output
        msg.source_ts_ns = 1'700'000'000'000'000'000LL + index_ * 1'000'000;
        for (size_t d = 0; d < kBookDepth; ++d) {
            msg.bids[d] = {10000 - static_cast<PriceTicks>(d) * 5, 1000};
            msg.asks[d] = {10010 + static_cast<PriceTicks>(d) * 5, 1000};
        }
        msg.book_depth = kBookDepth;
        msg.ltp = 10005;
        ++index_;
        return true;
    }
};

int main(int argc, char** argv) {
    try {
        bench::require(argc == 4, "usage: paper_replay OUTPUT_DIR TICKS SOAK_SECONDS");
        const std::filesystem::path dir = std::filesystem::absolute(argv[1]);
        bench::require(!std::filesystem::exists(dir), "output directory must be new (no state reuse)");
        std::filesystem::create_directories(dir);
        const auto ticks = std::stoull(argv[2]);
        const auto seconds = std::stoull(argv[3]);
        bench::require(ticks > 0 && (seconds == 0 || ticks == seconds * 1000), "invalid sample size/pacing");
        ProdConfig cfg;  // no config.yaml or environment credential lookup
        cfg.paper_trade = true; cfg.use_live_feed = false; cfg.enable_live_execution = false;
        cfg.sandbox_shadow_orders = false; cfg.health_port = 0;
        cfg.paper_fill_on_ltp = false;
        cfg.active_strategy = "basket_replay";
        cfg.auto_eod_flatten = false; cfg.auto_intraday_squareoff = false;
        cfg.session_time_override_seconds = 10 * 3600;
        cfg.session_date_override = "2026-09-22";
        cfg.log_dir = dir / "logs"; cfg.metrics_path = dir / "metrics.csv";
        cfg.order_sequence_path = dir / "sequence.dat";
        cfg.audit_trail_path = dir / "audit.jsonl";
        cfg.order_fill_journal_path = dir / "journal.jsonl";
        cfg.portfolio_state_path = dir / "portfolio.json";
        cfg.kill_switch_flag_path = dir / "absent.flag";
        cfg.heartbeat_path = dir / "heartbeat";
        cfg.basket_replay_path = dir / "basket.json";
        cfg.instrument_keys.clear();
        json basket = {{"schema", "mft-143-basket-replay-v1"}, {"scope_keys", json::array()}, {"legs", json::array()}};
        for (int i = 0; i < 8; ++i) {
            const auto key = "SIM_BENCH_" + std::to_string(i);
            cfg.instrument_keys.push_back(key);
            basket["scope_keys"].push_back(key);
            basket["legs"].push_back({{"instrument_key", key}, {"target_inr", 105.0}});
        }
        cfg.symbol = cfg.instrument_keys.front();
        std::ofstream(cfg.basket_replay_path) << basket.dump(2);
        auto system = std::make_unique<TradingSystem>(cfg);
        SyntheticSource source(ticks, seconds > 0);
        const auto start = bench::ns();
        const auto metrics = system->run_stream(source);
        const auto elapsed = bench::ns() - start;
        json normalized = {{"messages", metrics.messages}, {"orders", metrics.orders},
                           {"fills", metrics.fills}, {"positions", json::object()},
                           {"realized_paise", system->pnl_for_test().realized_pnl()},
                           {"unrealized_paise", system->pnl_for_test().unrealized_pnl()},
                           {"events", json::array()}};
        for (const auto& key : cfg.instrument_keys) normalized["positions"][key] = system->pnl_for_test().net_qty(key);
        // Preserve event order and business fields. Only clock-derived fields are removed.
        std::ifstream journal(cfg.order_fill_journal_path);
        for (std::string line; std::getline(journal, line);) {
            auto event = json::parse(line);
            for (const auto* field : {"ts_ns", "ts_wall_ns", "fill_ts_ns"}) event.erase(field);
            normalized["events"].push_back(event);
        }
        std::ofstream(dir / "normalized.json") << normalized.dump(2) << '\n';
        rusage usage{}; getrusage(RUSAGE_SELF, &usage);
        const bool correct = metrics.messages == ticks && metrics.orders == 8 && metrics.fills == 8 &&
            metrics.dropped_messages == 0 && metrics.book_gaps == 0 && metrics.malformed_messages == 0 &&
            metrics.kill_switches == 0 && normalized["realized_paise"] == -18888 &&
            normalized["unrealized_paise"] == -40 &&
            std::all_of(cfg.instrument_keys.begin(), cfg.instrument_keys.end(), [&](const auto& key) {
                return system->pnl_for_test().net_qty(key) == 1;
            });
        json result = {{"schema", "void-paper-replay-v1"}, {"paper_only", true},
                       {"ticks_requested", ticks}, {"ticks_completed", metrics.messages}, {"symbols", 8},
                       {"elapsed_ns", elapsed}, {"completed_events_per_sec", metrics.messages * 1e9 / elapsed},
                       {"soak_requested_seconds", seconds}, {"max_rss_kib", usage.ru_maxrss},
                       {"correct", correct}, {"orders", metrics.orders}, {"fills", metrics.fills},
                       {"dropped_messages", metrics.dropped_messages}, {"book_gaps", metrics.book_gaps},
                       {"kill_switches", metrics.kill_switches}};
        if (seconds > 0) result["duration_verified"] = elapsed >= seconds * 1'000'000'000ULL;
        std::ofstream(dir / "result.json") << result.dump(2) << '\n';
        std::cout << result.dump() << std::endl;
        return correct && (seconds == 0 || elapsed >= seconds * 1'000'000'000ULL) ? 0 : 1;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 2; }
}
