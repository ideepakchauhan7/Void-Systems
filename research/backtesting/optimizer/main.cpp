// ============================================================================
// File: simulation/optimizer/main.cpp
// Purpose: Weekly grid-search optimizer CLI using the same backtest/strategy path.
// ============================================================================

#include "core/config/config.h"
#include "research/backtesting/backtester/jsonl_replay_source.h"
#include "research/backtesting/optimizer/grid_search_optimizer.h"
#include "markets/strategies/base/strategy_factory.h"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <nlohmann/json.hpp>
#include <string_view>

using namespace hft::prod;

namespace {

struct Options {
    std::filesystem::path config = "config.yaml";
    std::filesystem::path replay;
    std::filesystem::path grid;
    std::filesystem::path out_dir;
    std::string strategy;
    bool write_config = false;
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
        else if (auto v = value("--grid"); !v.empty()) opts.grid = v;
        else if (auto v = value("--out-dir"); !v.empty()) opts.out_dir = v;
        else if (auto v = value("--strategy"); !v.empty()) opts.strategy = v;
        else if (arg == "--write-config") opts.write_config = true;
    }
    return opts;
}

void expand_grid(const nlohmann::json& j, nlohmann::json::const_iterator it,
                 ParameterSet current, std::vector<ParameterSet>& out) {
    if (it == j.end()) {
        out.push_back(std::move(current));
        return;
    }
    const std::string key = it.key();
    if (!it.value().is_array()) {
        auto next = it;
        ++next;
        expand_grid(j, next, std::move(current), out);
        return;
    }
    for (const auto& value : it.value()) {
        if (!value.is_number()) continue;
        ParameterSet candidate = current;
        candidate[key] = value.get<double>();
        auto next = it;
        ++next;
        expand_grid(j, next, std::move(candidate), out);
    }
}

std::vector<ParameterSet> load_grid(const std::filesystem::path& path) {
    std::ifstream in(path);
    if (!in.is_open()) return {};
    nlohmann::json j;
    try {
        in >> j;
    } catch (...) {
        return {};
    }
    std::vector<ParameterSet> grid;
    if (j.is_array()) {
        for (const auto& row : j) {
            if (!row.is_object()) continue;
            ParameterSet params;
            for (auto it = row.begin(); it != row.end(); ++it) {
                if (it.value().is_number()) params[it.key()] = it.value().get<double>();
            }
            if (!params.empty()) grid.push_back(std::move(params));
        }
        return grid;
    }
    if (j.is_object()) expand_grid(j, j.begin(), {}, grid);
    return grid;
}

bool write_results(const std::vector<OptimizationResult>& results, const std::filesystem::path& out_dir) {
    std::error_code ec;
    std::filesystem::create_directories(out_dir, ec);
    std::ofstream out(out_dir / "optimizer_results.json");
    if (!out.is_open()) return false;
    nlohmann::json rows = nlohmann::json::array();
    for (const auto& result : results) {
        nlohmann::json row;
        row["score"] = result.score;
        row["sharpe"] = result.sharpe;
        row["max_drawdown_paise"] = result.max_drawdown;
        row["pnl_paise"] = result.pnl;
        row["params"] = result.params;
        rows.push_back(row);
    }
    out << rows.dump(2) << "\n";
    return true;
}

} // namespace

int main(int argc, char** argv) {
    try {
        const auto opts = parse(argc, argv);
        auto cfg = load_config(opts.config);
        cfg.config_path = opts.config;
        apply_environment_overrides(cfg);
        if (!opts.strategy.empty()) cfg.active_strategy = opts.strategy;
        if (!opts.out_dir.empty()) cfg.optimizer_output_dir = opts.out_dir;
        if (!opts.grid.empty()) cfg.optimizer_grid_path = opts.grid;

        const auto replay_path = opts.replay.empty() ? cfg.replay_path : opts.replay;
        if (replay_path.empty()) {
            std::cerr << "optimizer replay path is required\n";
            return 2;
        }
        JsonlReplayMarketDataSource source(replay_path);
        if (!source.is_open()) {
            std::cerr << "optimizer replay could not be opened: " << replay_path.string() << "\n";
            return 2;
        }
        auto grid = load_grid(cfg.optimizer_grid_path);
        if (grid.empty()) {
            std::cerr << "optimizer grid is empty or invalid: " << cfg.optimizer_grid_path.string() << "\n";
            return 3;
        }

        GridSearchOptimizer optimizer(cfg);
        auto results = optimizer.run(source, grid, [](const ProdConfig& candidate, const ParameterSet&) {
            return make_strategy(candidate);
        });
        if (!write_results(results, cfg.optimizer_output_dir)) {
            std::cerr << "optimizer output write failed: " << cfg.optimizer_output_dir.string() << "\n";
            return 4;
        }
        const bool write_back = opts.write_config || cfg.optimizer_write_back;
        if (write_back && !results.empty() && !optimizer.write_best_to_config(results.front(), opts.config)) {
            std::cerr << "optimizer config write-back failed: " << opts.config.string() << "\n";
            return 5;
        }
        if (results.empty()) {
            std::cerr << "optimizer produced no results\n";
            return 6;
        }
        std::cout << "optimizer complete best_score=" << results.front().score
                  << " sharpe=" << results.front().sharpe
                  << " max_drawdown_paise=" << results.front().max_drawdown
                  << " pnl_paise=" << results.front().pnl
                  << " out=" << cfg.optimizer_output_dir.string() << "\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "optimizer fatal: " << e.what() << "\n";
        return 1;
    }
}
