// ============================================================================
// File: simulation/backtester/main.cpp
// Purpose: CLI entrypoint for same-path VOID SYSTEMS backtests.
// ============================================================================

#include "core/config/config.h"
#include "research/backtesting/backtester/backtest_engine.h"
#include "research/backtesting/backtester/csv_tick_replay_source.h"
#include "research/backtesting/backtester/jsonl_replay_source.h"
#include "markets/strategies/base/strategy_factory.h"

#include <filesystem>
#include <iostream>
#include <string_view>

using namespace hft::prod;

namespace {

struct Options {
    std::filesystem::path config = "config.yaml";
    std::filesystem::path replay;
    std::filesystem::path csv;
    std::filesystem::path out_dir;
    std::string strategy;
};

Options parse(int argc, char** argv) {
    Options opts;
    for (int i = 1; i < argc; ++i) {
        const std::string_view arg(argv[i]);
        auto value = [&](std::string_view flag) -> std::string {
            if (arg == flag && i + 1 < argc) return argv[++i];
            if (arg.rfind(flag, 0) == 0 && arg.size() > flag.size() && arg[flag.size()] == '=') {
                return std::string(arg.substr(flag.size() + 1));
            }
            return {};
        };
        if (auto v = value("--config"); !v.empty()) opts.config = v;
        else if (auto v = value("--replay"); !v.empty()) opts.replay = v;
        else if (auto v = value("--csv"); !v.empty()) opts.csv = v;
        else if (auto v = value("--out-dir"); !v.empty()) opts.out_dir = v;
        else if (auto v = value("--strategy"); !v.empty()) opts.strategy = v;
    }
    return opts;
}

} // namespace

int main(int argc, char** argv) {
    try {
        const auto opts = parse(argc, argv);
        auto cfg = load_config(opts.config);
        cfg.config_path = opts.config;
        apply_environment_overrides(cfg);
        if (!opts.strategy.empty()) cfg.active_strategy = opts.strategy;
        if (!opts.out_dir.empty()) cfg.backtest_output_dir = opts.out_dir;

        auto strategy = make_strategy(cfg);
        BacktestRunner runner(cfg);
        BacktestResult result;
        if (!opts.csv.empty()) {
            CsvTickReplaySource source(opts.csv);
            if (!source.is_open()) {
                std::cerr << "CSV replay could not be opened: " << opts.csv.string() << "\n";
                return 2;
            }
            result = runner.run(source, *strategy);
        } else {
            const auto replay = opts.replay.empty() ? cfg.replay_path : opts.replay;
            JsonlReplayMarketDataSource source(replay);
            if (!source.is_open()) {
                std::cerr << "Replay could not be opened: " << replay.string() << "\n";
                return 2;
            }
            result = runner.run(source, *strategy);
        }
        if (!BacktestRunner::write_outputs(result, cfg.backtest_output_dir)) {
            std::cerr << "Backtest output write failed: " << cfg.backtest_output_dir.string() << "\n";
            return 3;
        }
        std::cout << "backtest complete pnl_paise=" << result.total_pnl_paise
                  << " sharpe=" << result.sharpe
                  << " max_drawdown_paise=" << result.max_drawdown_paise
                  << " win_rate=" << result.win_rate
                  << " trades=" << result.trades.size()
                  << " out=" << cfg.backtest_output_dir.string() << "\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "backtest fatal: " << e.what() << "\n";
        return 1;
    }
}
