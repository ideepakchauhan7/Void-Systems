// Purpose: MFT-152 step 4 (ADR 0002) -- the portfolio profile's risk limits.
//
// A held delivery book is judged on its own equity, not on the intraday INR
// daily_loss_limit (0.30% of the book, which a 100-name long-only book would
// breach on ~4 sessions in 10). Two limits, both calibrated in
// docs/mft_readiness/evidence/mft-046-portfolio-limits-2026-09-26.md:
//
//   * drawdown from the book's PEAK equity  >= portfolio_max_drawdown_pct
//   * loss since the IST day's BASELINE     >= portfolio_max_day_loss_pct
//
// Either one LOCKS the book: RiskGate then refuses every Delivery intent that
// is not a reduce-only flatten, so the strategy neither buys nor sells. The
// book is frozen for human review, never auto-liquidated -- the calibration
// showed every liquidating stop tighter than ~50% would have sold into a
// market-wide drawdown (Nov 2016, Oct 2018, Mar 2020). An operator
// acknowledgement clears the lock and re-bases peak and baseline to the
// current equity: the review decided to continue from here.
//
// The peak, the day baseline and the lock persist in a small JSON file, so a
// restart cannot reset a stop. The peak is persisted when it rises by at least
// kPeakPersistStep of capital, so after a crash the stored peak may trail the
// true one by less than that -- the drawdown then reads at most that much low.
#ifndef VOID_SYSTEMS_MARKETS_RISK_PORTFOLIO_PORTFOLIO_RISK_MONITOR_H
#define VOID_SYSTEMS_MARKETS_RISK_PORTFOLIO_PORTFOLIO_RISK_MONITOR_H

#include <nlohmann/json.hpp>

#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <optional>
#include <string>
#include <system_error>

namespace hft::prod {

struct PortfolioRiskState {
    int64_t peak_equity_paise = 0;
    int day = 0;  // IST YYYYMMDD of the baseline
    int64_t day_baseline_paise = 0;
    bool locked = false;
    std::string reason;
};

struct PortfolioLimits {
    int64_t capital_paise = 0;
    double max_drawdown_pct = 0.0;
    double max_day_loss_pct = 0.0;
};

class PortfolioRiskMonitor {
public:
    static constexpr double kPeakPersistStep = 0.001;  // 0.1% of capital

    explicit PortfolioRiskMonitor(std::filesystem::path state_path = {})
        : path_(std::move(state_path)) {}

    // Loads persisted state. A missing file is a fresh book; an unreadable one
    // fails closed -- locked -- because a lost peak would silently reset the stop.
    void load() {
        state_ = {};
        if (path_.empty() || !std::filesystem::exists(path_)) return;
        try {
            std::ifstream in(path_);
            const auto j = nlohmann::json::parse(in);
            state_.peak_equity_paise = j.value("peak_equity_paise", int64_t{0});
            state_.day = j.value("day", 0);
            state_.day_baseline_paise = j.value("day_baseline_paise", int64_t{0});
            state_.locked = j.value("locked", false);
            state_.reason = j.value("reason", std::string{});
            persisted_peak_ = state_.peak_equity_paise;
        } catch (const std::exception& e) {
            state_.locked = true;
            state_.reason = std::string("portfolio risk state unreadable: ") + e.what();
        }
    }

    const PortfolioRiskState& state() const { return state_; }

    // Evaluates one observation of the book's equity. Returns the lock reason
    // the first time a limit is reached; std::nullopt otherwise (including
    // while already locked).
    std::optional<std::string> evaluate(int64_t equity_paise, const PortfolioLimits& limits, int ist_day) {
        if (state_.locked) return std::nullopt;
        bool dirty = false;
        if (state_.peak_equity_paise == 0 || equity_paise > state_.peak_equity_paise) {
            const int64_t step = static_cast<int64_t>(static_cast<double>(limits.capital_paise) * kPeakPersistStep);
            dirty = state_.peak_equity_paise == 0 || equity_paise - persisted_peak_ >= step;
            state_.peak_equity_paise = equity_paise;
        }
        if (state_.day != ist_day) {
            state_.day = ist_day;
            state_.day_baseline_paise = equity_paise;
            dirty = true;
        }
        const double capital = static_cast<double>(limits.capital_paise);
        const double drawdown_pct = 100.0 * static_cast<double>(state_.peak_equity_paise - equity_paise) / capital;
        const double day_loss_pct = 100.0 * static_cast<double>(state_.day_baseline_paise - equity_paise) / capital;
        std::optional<std::string> breach;
        if (drawdown_pct >= limits.max_drawdown_pct) {
            breach = "portfolio drawdown " + fmt(drawdown_pct) + "% of capital from peak >= limit " +
                     fmt(limits.max_drawdown_pct) + "%";
        } else if (day_loss_pct >= limits.max_day_loss_pct) {
            breach = "portfolio day loss " + fmt(day_loss_pct) + "% of capital >= limit " +
                     fmt(limits.max_day_loss_pct) + "%";
        }
        if (breach) {
            state_.locked = true;
            state_.reason = *breach;
            dirty = true;
        }
        if (dirty) persist();
        return breach;
    }

    // Locks for a reason other than a measured breach (limits not configured).
    void lock(std::string reason) {
        if (state_.locked) return;
        state_.locked = true;
        state_.reason = std::move(reason);
        persist();
    }

    // Operator acknowledgement: the human review decided to continue. Peak and
    // day baseline restart from the current equity, otherwise the same breach
    // would re-lock on the next observation.
    void acknowledge(int64_t equity_paise, int ist_day) {
        state_.locked = false;
        state_.reason.clear();
        state_.peak_equity_paise = equity_paise;
        state_.day = ist_day;
        state_.day_baseline_paise = equity_paise;
        persist();
    }

    bool persist() {
        if (path_.empty()) return true;
        const nlohmann::json j = {
            {"schema", "mft-152-portfolio-risk-v1"},
            {"peak_equity_paise", state_.peak_equity_paise},
            {"day", state_.day},
            {"day_baseline_paise", state_.day_baseline_paise},
            {"locked", state_.locked},
            {"reason", state_.reason},
        };
        std::error_code ec;
        std::filesystem::create_directories(path_.parent_path(), ec);
        const auto tmp = std::filesystem::path(path_.string() + ".tmp");
        {
            std::ofstream out(tmp, std::ios::trunc);
            if (!out) return false;
            out << j.dump() << "\n";
            if (!out) return false;
        }
        std::filesystem::rename(tmp, path_, ec);
        if (!ec) persisted_peak_ = state_.peak_equity_paise;
        return !ec;
    }

private:
    static std::string fmt(double v) {
        char buf[32];
        std::snprintf(buf, sizeof(buf), "%.2f", v);
        return buf;
    }

    std::filesystem::path path_;
    PortfolioRiskState state_;
    int64_t persisted_peak_ = 0;
};

} // namespace hft::prod

#endif
