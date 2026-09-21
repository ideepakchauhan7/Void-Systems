// ============================================================================
// File: simulation/optimizer/grid_search_optimizer.h
// Purpose: Grid search and walk-forward validation for strategy parameters.
// ============================================================================

#ifndef EVENT_STREET_SIMULATION_OPTIMIZER_GRID_SEARCH_OPTIMIZER_H
#define EVENT_STREET_SIMULATION_OPTIMIZER_GRID_SEARCH_OPTIMIZER_H

#include "research/backtesting/backtester/backtest_engine.h"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <nlohmann/json.hpp>
#include <string>
#include <utility>
#include <vector>

namespace hft::prod {

using ParameterSet = std::map<std::string, double>;

struct OptimizationResult {
    ParameterSet params;
    double score = 0.0;
    double sharpe = 0.0;
    NotionalPaise max_drawdown = 0;
    NotionalPaise pnl = 0;
};

class GridSearchOptimizer {
public:
    using StrategyBuilder = std::function<std::unique_ptr<IStrategy>(const ProdConfig&, const ParameterSet&)>;

    explicit GridSearchOptimizer(ProdConfig cfg) : cfg_(std::move(cfg)) {}

    std::vector<OptimizationResult> run(IMarketDataSource& source,
                                        const std::vector<ParameterSet>& grid,
                                        const StrategyBuilder& builder) const {
        std::vector<NormalizedMessage> messages;
        NormalizedMessage msg;
        while (source.next(msg)) messages.push_back(msg);
        return run_on_messages(messages, grid, builder);
    }

    std::vector<OptimizationResult> run_on_messages(const std::vector<NormalizedMessage>& messages,
                                                    const std::vector<ParameterSet>& grid,
                                                    const StrategyBuilder& builder) const {
        std::vector<OptimizationResult> results;
        for (const auto& params : grid) {
            VectorMarketDataSource replay(messages);
            auto cfg = apply_params(cfg_, params);
            auto strategy = builder(cfg, params);
            BacktestRunner runner(cfg);
            auto result = runner.run(replay, *strategy);
            const double drawdown = static_cast<double>(std::max<NotionalPaise>(1, result.max_drawdown_paise));
            results.push_back({params, result.sharpe / drawdown, result.sharpe, result.max_drawdown_paise, result.total_pnl_paise});
        }
        std::sort(results.begin(), results.end(), [](const auto& a, const auto& b) { return a.score > b.score; });
        return results;
    }

    bool write_best_to_config(const OptimizationResult& result, const std::filesystem::path& config_path) const {
        nlohmann::json j;
        {
            std::ifstream in(config_path);
            if (in.is_open()) {
                try {
                    in >> j;
                } catch (...) {
                    j = nlohmann::json::object();
                }
            }
        }
        for (const auto& [key, value] : result.params) j[key] = value;
        std::ofstream out(config_path);
        if (!out.is_open()) return false;
        out << j.dump(2) << "\n";
        return true;
    }

    static std::vector<std::pair<std::vector<NormalizedMessage>, std::vector<NormalizedMessage>>>
    walk_forward_splits(const std::vector<NormalizedMessage>& messages,
                        size_t train_days = 60,
                        size_t validate_days = 20,
                        size_t ticks_per_day = 22500) {
        std::vector<std::pair<std::vector<NormalizedMessage>, std::vector<NormalizedMessage>>> splits;
        const size_t train = train_days * ticks_per_day;
        const size_t validate = validate_days * ticks_per_day;
        if (train == 0 || validate == 0 || messages.size() < train + validate) return splits;
        for (size_t start = 0; start + train + validate <= messages.size(); start += validate) {
            splits.emplace_back(
                std::vector<NormalizedMessage>(messages.begin() + static_cast<std::ptrdiff_t>(start),
                                               messages.begin() + static_cast<std::ptrdiff_t>(start + train)),
                std::vector<NormalizedMessage>(messages.begin() + static_cast<std::ptrdiff_t>(start + train),
                                               messages.begin() + static_cast<std::ptrdiff_t>(start + train + validate)));
        }
        return splits;
    }

private:
    static ProdConfig apply_params(ProdConfig cfg, const ParameterSet& params) {
        for (const auto& [key, value] : params) {
            if (key == "quote_spread_ticks") cfg.quote_spread_ticks = static_cast<int>(value);
            else if (key == "inventory_skew_ticks") cfg.inventory_skew_ticks = static_cast<int>(value);
            else if (key == "momentum_target_bps") cfg.momentum_target_bps = value;
            else if (key == "momentum_stop_bps") cfg.momentum_stop_bps = value;
            else if (key == "stat_arb_entry_z") cfg.stat_arb_entry_z = value;
            else if (key == "stat_arb_exit_z") cfg.stat_arb_exit_z = value;
            else if (key == "cash_fut_entry_buffer_bps") cfg.cash_fut_entry_buffer_bps = value;
            else if (key == "index_arb_threshold_bps") cfg.index_arb_threshold_bps = value;
        }
        return cfg;
    }

    ProdConfig cfg_;
};

} // namespace hft::prod

#endif // EVENT_STREET_SIMULATION_OPTIMIZER_GRID_SEARCH_OPTIMIZER_H
