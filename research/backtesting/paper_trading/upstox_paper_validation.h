// ============================================================================
// File: simulation/paper_trading/upstox_paper_validation.h
// Purpose: Phase 7 paper validation gates for Upstox live-data sessions.
// ============================================================================

#ifndef EVENT_STREET_SIMULATION_PAPER_TRADING_UPSTOX_PAPER_VALIDATION_H
#define EVENT_STREET_SIMULATION_PAPER_TRADING_UPSTOX_PAPER_VALIDATION_H

#include "core/metrics/metrics.h"

#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <nlohmann/json.hpp>
#include <string>
#include <utility>
#include <vector>

namespace hft::prod {

struct UpstoxPaperValidationConfig {
    size_t required_sessions = 5;
    uint64_t min_session_seconds = 22'500;
    uint64_t max_feed_to_signal_us = 500;
    // In-process time is reported, not gated (MFT-140): the broker round trip is.
    uint64_t max_signal_to_order_us = 1000;
    // Slowest sandbox broker ack allowed per session. 0 = not set yet: fails.
    uint64_t max_broker_ack_us = 0;
    uint64_t max_kill_switch_us = 100'000;
    bool require_zero_crashes = true;
    bool require_reconnect_test = true;
    // MFT-067 (approved 2026-09-26): measured per session, replacing the
    // operator-declared token_refresh_test_passed. An Upstox token lasts until
    // 03:30 the next day, so the risk is a token that dies before the close or
    // is rejected mid-session -- not a refresh.
    bool require_token_valid_through_session = true;
    bool require_all_risk_tests = true;
    bool require_pnl_reconciliation = true;
};

struct UpstoxPaperSessionResult {
    std::string session_id;
    uint64_t duration_seconds = 0;
    bool crashed = false;
    bool reconnect_test_passed = false;
    bool token_valid_through_session = false;  // MFT-067
    bool risk_tests_passed = false;
    bool pnl_reconciled = false;
    uint64_t kill_switch_us = 0;
    // Gateway calls (submits, amends, cancels) that oms_us sums over. 0 = a record
    // from before this field, averaged over orders as it always was.
    uint64_t gateway_ops = 0;
    uint64_t broker_ack_samples = 0;
    uint64_t broker_ack_max_us = 0;
    Metrics metrics;
};

struct UpstoxPaperValidationReport {
    bool passed = false;
    std::vector<std::string> failures;
    std::vector<std::string> warnings;

    void fail(std::string reason) {
        passed = false;
        failures.push_back(std::move(reason));
    }
};

inline uint64_t avg_latency(uint64_t total, uint64_t count) {
    return count == 0 ? 0 : total / count;
}

inline UpstoxPaperValidationReport validate_upstox_paper_sessions(
    const std::vector<UpstoxPaperSessionResult>& sessions,
    const UpstoxPaperValidationConfig& cfg = {}) {
    UpstoxPaperValidationReport report;
    report.passed = true;
    if (sessions.size() < cfg.required_sessions) {
        report.fail("fewer than required Upstox paper sessions");
    }
    if (cfg.max_broker_ack_us == 0) {
        report.fail("broker ack limit not set (paper_validation_broker_ack_us)");
    }
    for (const auto& session : sessions) {
        if (session.duration_seconds < cfg.min_session_seconds) {
            report.fail("session shorter than full normal market window: " + session.session_id);
        }
        if (cfg.require_zero_crashes && session.crashed) {
            report.fail("session crashed: " + session.session_id);
        }
        if (cfg.require_reconnect_test && !session.reconnect_test_passed) {
            report.fail("websocket reconnect test missing or failed: " + session.session_id);
        }
        if (cfg.require_token_valid_through_session && !session.token_valid_through_session) {
            report.fail("token not valid through the session (MFT-067): " + session.session_id);
        }
        if (cfg.require_all_risk_tests && !session.risk_tests_passed) {
            report.fail("risk check test matrix missing or failed: " + session.session_id);
        }
        if (cfg.require_pnl_reconciliation && !session.pnl_reconciled) {
            report.fail("PnL reconciliation missing or failed: " + session.session_id);
        }
        if (session.kill_switch_us > cfg.max_kill_switch_us) {
            report.fail("kill switch exceeded 100ms: " + session.session_id);
        }
        if (avg_latency(session.metrics.feed_to_signal_us, std::max<uint64_t>(1, session.metrics.messages)) >
            cfg.max_feed_to_signal_us) {
            report.fail("feed-to-signal latency threshold breached: " + session.session_id);
        }
        const uint64_t order_calls = session.gateway_ops > 0 ? session.gateway_ops : session.metrics.orders;
        if (avg_latency(session.metrics.oms_us, std::max<uint64_t>(1, order_calls)) >
            cfg.max_signal_to_order_us) {
            report.warnings.push_back("in-process signal-to-order above " +
                                      std::to_string(cfg.max_signal_to_order_us) + " us: " + session.session_id);
        }
        if (session.broker_ack_samples == 0) {
            report.fail("no sandbox broker ack recorded: " + session.session_id);
        } else if (cfg.max_broker_ack_us > 0 && session.broker_ack_max_us > cfg.max_broker_ack_us) {
            report.fail("broker ack over limit (" + std::to_string(session.broker_ack_max_us) + " us): " +
                        session.session_id);
        }
    }
    report.passed = report.failures.empty();
    return report;
}

inline bool append_upstox_paper_session_manifest(
    const std::filesystem::path& path,
    const UpstoxPaperSessionResult& session) {
    std::error_code ec;
    std::filesystem::create_directories(path.parent_path(), ec);
    std::ofstream out(path, std::ios::app);
    if (!out.is_open()) return false;
    nlohmann::json j = {
        {"session_id", session.session_id},
        {"duration_seconds", session.duration_seconds},
        {"crashed", session.crashed},
        {"reconnect_test_passed", session.reconnect_test_passed},
        {"token_valid_through_session", session.token_valid_through_session},
        {"risk_tests_passed", session.risk_tests_passed},
        {"pnl_reconciled", session.pnl_reconciled},
        {"kill_switch_us", session.kill_switch_us},
        {"messages", session.metrics.messages},
        {"orders", session.metrics.orders},
        {"fills", session.metrics.fills},
        {"feed_to_signal_us", session.metrics.feed_to_signal_us},
        {"signal_to_order_us", session.metrics.oms_us},
        {"gateway_ops", session.gateway_ops},
        {"broker_ack_samples", session.broker_ack_samples},
        {"broker_ack_max_us", session.broker_ack_max_us}
    };
    out << j.dump() << "\n";
    return true;
}

inline std::vector<UpstoxPaperSessionResult> load_upstox_paper_session_manifest(
    const std::filesystem::path& path) {
    std::vector<UpstoxPaperSessionResult> sessions;
    std::ifstream in(path);
    if (!in.is_open()) return sessions;
    std::string line;
    while (std::getline(in, line)) {
        if (line.empty()) continue;
        const auto j = nlohmann::json::parse(line, nullptr, false);
        if (!j.is_object()) continue;
        UpstoxPaperSessionResult session;
        session.session_id = j.value("session_id", "");
        session.duration_seconds = j.value("duration_seconds", 0ULL);
        session.crashed = j.value("crashed", true);
        session.reconnect_test_passed = j.value("reconnect_test_passed", false);
        session.token_valid_through_session = j.value("token_valid_through_session", false);
        session.risk_tests_passed = j.value("risk_tests_passed", false);
        session.pnl_reconciled = j.value("pnl_reconciled", false);
        session.kill_switch_us = j.value("kill_switch_us", 0ULL);
        session.metrics.messages = j.value("messages", 0ULL);
        session.metrics.orders = j.value("orders", 0ULL);
        session.metrics.fills = j.value("fills", 0ULL);
        session.metrics.feed_to_signal_us = j.value("feed_to_signal_us", 0ULL);
        session.metrics.oms_us = j.value("signal_to_order_us", 0ULL);
        session.gateway_ops = j.value("gateway_ops", 0ULL);
        session.broker_ack_samples = j.value("broker_ack_samples", 0ULL);
        session.broker_ack_max_us = j.value("broker_ack_max_us", 0ULL);
        sessions.push_back(session);
    }
    return sessions;
}

} // namespace hft::prod

#endif // EVENT_STREET_SIMULATION_PAPER_TRADING_UPSTOX_PAPER_VALIDATION_H
