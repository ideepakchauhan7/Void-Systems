// ============================================================================
// File: infrastructure/config/config.h
// Purpose: Single-source production-paper configuration loader and safe runtime reloader.
// ============================================================================

#ifndef EVENT_STREET_INFRASTRUCTURE_CONFIG_CONFIG_H
#define EVENT_STREET_INFRASTRUCTURE_CONFIG_CONFIG_H

#include "apps/trading-core/engine/types.h"
#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <initializer_list>
#include <mutex>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string>
#include <system_error>
#include <unordered_map>
#include <utility>
#include <vector>

namespace hft::prod {

struct ProdConfig {
    bool paper_trade = true;
    std::string mode = "paper";
    std::string symbol = "NSE_FO|SIM_NIFTY";
    PriceTicks tick_size = kDefaultTickPaise;
    Quantity order_qty = 75;
    Quantity max_single_order_qty = 300;
    Quantity max_position_qty = 600;
    size_t max_open_orders = 8;
    NotionalPaise max_order_value_paise = 50000000;
    NotionalPaise max_gross_exposure_paise = 200000000;
    NotionalPaise max_symbol_notional_paise = 100000000;
    NotionalPaise daily_loss_limit_paise = 1500000;
    uint64_t max_position_holding_time_sec = 0;
    int price_sanity_bps = 500;
    double min_fill_rate = 0.05;
    double paper_fill_rate = 1.0;
    bool paper_fill_on_ltp = true;
    bool paper_limit_fill_requires_price_through = true;
    int paper_market_slippage_bps = 0;
    bool use_live_feed = false;
    bool enable_live_execution = false;
    bool execution_reports_enabled = false;
    size_t live_max_messages = 200;
    int cpu_core = -1;
    size_t order_book_depth = kBookDepth;
    int quote_spread_ticks = 2;
    int inventory_skew_ticks = 1;
    std::string active_strategy = "observe_only";
    // MFT-143: basket file for the paper-only basket_replay diagnostic (restart-only).
    std::filesystem::path basket_replay_path;
    // MFT-152 (ADR 0002): strategy name -> "intraday" | "portfolio". Absent or
    // any other value means intraday, the restrictive default. Deliberately
    // NOT in apply_hot_reload_safe_fields: switching a strategy's profile while
    // it holds positions would strand them, so it takes a restart.
    std::unordered_map<std::string, std::string> execution_profiles;
    bool observe_only = false;
    uint64_t quote_cooldown_ms = 0;
    uint64_t max_fills_per_minute = 0;
    double option_mm_low_iv = 0.14;
    double option_mm_high_iv = 0.28;
    int option_mm_base_spread_ticks = 2;
    int option_mm_wide_spread_ticks = 6;
    Quantity option_mm_hedge_threshold_qty = 75;
    std::string option_mm_futures_symbol = "NSE_FO|NIFTY_FUT";
    int option_mm_expiry_exit_minutes = 15;
    double cash_fut_entry_buffer_bps = 8.0;
    double cash_fut_exit_bps = 2.0;
    double cash_fut_cost_bps = 4.0;
    double cash_fut_carry_bps = 6.0;
    std::string cash_fut_cash_symbol = "NSE_EQ|INE002A01018";
    std::string cash_fut_future_symbol = "NSE_FO|RELIANCE_FUT";
    double index_arb_threshold_bps = 5.0;
    std::string index_arb_etf_symbol = "NSE_EQ|NIFTYBEES";
    std::vector<std::string> index_arb_constituents;
    std::vector<double> index_arb_weights;
    size_t momentum_vwap_period = 256;
    size_t momentum_volume_period = 256;
    double momentum_volume_surge = 2.0;
    double momentum_target_bps = 30.0;
    double momentum_stop_bps = 15.0;
    int momentum_open_window_minutes = 90;
    int momentum_close_window_minutes = 60;
    std::filesystem::path stat_arb_pairs_path = "research/data/analytics/pairs.csv";
    size_t stat_arb_window = 256;
    double stat_arb_entry_z = 2.0;
    double stat_arb_exit_z = 0.5;
    double stat_arb_stop_z = 3.5;
    bool stat_arb_paper_single_symbol_validation = false;
    bool stat_arb_replay_fill_validation = false;
    int backtest_slippage_bps = 2;
    // Negative = the canonical rate for the backtest's instrument class
    // (india_transaction_costs.h). A pin applies to both sides, so a fixed STT
    // pin charges intraday buys a tax they never pay (MFT-232).
    double backtest_stt_bps = -1.0;
    double backtest_exchange_bps = -1.0;
    double backtest_sebi_bps = -1.0;
    std::filesystem::path backtest_output_dir = "research/data/analytics/backtests";
    std::filesystem::path optimizer_grid_path = "research/backtesting/optimizer/default_grid.json";
    std::filesystem::path optimizer_output_dir = "research/data/analytics/optimizer";
    bool optimizer_write_back = false;
    std::string report_email_to;
    std::string smtp_url;
    std::string smtp_username;
    std::string smtp_password_env = "VOID_SYSTEMS_SMTP_PASSWORD";
    int heartbeat_timeout_ms = 15000;
    // MFT-007: wall-clock age of the last accepted market-data tick before
    // the engine pauses new trading activity. This is separate from the
    // websocket heartbeat timeout because heartbeats do not update books.
    uint64_t feed_staleness_timeout_ms = 15000;
    int max_reconnect_attempts = 5;
    bool upstox_sandbox = true;
    // MFT-129: in PAPER mode, also place (then cancel) each accepted order on the Upstox
    // sandbox to measure the broker's ack/reject/rate-limit behaviour. Paper stays
    // authoritative. Every sandbox call (place and cancel) is paced to this rate.
    bool sandbox_shadow_orders = false;
    uint64_t sandbox_shadow_calls_per_second = 4;
    std::string upstox_market_data_mode = "full";
    std::string upstox_order_base_url = "https://api-hft.upstox.com/v3";
    std::string upstox_account_base_url = "https://api.upstox.com";
    std::filesystem::path upstox_token_file = "runtime/upstox_token.enc";
    std::filesystem::path upstox_instrument_cache_dir = "runtime/reference_data/upstox";
    std::string upstox_product = "I";
    double upstox_required_margin_multiplier = 1.10;
    NotionalPaise upstox_min_available_margin_paise = 0;
    bool upstox_slice_orders = true;
    int upstox_market_protection = 0;
    bool upstox_is_amo = false;
    // MFT-122: sent as the X-Algo-Name order header when non-empty; omitted
    // entirely when empty (no registered algo name issued yet -- MFT-094).
    std::string upstox_algo_name;
    bool pre_resolve_dns = true;
    int dns_cache_ttl_sec = 600;
    // MFT-122: optional egress proxy / static-IP mechanism for Upstox REST
    // calls (curl CURLOPT_PROXY). Empty means direct connection.
    std::string network_egress_proxy_url;
    int socket_busy_poll_us = 50;
    int socket_receive_buffer_bytes = 1 * 1024 * 1024;
    bool tcp_quick_ack = true;
    bool enforce_india_market_hours = false;
    bool auto_eod_flatten = true;
    bool auto_intraday_squareoff = true;
    int session_time_override_seconds = -1;
    std::string session_date_override;
    std::filesystem::path holiday_calendar_path = "research/data/universe/nse_holidays.json";
    int equity_circuit_limit_bps = 2000;
    int index_circuit_limit_bps = 1000;
    Quantity fo_client_position_limit_qty = 1800;
    Quantity default_fo_lot_size = 25;
    bool enforce_fo_lot_size = true;
    NotionalPaise brokerage_per_executed_order_paise = 2000;
    bool previous_day_pnl_reconciled = false;
    bool allow_live_start_with_open_positions = false;
    uint64_t startup_min_disk_free_bytes = 10ULL * 1024ULL * 1024ULL * 1024ULL;
    bool startup_require_ntp_sync = true;
    bool startup_require_cpu_pinning = true;
    bool startup_require_websocket_tick = true;
    bool startup_require_profile_ping = true;
    size_t paper_validation_required_sessions = 5;
    uint64_t paper_validation_min_session_seconds = 22500;
    uint64_t paper_validation_feed_to_signal_us = 500;
    uint64_t paper_validation_signal_to_order_us = 1000;
    uint64_t paper_validation_broker_ack_us = 0;  // 0 = not set: MFT-102 validation fails (MFT-140)
    uint64_t paper_validation_kill_switch_us = 100000;
    uint64_t max_orders_per_second = 15;
    uint64_t burst_orders = 10;
    double soft_limit_ratio = 0.80;
    bool market_data_recording_enabled = false;
    std::filesystem::path market_data_recording_dir = "research/data/market_data/live_ticks";
    std::filesystem::path kill_switch_flag_path = "runtime/kill_switch.flag";
    std::filesystem::path heartbeat_path = "/tmp/trading_heartbeat";
    // MFT-024: the broker-facing order sequence -- see
    // core/oms/order_manager.h::enable_persisted_order_sequence() and
    // docs/mft_readiness/core_edit_authorizations/mft-024.md.
    std::filesystem::path order_sequence_path = "runtime/order_sequence.dat";
    // MFT-152 step 4 (ADR 0002): limits for delivery positions under a
    // "portfolio" execution profile. 0 = not configured, which FAILS CLOSED:
    // every Delivery intent is rejected. Values only by MFT-046 record
    // (docs/mft_readiness/evidence/mft-046-portfolio-limits-2026-09-26.md).
    // Not hot-reloadable: a restart re-reads them with the persisted state.
    double portfolio_capital_inr = 0.0;
    double portfolio_max_drawdown_pct = 0.0;
    double portfolio_max_day_loss_pct = 0.0;
    std::filesystem::path portfolio_state_path = "runtime/portfolio_risk_state.json";
    // MFT-152 step 5: release rate of a portfolio book's delivery orders,
    // clamped 1..400 (the broker allows 500/min across all orders).
    uint64_t portfolio_orders_per_minute = 60;
    // MFT-158: share caps for Delivery orders and positions, in place of
    // max_single_order_qty / max_position_qty (sized for intraday). The rupee
    // caps still bind. 0 = unset = the global caps apply. Values by MFT-046
    // record (docs/mft_readiness/evidence/mft-158-2026-09-26.md). Restart-only.
    Quantity portfolio_max_single_order_qty = 0;
    Quantity portfolio_max_position_qty = 0;
    // MFT-050: append-only audit trail; every AuditEvent is written here as
    // a JSONL line by OrderManager::append_audit_locked when persistence is
    // enabled at startup.
    std::filesystem::path audit_trail_path = "runtime/audit_trail.jsonl";
    // MFT-063: durable write-ahead record, appended before OMS/P&L state.
    std::filesystem::path order_fill_journal_path = "runtime/order_fill_journal.jsonl";
    size_t duration_sec = 0;
    int health_port = 0;
    std::vector<std::string> instrument_keys;
    std::filesystem::path log_dir = "logs";
    std::filesystem::path metrics_path = "logs/metrics.csv";
    std::filesystem::path replay_path;
    std::filesystem::path config_path;
};

inline bool parse_bool_text(std::string_view value, bool fallback) {
    if (value == "1" || value == "true" || value == "TRUE" || value == "yes" || value == "YES") return true;
    if (value == "0" || value == "false" || value == "FALSE" || value == "no" || value == "NO") return false;
    return fallback;
}

// MFT-037: fails closed rather than open. This used to return a
// default-constructed ProdConfig on a missing or unparseable file, and the
// struct defaults above are LOOSER than any real config.yaml on this desk
// (e.g. max_order_value_paise defaults to Rs 500,000 against a configured
// Rs 50,000) -- a YAML typo silently produced a 10x wider fat-finger limit
// with no error anywhere. Every production entry point that calls this
// (core/engine/main.cpp, simulation/backtester/main.cpp,
// simulation/optimizer/main.cpp) already wraps its startup config load in a
// top-level try/catch that reports the error and exits non-zero -- verified
// by reading each one, not assumed -- so throwing here converts silent
// under-protection into a loud refusal to start. The one caller that did NOT
// already handle an exception was the hot-reload path
// (ConfigReloader::reload_if_changed_locked, below): that is fixed alongside
// this so a malformed edit to a live engine's config.yaml is safely rejected
// -- keeps running on the last-known-good config -- rather than crashing the
// hot-reload check that runs roughly once a second.
inline ProdConfig load_config(const std::filesystem::path& path) {
    ProdConfig cfg;
    cfg.config_path = path;
    std::ifstream file(path);
    if (!file.is_open()) {
        throw std::runtime_error("config file could not be opened: " + path.string());
    }

    nlohmann::json j;
    try {
        file >> j;
    } catch (const std::exception& e) {
        throw std::runtime_error("config file is not valid JSON: " + path.string() + " (" + e.what() + ")");
    }

    const bool has_mode = j.contains("mode") && j["mode"].is_string();
    cfg.mode = j.value("mode", cfg.mode);
    cfg.paper_trade = cfg.mode != "live";
    if (!has_mode) {
        cfg.paper_trade = j.value("paper_trade", j.value("PAPER_TRADE", cfg.paper_trade));
        cfg.mode = cfg.paper_trade ? "paper" : "live";
    }
    cfg.symbol = j.value("symbol", cfg.symbol);
    cfg.tick_size = rupees_to_paise(j.value("tick_size", 0.05));
    cfg.order_qty = j.value("order_qty", cfg.order_qty);
    cfg.max_single_order_qty = j.value("max_single_order_qty", j.value("max_order_qty", cfg.max_single_order_qty));
    cfg.max_position_qty = j.value("max_position_qty", cfg.max_position_qty);
    cfg.max_open_orders = j.value("max_open_orders", cfg.max_open_orders);
    cfg.max_order_value_paise = rupees_to_paise(j.value("max_order_value", 500000.0));
    cfg.max_gross_exposure_paise = rupees_to_paise(j.value("max_gross_exposure", 2000000.0));
    cfg.max_symbol_notional_paise = rupees_to_paise(
        j.value("max_symbol_notional", j.value("max_position_notional", paise_to_rupees(cfg.max_symbol_notional_paise))));
    cfg.daily_loss_limit_paise = rupees_to_paise(j.value("daily_loss_limit", 15000.0));
    cfg.max_position_holding_time_sec = j.value("max_position_holding_time_sec", cfg.max_position_holding_time_sec);
    cfg.price_sanity_bps = j.value("price_sanity_bps", cfg.price_sanity_bps);
    cfg.min_fill_rate = j.value("min_fill_rate", cfg.min_fill_rate);
    cfg.paper_fill_rate = j.value("paper_fill_rate", cfg.paper_fill_rate);
    cfg.paper_fill_on_ltp = j.value("paper_fill_on_ltp", cfg.paper_fill_on_ltp);
    cfg.paper_limit_fill_requires_price_through =
        j.value("paper_limit_fill_requires_price_through", cfg.paper_limit_fill_requires_price_through);
    cfg.paper_market_slippage_bps = j.value("paper_market_slippage_bps", cfg.paper_market_slippage_bps);
    cfg.use_live_feed = j.value("use_live_feed", cfg.use_live_feed);
    cfg.enable_live_execution = j.value("enable_live_execution", cfg.enable_live_execution);
    cfg.execution_reports_enabled = j.value("execution_reports_enabled", cfg.execution_reports_enabled);
    cfg.live_max_messages = j.value("live_max_messages", cfg.live_max_messages);
    cfg.cpu_core = j.value("cpu_core", cfg.cpu_core);
    cfg.order_book_depth = j.value("order_book_depth", cfg.order_book_depth);
    cfg.quote_spread_ticks = j.value("quote_spread_ticks", cfg.quote_spread_ticks);
    cfg.inventory_skew_ticks = j.value("inventory_skew_ticks", cfg.inventory_skew_ticks);
    cfg.active_strategy = j.value("active_strategy", cfg.active_strategy);
    cfg.basket_replay_path = j.value("basket_replay_path", cfg.basket_replay_path.string());
    if (const auto it = j.find("execution_profiles"); it != j.end() && it->is_object()) {
        for (const auto& [name, value] : it->items()) {
            if (value.is_string() && (value == "intraday" || value == "portfolio")) {
                cfg.execution_profiles[name] = value.get<std::string>();
            }
        }
    }
    cfg.observe_only = j.value("observe_only", cfg.observe_only);
    cfg.quote_cooldown_ms = j.value("quote_cooldown_ms", cfg.quote_cooldown_ms);
    cfg.max_fills_per_minute = j.value("max_fills_per_minute", cfg.max_fills_per_minute);
    cfg.option_mm_low_iv = j.value("option_mm_low_iv", cfg.option_mm_low_iv);
    cfg.option_mm_high_iv = j.value("option_mm_high_iv", cfg.option_mm_high_iv);
    cfg.option_mm_base_spread_ticks = j.value("option_mm_base_spread_ticks", cfg.option_mm_base_spread_ticks);
    cfg.option_mm_wide_spread_ticks = j.value("option_mm_wide_spread_ticks", cfg.option_mm_wide_spread_ticks);
    cfg.option_mm_hedge_threshold_qty = j.value("option_mm_hedge_threshold_qty", cfg.option_mm_hedge_threshold_qty);
    cfg.option_mm_futures_symbol = j.value("option_mm_futures_symbol", cfg.option_mm_futures_symbol);
    cfg.option_mm_expiry_exit_minutes = j.value("option_mm_expiry_exit_minutes", cfg.option_mm_expiry_exit_minutes);
    cfg.cash_fut_entry_buffer_bps = j.value("cash_fut_entry_buffer_bps", cfg.cash_fut_entry_buffer_bps);
    cfg.cash_fut_exit_bps = j.value("cash_fut_exit_bps", cfg.cash_fut_exit_bps);
    cfg.cash_fut_cost_bps = j.value("cash_fut_cost_bps", cfg.cash_fut_cost_bps);
    cfg.cash_fut_carry_bps = j.value("cash_fut_carry_bps", cfg.cash_fut_carry_bps);
    cfg.cash_fut_cash_symbol = j.value("cash_fut_cash_symbol", cfg.cash_fut_cash_symbol);
    cfg.cash_fut_future_symbol = j.value("cash_fut_future_symbol", cfg.cash_fut_future_symbol);
    cfg.index_arb_threshold_bps = j.value("index_arb_threshold_bps", cfg.index_arb_threshold_bps);
    cfg.index_arb_etf_symbol = j.value("index_arb_etf_symbol", cfg.index_arb_etf_symbol);
    if (j.contains("index_arb_constituents") && j["index_arb_constituents"].is_array()) {
        cfg.index_arb_constituents.clear();
        for (const auto& item : j["index_arb_constituents"]) {
            if (item.is_string()) cfg.index_arb_constituents.push_back(item.get<std::string>());
        }
    }
    if (j.contains("index_arb_weights") && j["index_arb_weights"].is_array()) {
        cfg.index_arb_weights.clear();
        for (const auto& item : j["index_arb_weights"]) {
            if (item.is_number()) cfg.index_arb_weights.push_back(item.get<double>());
        }
    }
    cfg.momentum_vwap_period = j.value("momentum_vwap_period", cfg.momentum_vwap_period);
    cfg.momentum_volume_period = j.value("momentum_volume_period", cfg.momentum_volume_period);
    cfg.momentum_volume_surge = j.value("momentum_volume_surge", cfg.momentum_volume_surge);
    cfg.momentum_target_bps = j.value("momentum_target_bps", cfg.momentum_target_bps);
    cfg.momentum_stop_bps = j.value("momentum_stop_bps", cfg.momentum_stop_bps);
    cfg.momentum_open_window_minutes = j.value("momentum_open_window_minutes", cfg.momentum_open_window_minutes);
    cfg.momentum_close_window_minutes = j.value("momentum_close_window_minutes", cfg.momentum_close_window_minutes);
    cfg.stat_arb_pairs_path = j.value("stat_arb_pairs_path", cfg.stat_arb_pairs_path.string());
    cfg.stat_arb_window = j.value("stat_arb_window", cfg.stat_arb_window);
    cfg.stat_arb_entry_z = j.value("stat_arb_entry_z", cfg.stat_arb_entry_z);
    cfg.stat_arb_exit_z = j.value("stat_arb_exit_z", cfg.stat_arb_exit_z);
    cfg.stat_arb_stop_z = j.value("stat_arb_stop_z", cfg.stat_arb_stop_z);
    cfg.stat_arb_paper_single_symbol_validation =
        j.value("stat_arb_paper_single_symbol_validation", cfg.stat_arb_paper_single_symbol_validation);
    cfg.stat_arb_replay_fill_validation = j.value("stat_arb_replay_fill_validation", cfg.stat_arb_replay_fill_validation);
    cfg.backtest_slippage_bps = j.value("backtest_slippage_bps", cfg.backtest_slippage_bps);
    cfg.backtest_stt_bps = j.value("backtest_stt_bps", cfg.backtest_stt_bps);
    cfg.backtest_exchange_bps = j.value("backtest_exchange_bps", cfg.backtest_exchange_bps);
    cfg.backtest_sebi_bps = j.value("backtest_sebi_bps", cfg.backtest_sebi_bps);
    cfg.backtest_output_dir = j.value("backtest_output_dir", cfg.backtest_output_dir.string());
    cfg.optimizer_grid_path = j.value("optimizer_grid_path", cfg.optimizer_grid_path.string());
    cfg.optimizer_output_dir = j.value("optimizer_output_dir", cfg.optimizer_output_dir.string());
    cfg.optimizer_write_back = j.value("optimizer_write_back", cfg.optimizer_write_back);
    cfg.report_email_to = j.value("report_email_to", cfg.report_email_to);
    cfg.smtp_url = j.value("smtp_url", cfg.smtp_url);
    cfg.smtp_username = j.value("smtp_username", cfg.smtp_username);
    cfg.smtp_password_env = j.value("smtp_password_env", cfg.smtp_password_env);
    cfg.heartbeat_timeout_ms = j.value("heartbeat_timeout_ms", cfg.heartbeat_timeout_ms);
    cfg.feed_staleness_timeout_ms = j.value("feed_staleness_timeout_ms", cfg.feed_staleness_timeout_ms);
    cfg.max_reconnect_attempts = j.value("max_reconnect_attempts", cfg.max_reconnect_attempts);
    cfg.upstox_sandbox = j.value("upstox_sandbox", cfg.upstox_sandbox);
    cfg.sandbox_shadow_orders = j.value("sandbox_shadow_orders", cfg.sandbox_shadow_orders);
    cfg.sandbox_shadow_calls_per_second = j.value("sandbox_shadow_calls_per_second", cfg.sandbox_shadow_calls_per_second);
    cfg.upstox_market_data_mode = j.value("upstox_market_data_mode", cfg.upstox_market_data_mode);
    cfg.upstox_order_base_url = j.value("upstox_order_base_url", cfg.upstox_order_base_url);
    cfg.upstox_account_base_url = j.value("upstox_account_base_url", cfg.upstox_account_base_url);
    cfg.upstox_token_file = j.value("upstox_token_file", cfg.upstox_token_file.string());
    cfg.upstox_instrument_cache_dir = j.value("upstox_instrument_cache_dir", cfg.upstox_instrument_cache_dir.string());
    cfg.upstox_product = j.value("upstox_product", cfg.upstox_product);
    cfg.upstox_required_margin_multiplier = j.value("upstox_required_margin_multiplier", cfg.upstox_required_margin_multiplier);
    cfg.upstox_min_available_margin_paise = rupees_to_paise(j.value("upstox_min_available_margin", 0.0));
    cfg.upstox_slice_orders = j.value("upstox_slice_orders", cfg.upstox_slice_orders);
    cfg.upstox_market_protection = j.value("upstox_market_protection", cfg.upstox_market_protection);
    cfg.upstox_is_amo = j.value("upstox_is_amo", cfg.upstox_is_amo);
    cfg.upstox_algo_name = j.value("upstox_algo_name", cfg.upstox_algo_name);
    cfg.pre_resolve_dns = j.value("pre_resolve_dns", cfg.pre_resolve_dns);
    cfg.dns_cache_ttl_sec = j.value("dns_cache_ttl_sec", cfg.dns_cache_ttl_sec);
    cfg.network_egress_proxy_url = j.value("network_egress_proxy_url", cfg.network_egress_proxy_url);
    cfg.socket_busy_poll_us = j.value("socket_busy_poll_us", cfg.socket_busy_poll_us);
    cfg.socket_receive_buffer_bytes = j.value("socket_receive_buffer_bytes", cfg.socket_receive_buffer_bytes);
    cfg.tcp_quick_ack = j.value("tcp_quick_ack", cfg.tcp_quick_ack);
    cfg.enforce_india_market_hours = j.value("enforce_india_market_hours", cfg.enforce_india_market_hours);
    cfg.auto_eod_flatten = j.value("auto_eod_flatten", cfg.auto_eod_flatten);
    cfg.auto_intraday_squareoff = j.value("auto_intraday_squareoff", cfg.auto_intraday_squareoff);
    cfg.session_time_override_seconds = j.value("session_time_override_seconds", cfg.session_time_override_seconds);
    cfg.session_date_override = j.value("session_date_override", cfg.session_date_override);
    cfg.holiday_calendar_path = j.value("holiday_calendar_path", cfg.holiday_calendar_path.string());
    cfg.equity_circuit_limit_bps = j.value("equity_circuit_limit_bps", cfg.equity_circuit_limit_bps);
    cfg.index_circuit_limit_bps = j.value("index_circuit_limit_bps", cfg.index_circuit_limit_bps);
    cfg.fo_client_position_limit_qty = j.value("fo_client_position_limit_qty", cfg.fo_client_position_limit_qty);
    cfg.default_fo_lot_size = j.value("default_fo_lot_size", cfg.default_fo_lot_size);
    cfg.enforce_fo_lot_size = j.value("enforce_fo_lot_size", cfg.enforce_fo_lot_size);
    cfg.brokerage_per_executed_order_paise = rupees_to_paise(j.value("brokerage_per_executed_order", 20.0));
    cfg.previous_day_pnl_reconciled = j.value("previous_day_pnl_reconciled", cfg.previous_day_pnl_reconciled);
    cfg.allow_live_start_with_open_positions = j.value("allow_live_start_with_open_positions", cfg.allow_live_start_with_open_positions);
    cfg.startup_min_disk_free_bytes = j.value("startup_min_disk_free_bytes", cfg.startup_min_disk_free_bytes);
    cfg.startup_require_ntp_sync = j.value("startup_require_ntp_sync", cfg.startup_require_ntp_sync);
    cfg.startup_require_cpu_pinning = j.value("startup_require_cpu_pinning", cfg.startup_require_cpu_pinning);
    cfg.startup_require_websocket_tick = j.value("startup_require_websocket_tick", cfg.startup_require_websocket_tick);
    cfg.startup_require_profile_ping = j.value("startup_require_profile_ping", cfg.startup_require_profile_ping);
    cfg.paper_validation_required_sessions = j.value("paper_validation_required_sessions", cfg.paper_validation_required_sessions);
    cfg.paper_validation_min_session_seconds = j.value("paper_validation_min_session_seconds", cfg.paper_validation_min_session_seconds);
    cfg.paper_validation_feed_to_signal_us = j.value("paper_validation_feed_to_signal_us", cfg.paper_validation_feed_to_signal_us);
    cfg.paper_validation_signal_to_order_us = j.value("paper_validation_signal_to_order_us", cfg.paper_validation_signal_to_order_us);
    cfg.paper_validation_broker_ack_us = j.value("paper_validation_broker_ack_us", cfg.paper_validation_broker_ack_us);
    cfg.paper_validation_kill_switch_us = j.value("paper_validation_kill_switch_us", cfg.paper_validation_kill_switch_us);
    cfg.max_orders_per_second = j.value("max_orders_per_second", cfg.max_orders_per_second);
    cfg.burst_orders = j.value("burst_orders", cfg.burst_orders);
    cfg.soft_limit_ratio = j.value("soft_limit_ratio", cfg.soft_limit_ratio);
    cfg.market_data_recording_enabled = j.value("market_data_recording_enabled", cfg.market_data_recording_enabled);
    cfg.market_data_recording_dir = j.value("market_data_recording_dir", cfg.market_data_recording_dir.string());
    cfg.kill_switch_flag_path = j.value("kill_switch_flag_path", cfg.kill_switch_flag_path.string());
    cfg.heartbeat_path = j.value("heartbeat_path", cfg.heartbeat_path.string());
    cfg.order_sequence_path = j.value("order_sequence_path", cfg.order_sequence_path.string());
    cfg.portfolio_capital_inr = std::max(0.0, j.value("portfolio_capital_inr", cfg.portfolio_capital_inr));
    cfg.portfolio_max_drawdown_pct = std::clamp(j.value("portfolio_max_drawdown_pct", cfg.portfolio_max_drawdown_pct), 0.0, 100.0);
    cfg.portfolio_max_day_loss_pct = std::clamp(j.value("portfolio_max_day_loss_pct", cfg.portfolio_max_day_loss_pct), 0.0, 100.0);
    cfg.portfolio_state_path = j.value("portfolio_state_path", cfg.portfolio_state_path.string());
    cfg.portfolio_orders_per_minute = std::clamp<uint64_t>(j.value("portfolio_orders_per_minute", cfg.portfolio_orders_per_minute), 1, 400);
    cfg.portfolio_max_single_order_qty = std::max<Quantity>(0, j.value("portfolio_max_single_order_qty", cfg.portfolio_max_single_order_qty));
    cfg.portfolio_max_position_qty = std::max<Quantity>(0, j.value("portfolio_max_position_qty", cfg.portfolio_max_position_qty));
    cfg.audit_trail_path = j.value("audit_trail_path", cfg.audit_trail_path.string());
    cfg.order_fill_journal_path = j.value("order_fill_journal_path", cfg.order_fill_journal_path.string());
    cfg.duration_sec = j.value("duration_sec", cfg.duration_sec);
    cfg.health_port = j.value("health_port", cfg.health_port);

    if (j.contains("instrument_keys") && j["instrument_keys"].is_array()) {
        cfg.instrument_keys.clear();
        for (const auto& item : j["instrument_keys"]) {
            if (item.is_string()) cfg.instrument_keys.push_back(item.get<std::string>());
        }
    }
    if (cfg.instrument_keys.empty()) cfg.instrument_keys.push_back(cfg.symbol);

    cfg.log_dir = j.value("log_dir", cfg.log_dir.string());
    cfg.metrics_path = j.value("metrics_path", cfg.metrics_path.string());
    cfg.replay_path = j.value("replay_path", cfg.replay_path.string());

    if (cfg.tick_size <= 0) cfg.tick_size = kDefaultTickPaise;
    if (cfg.order_qty <= 0) cfg.order_qty = 1;
    if (cfg.max_single_order_qty <= 0) cfg.max_single_order_qty = cfg.order_qty;
    if (cfg.max_position_qty <= 0) cfg.max_position_qty = cfg.max_single_order_qty;
    cfg.max_open_orders = std::max<size_t>(1, cfg.max_open_orders);
    cfg.order_book_depth = std::min<size_t>(std::max<size_t>(1, cfg.order_book_depth), kBookDepth);
    cfg.quote_spread_ticks = std::max(1, cfg.quote_spread_ticks);
    cfg.inventory_skew_ticks = std::max(0, cfg.inventory_skew_ticks);
    cfg.option_mm_low_iv = std::clamp(cfg.option_mm_low_iv, 0.01, 5.0);
    cfg.option_mm_high_iv = std::max(cfg.option_mm_low_iv, std::clamp(cfg.option_mm_high_iv, 0.01, 5.0));
    cfg.option_mm_base_spread_ticks = std::max(1, cfg.option_mm_base_spread_ticks);
    cfg.option_mm_wide_spread_ticks = std::max(cfg.option_mm_base_spread_ticks, cfg.option_mm_wide_spread_ticks);
    cfg.option_mm_hedge_threshold_qty = std::max<Quantity>(1, cfg.option_mm_hedge_threshold_qty);
    cfg.option_mm_expiry_exit_minutes = std::max(1, cfg.option_mm_expiry_exit_minutes);
    cfg.cash_fut_entry_buffer_bps = std::max(0.0, cfg.cash_fut_entry_buffer_bps);
    cfg.cash_fut_exit_bps = std::max(0.0, cfg.cash_fut_exit_bps);
    cfg.cash_fut_cost_bps = std::max(0.0, cfg.cash_fut_cost_bps);
    cfg.index_arb_threshold_bps = std::max(0.0, cfg.index_arb_threshold_bps);
    cfg.momentum_vwap_period = std::max<size_t>(1, cfg.momentum_vwap_period);
    cfg.momentum_volume_period = std::max<size_t>(1, cfg.momentum_volume_period);
    cfg.momentum_volume_surge = std::max(1.0, cfg.momentum_volume_surge);
    cfg.momentum_target_bps = std::max(1.0, cfg.momentum_target_bps);
    cfg.momentum_stop_bps = std::max(1.0, cfg.momentum_stop_bps);
    cfg.stat_arb_window = std::max<size_t>(2, cfg.stat_arb_window);
    cfg.stat_arb_entry_z = std::max(0.1, cfg.stat_arb_entry_z);
    cfg.stat_arb_exit_z = std::clamp(cfg.stat_arb_exit_z, 0.0, cfg.stat_arb_entry_z);
    cfg.stat_arb_stop_z = std::max(cfg.stat_arb_entry_z, cfg.stat_arb_stop_z);
    cfg.backtest_slippage_bps = std::clamp(cfg.backtest_slippage_bps, 0, 1000);
    for (double* bps : {&cfg.backtest_stt_bps, &cfg.backtest_exchange_bps, &cfg.backtest_sebi_bps}) {
        if (*bps < 0.0) *bps = -1.0;  // canonical rate, not a zero-cost pin
    }
    cfg.heartbeat_timeout_ms = std::max(1000, cfg.heartbeat_timeout_ms);
    cfg.feed_staleness_timeout_ms = std::max<uint64_t>(100, cfg.feed_staleness_timeout_ms);
    cfg.max_reconnect_attempts = std::max(1, cfg.max_reconnect_attempts);
    if (cfg.upstox_market_data_mode != "ltpc" && cfg.upstox_market_data_mode != "full" &&
        cfg.upstox_market_data_mode != "full_d30" && cfg.upstox_market_data_mode != "option_greeks") {
        cfg.upstox_market_data_mode = "full";
    }
    if (cfg.upstox_product.empty()) cfg.upstox_product = "I";
    cfg.upstox_required_margin_multiplier = std::clamp(cfg.upstox_required_margin_multiplier, 1.0, 10.0);
    cfg.upstox_market_protection = std::clamp(cfg.upstox_market_protection, -1, 25);
    cfg.dns_cache_ttl_sec = std::clamp(cfg.dns_cache_ttl_sec, 1, 86400);
    cfg.socket_busy_poll_us = std::clamp(cfg.socket_busy_poll_us, 0, 1000000);
    cfg.socket_receive_buffer_bytes = std::clamp(cfg.socket_receive_buffer_bytes, 64 * 1024, 8 * 1024 * 1024);
    cfg.session_time_override_seconds = std::clamp(cfg.session_time_override_seconds, -1, 24 * 3600 - 1);
    cfg.equity_circuit_limit_bps = std::clamp(cfg.equity_circuit_limit_bps, 1, 10000);
    cfg.index_circuit_limit_bps = std::clamp(cfg.index_circuit_limit_bps, 1, 10000);
    if (cfg.fo_client_position_limit_qty <= 0) cfg.fo_client_position_limit_qty = cfg.max_position_qty;
    if (cfg.default_fo_lot_size <= 0) cfg.default_fo_lot_size = 1;
    if (cfg.brokerage_per_executed_order_paise < 0) cfg.brokerage_per_executed_order_paise = 0;
    cfg.startup_min_disk_free_bytes = std::max<uint64_t>(1, cfg.startup_min_disk_free_bytes);
    cfg.paper_validation_required_sessions = std::max<size_t>(1, cfg.paper_validation_required_sessions);
    cfg.paper_validation_min_session_seconds = std::max<uint64_t>(1, cfg.paper_validation_min_session_seconds);
    cfg.paper_validation_feed_to_signal_us = std::max<uint64_t>(1, cfg.paper_validation_feed_to_signal_us);
    cfg.paper_validation_signal_to_order_us = std::max<uint64_t>(1, cfg.paper_validation_signal_to_order_us);
    cfg.paper_validation_kill_switch_us = std::max<uint64_t>(1, cfg.paper_validation_kill_switch_us);
    cfg.max_orders_per_second = std::max<uint64_t>(1, cfg.max_orders_per_second);
    cfg.burst_orders = std::max<uint64_t>(1, cfg.burst_orders);
    cfg.soft_limit_ratio = std::clamp(cfg.soft_limit_ratio, 0.1, 0.99);
    cfg.paper_fill_rate = std::clamp(cfg.paper_fill_rate, 0.0, 1.0);
    cfg.min_fill_rate = std::clamp(cfg.min_fill_rate, 0.0, 1.0);
    cfg.paper_market_slippage_bps = std::clamp(cfg.paper_market_slippage_bps, 0, 1000);
    cfg.quote_cooldown_ms = std::min<uint64_t>(cfg.quote_cooldown_ms, 60'000);
    cfg.max_fills_per_minute = std::min<uint64_t>(cfg.max_fills_per_minute, 100'000);
    return cfg;
}

inline void apply_environment_overrides(ProdConfig& cfg) {
    if (const char* mode = std::getenv("VOID_SYSTEMS_MODE"); mode != nullptr && std::string_view(mode).size() > 0) {
        cfg.mode = mode;
        cfg.paper_trade = cfg.mode != "live";
    }
    if (const char* log_dir = std::getenv("VOID_SYSTEMS_LOG_DIR"); log_dir != nullptr && std::string_view(log_dir).size() > 0) {
        cfg.log_dir = log_dir;
    }
    if (const char* metrics_path = std::getenv("VOID_SYSTEMS_METRICS_PATH");
        metrics_path != nullptr && std::string_view(metrics_path).size() > 0) {
        cfg.metrics_path = metrics_path;
    }
    if (const char* replay = std::getenv("VOID_SYSTEMS_REPLAY"); replay != nullptr && std::string_view(replay).size() > 0) {
        cfg.replay_path = replay;
    }
    if (const char* health_port = std::getenv("VOID_SYSTEMS_HEALTH_PORT");
        health_port != nullptr && std::string_view(health_port).size() > 0) {
        cfg.health_port = std::max(0, std::atoi(health_port));
    }
    if (const char* live_feed = std::getenv("VOID_SYSTEMS_USE_LIVE_FEED");
        live_feed != nullptr && std::string_view(live_feed).size() > 0) {
        cfg.use_live_feed = parse_bool_text(live_feed, cfg.use_live_feed);
    }
    if (const char* record = std::getenv("VOID_SYSTEMS_RECORD_MARKET_DATA");
        record != nullptr && std::string_view(record).size() > 0) {
        cfg.market_data_recording_enabled = parse_bool_text(record, cfg.market_data_recording_enabled);
    }
    if (const char* record_dir = std::getenv("VOID_SYSTEMS_MARKET_DATA_RECORDING_DIR");
        record_dir != nullptr && std::string_view(record_dir).size() > 0) {
        cfg.market_data_recording_dir = record_dir;
    }
    if (const char* hb_path = std::getenv("VOID_SYSTEMS_HEARTBEAT_PATH");
        hb_path != nullptr && std::string_view(hb_path).size() > 0) {
        cfg.heartbeat_path = hb_path;
    }
    if (const char* sandbox = std::getenv("UPSTOX_SANDBOX"); sandbox != nullptr && std::string_view(sandbox).size() > 0) {
        cfg.upstox_sandbox = parse_bool_text(sandbox, cfg.upstox_sandbox);
    }
    if (const char* sandbox = std::getenv("UPSTOX_USE_SANDBOX"); sandbox != nullptr && std::string_view(sandbox).size() > 0) {
        cfg.upstox_sandbox = parse_bool_text(sandbox, cfg.upstox_sandbox);
    }
    if (const char* product = std::getenv("UPSTOX_PRODUCT"); product != nullptr && std::string_view(product).size() > 0) {
        cfg.upstox_product = product;
    }
    if (const char* amo = std::getenv("UPSTOX_IS_AMO"); amo != nullptr && std::string_view(amo).size() > 0) {
        cfg.upstox_is_amo = parse_bool_text(amo, cfg.upstox_is_amo);
    }
}

// MFT-152: does this strategy hold a delivery book (ADR 0002)?
inline bool is_portfolio_profile(const ProdConfig& cfg, const std::string& strategy) {
    const auto it = cfg.execution_profiles.find(strategy);
    return it != cfg.execution_profiles.end() && it->second == "portfolio";
}

// MFT-152 step 4: all three must be set before any Delivery intent may pass.
// MFT-158: the share caps that apply to an order of this product.
inline Quantity single_order_qty_cap(const ProdConfig& cfg, Product product) {
    return is_delivery(product) && cfg.portfolio_max_single_order_qty > 0 ? cfg.portfolio_max_single_order_qty
                                                                         : cfg.max_single_order_qty;
}
inline Quantity position_qty_cap(const ProdConfig& cfg, Product product) {
    return is_delivery(product) && cfg.portfolio_max_position_qty > 0 ? cfg.portfolio_max_position_qty
                                                                     : cfg.max_position_qty;
}

inline bool portfolio_limits_configured(const ProdConfig& cfg) {
    return cfg.portfolio_capital_inr > 0.0 && cfg.portfolio_max_drawdown_pct > 0.0 &&
           cfg.portfolio_max_day_loss_pct > 0.0;
}

inline ProdConfig apply_hot_reload_safe_fields(ProdConfig current, const ProdConfig& candidate) {
    current.order_qty = candidate.order_qty;
    current.max_single_order_qty = candidate.max_single_order_qty;
    current.max_position_qty = candidate.max_position_qty;
    current.max_open_orders = candidate.max_open_orders;
    current.max_order_value_paise = candidate.max_order_value_paise;
    current.max_gross_exposure_paise = candidate.max_gross_exposure_paise;
    current.max_symbol_notional_paise = candidate.max_symbol_notional_paise;
    current.daily_loss_limit_paise = candidate.daily_loss_limit_paise;
    current.max_position_holding_time_sec = candidate.max_position_holding_time_sec;
    current.price_sanity_bps = candidate.price_sanity_bps;
    current.min_fill_rate = candidate.min_fill_rate;
    current.quote_spread_ticks = candidate.quote_spread_ticks;
    current.inventory_skew_ticks = candidate.inventory_skew_ticks;
    current.active_strategy = candidate.active_strategy;
    current.observe_only = candidate.observe_only;
    current.quote_cooldown_ms = candidate.quote_cooldown_ms;
    current.max_fills_per_minute = candidate.max_fills_per_minute;
    current.paper_limit_fill_requires_price_through = candidate.paper_limit_fill_requires_price_through;
    current.option_mm_low_iv = candidate.option_mm_low_iv;
    current.option_mm_high_iv = candidate.option_mm_high_iv;
    current.option_mm_base_spread_ticks = candidate.option_mm_base_spread_ticks;
    current.option_mm_wide_spread_ticks = candidate.option_mm_wide_spread_ticks;
    current.option_mm_hedge_threshold_qty = candidate.option_mm_hedge_threshold_qty;
    current.cash_fut_entry_buffer_bps = candidate.cash_fut_entry_buffer_bps;
    current.cash_fut_exit_bps = candidate.cash_fut_exit_bps;
    current.cash_fut_cost_bps = candidate.cash_fut_cost_bps;
    current.cash_fut_carry_bps = candidate.cash_fut_carry_bps;
    current.index_arb_threshold_bps = candidate.index_arb_threshold_bps;
    current.momentum_vwap_period = candidate.momentum_vwap_period;
    current.momentum_volume_period = candidate.momentum_volume_period;
    current.momentum_volume_surge = candidate.momentum_volume_surge;
    current.momentum_target_bps = candidate.momentum_target_bps;
    current.momentum_stop_bps = candidate.momentum_stop_bps;
    current.stat_arb_window = candidate.stat_arb_window;
    current.stat_arb_entry_z = candidate.stat_arb_entry_z;
    current.stat_arb_exit_z = candidate.stat_arb_exit_z;
    current.stat_arb_stop_z = candidate.stat_arb_stop_z;
    current.stat_arb_paper_single_symbol_validation = candidate.stat_arb_paper_single_symbol_validation;
    current.stat_arb_replay_fill_validation = candidate.stat_arb_replay_fill_validation;
    current.soft_limit_ratio = candidate.soft_limit_ratio;
    current.auto_eod_flatten = candidate.auto_eod_flatten;
    current.auto_intraday_squareoff = candidate.auto_intraday_squareoff;
    current.feed_staleness_timeout_ms = candidate.feed_staleness_timeout_ms;
    current.equity_circuit_limit_bps = candidate.equity_circuit_limit_bps;
    current.index_circuit_limit_bps = candidate.index_circuit_limit_bps;
    current.fo_client_position_limit_qty = candidate.fo_client_position_limit_qty;
    current.default_fo_lot_size = candidate.default_fo_lot_size;
    current.enforce_fo_lot_size = candidate.enforce_fo_lot_size;
    current.brokerage_per_executed_order_paise = candidate.brokerage_per_executed_order_paise;
    current.heartbeat_path = candidate.heartbeat_path;
    current.config_path = candidate.config_path;
    return current;
}

class ConfigReloader {
public:
    explicit ConfigReloader(std::filesystem::path path) : path_(std::move(path)) {}

    ProdConfig current() {
        std::lock_guard<std::mutex> lock(mutex_);
        reload_if_changed_locked();
        return cfg_;
    }

    bool reload_if_changed(ProdConfig& out) {
        std::lock_guard<std::mutex> lock(mutex_);
        return reload_if_changed_locked(&out);
    }

private:
    // MFT-037: load_config() now throws on a missing/unparseable file instead
    // of silently returning defaults. This is the one caller that previously
    // had NO exception handling anywhere above it -- current() is invoked
    // once a second from TradingSystem::maybe_reload_config(), so an
    // unhandled throw here would crash a running live engine on an operator's
    // config.yaml typo instead of merely rejecting the edit.
    //
    // The two cases need different handling. On the FIRST load (!loaded_)
    // there is no last-known-good cfg_ to fall back to, so the exception
    // PROPAGATES -- this is the startup path (core/engine/main.cpp,
    // simulation/backtester/main.cpp, simulation/optimizer/main.cpp all
    // already wrap it in a top-level try/catch that exits non-zero, verified
    // by reading each one). On a subsequent HOT reload, cfg_ already holds a
    // known-good config, so a bad edit is refused -- same as the ec (file
    // stat failure) branch above -- and the engine keeps running unchanged
    // rather than crashing or silently swapping in defaults.
    bool reload_if_changed_locked(ProdConfig* out = nullptr) {
        std::error_code ec;
        auto stamp = std::filesystem::last_write_time(path_, ec);
        if (ec) return false;
        if (!loaded_ || stamp != stamp_) {
            if (loaded_) {
                try {
                    cfg_ = load_config(path_);
                } catch (const std::exception&) {
                    return false;
                }
            } else {
                cfg_ = load_config(path_);
            }
            stamp_ = stamp;
            loaded_ = true;
            if (out) *out = cfg_;
            return true;
        }
        return false;
    }

    std::filesystem::path path_;
    std::mutex mutex_;
    ProdConfig cfg_;
    std::filesystem::file_time_type stamp_{};
    bool loaded_ = false;
};

} // namespace hft::prod

#endif // EVENT_STREET_INFRASTRUCTURE_CONFIG_CONFIG_H
