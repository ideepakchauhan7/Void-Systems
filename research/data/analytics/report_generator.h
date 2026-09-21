// ============================================================================
// File: data/analytics/report_generator.h
// Purpose: Human/ops-facing daily analytics reports (trade, risk,
//          performance) derived from a BacktestResult. Complements
//          BacktestRunner::write_outputs (raw equity/trades/summary) with
//          rupee-denominated, risk-annotated report artifacts.
// ============================================================================

#ifndef EVENT_STREET_DATA_ANALYTICS_REPORT_GENERATOR_H
#define EVENT_STREET_DATA_ANALYTICS_REPORT_GENERATOR_H

#include "apps/trading-core/engine/types.h"
#include "research/backtesting/backtester/backtest_engine.h"

#include <filesystem>
#include <fstream>
#include <nlohmann/json.hpp>
#include <string>
#include <utility>

namespace hft::prod {

struct DailyReportConfig {
    std::filesystem::path output_dir = "research/data/analytics/reports";
};

class AnalyticsReportGenerator {
public:
    explicit AnalyticsReportGenerator(DailyReportConfig cfg) : cfg_(std::move(cfg)) {}

    bool write_reports(const BacktestResult& result) const {
        std::error_code ec;
        std::filesystem::create_directories(cfg_.output_dir, ec);
        if (ec) return false;
        return write_trade_report(result, cfg_.output_dir / "trade_report.csv") &&
               write_risk_report(result, cfg_.output_dir / "risk_report.json") &&
               write_performance_report(result, cfg_.output_dir / "performance_report.json");
    }

private:
    static bool write_trade_report(const BacktestResult& result, const std::filesystem::path& path) {
        std::ofstream out(path);
        if (!out.is_open()) return false;
        out << "symbol,side,entry_time_ns,exit_time_ns,qty,entry_price_rupees,exit_price_rupees,"
               "pnl_rupees,hold_ns\n";
        for (const auto& t : result.trades) {
            out << t.symbol << "," << to_string(t.entry_side) << "," << t.entry_time_ns << ","
                << t.exit_time_ns << "," << t.qty << "," << paise_to_rupees(t.entry_price) << ","
                << paise_to_rupees(t.exit_price) << "," << paise_to_rupees(t.pnl_paise) << ","
                << t.hold_ns << "\n";
        }
        return true;
    }

    static bool write_risk_report(const BacktestResult& result, const std::filesystem::path& path) {
        const Metrics& m = result.metrics;
        nlohmann::json j;
        j["max_drawdown_rupees"] = paise_to_rupees(result.max_drawdown_paise);
        j["kill_switches"] = m.kill_switches;
        j["soft_limit_warnings"] = m.soft_limit_warnings;
        j["book_gaps"] = m.book_gaps;
        j["stale_feed_events"] = m.stale_feed_events;
        j["malformed_messages"] = m.malformed_messages;
        j["dropped_messages"] = m.dropped_messages;
        j["reconnects"] = m.reconnects;
        auto& rejects = j["rejects_by_reason"] = nlohmann::json::array();
        for (size_t i = 0; i < m.rejects_by_reason.size(); ++i) {
            if (m.rejects_by_reason[i] == 0) continue;
            rejects.push_back({{"reason", static_cast<int>(i)}, {"count", m.rejects_by_reason[i]}});
        }
        std::ofstream out(path);
        if (!out.is_open()) return false;
        out << j.dump(2) << "\n";
        return true;
    }

    static bool write_performance_report(const BacktestResult& result, const std::filesystem::path& path) {
        nlohmann::json j;
        j["total_pnl_rupees"] = paise_to_rupees(result.total_pnl_paise);
        j["sharpe"] = result.sharpe;
        j["win_rate"] = result.win_rate;
        j["trades"] = result.trades.size();
        j["orders"] = result.metrics.orders;
        j["fills"] = result.metrics.fills;
        j["cancels"] = result.metrics.cancels;
        j["amends"] = result.metrics.amends;
        if (!result.equity_curve.empty()) {
            j["starting_equity_rupees"] = paise_to_rupees(result.equity_curve.front().equity_paise);
            j["ending_equity_rupees"] = paise_to_rupees(result.equity_curve.back().equity_paise);
        }
        std::ofstream out(path);
        if (!out.is_open()) return false;
        out << j.dump(2) << "\n";
        return true;
    }

    DailyReportConfig cfg_;
};

} // namespace hft::prod

#endif // EVENT_STREET_DATA_ANALYTICS_REPORT_GENERATOR_H
