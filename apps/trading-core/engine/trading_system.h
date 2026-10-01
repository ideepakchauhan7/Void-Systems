// ============================================================================
// File: core/engine/trading_system.h
// Purpose: Canonical production-paper trading engine that wires feed, strategy, risk, OMS, execution, PnL, logging, and metrics.
// ============================================================================

#ifndef HFT_PROD_CORE_H
#define HFT_PROD_CORE_H

#include "apps/trading-core/engine/InternalAPIServer.h"
#include "apps/trading-core/engine/ProcessTuning.hpp"
#include "markets/risk/portfolio/portfolio_risk_monitor.h"
#include "apps/trading-core/engine/delivery_intent_pacer.h"
#include "markets/connectivity/feeds/market_data_source.h"
#include "markets/connectivity/gateway/execution_gateway.h"
#include "markets/connectivity/gateway/UpstoxOrderGateway.hpp"
#include "markets/connectivity/gateway/AsyncOrderGateway.hpp"
#include "markets/connectivity/gateway/SandboxShadowGateway.hpp"
#include "markets/connectivity/session/session_manager.h"
#include "markets/connectivity/upstox/UpstoxAuth.hpp"
#include "apps/trading-core/orderbook/l2_book.h"
#include "research/data/market_data/market_data_recorder.h"
#include "research/data/reference_data/UpstoxInstrumentMaster.hpp"
#include "core/config/config.h"
#include "core/logging/async_json_logger.h"
#include "core/metrics/metrics.h"
#include "core/scheduler/threading.h"
#include "research/backtesting/market_simulator/mock_feed.h"
#include "markets/strategies/base/strategy_factory.h"
#include <array>
#include <atomic>
#include <map>
#include <chrono>
#include <cstdlib>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <string_view>
#include <thread>
#include <ctime>
#include <utility>
#include <vector>

namespace hft::prod {

// MFT-075: Rolling 60-second message rate tracker.
// Replaces the legacy behavior of reporting cumulative lifetime m.messages
// under the label "tick_count_per_minute".
class RollingRateTracker {
public:
    static constexpr size_t kWindowSeconds = 60;

    RollingRateTracker() {
        reset();
    }

    void record_tick(int64_t now_wall_ns) {
        if (now_wall_ns <= 0) return;
        const int64_t sec = now_wall_ns / 1'000'000'000LL;
        const size_t idx = static_cast<size_t>(static_cast<uint64_t>(sec) % kWindowSeconds);
        const int64_t b_sec = buckets_[idx].sec.load(std::memory_order_relaxed);
        if (b_sec == sec) {
            buckets_[idx].count.fetch_add(1, std::memory_order_relaxed);
        } else {
            buckets_[idx].count.store(1, std::memory_order_relaxed);
            buckets_[idx].sec.store(sec, std::memory_order_release);
        }
    }

    uint64_t rate_last_minute(int64_t now_wall_ns) const {
        if (now_wall_ns <= 0) return 0;
        const int64_t current_sec = now_wall_ns / 1'000'000'000LL;
        const int64_t min_sec = current_sec - static_cast<int64_t>(kWindowSeconds - 1);
        uint64_t total = 0;
        for (size_t i = 0; i < kWindowSeconds; ++i) {
            const int64_t sec = buckets_[i].sec.load(std::memory_order_acquire);
            if (sec >= min_sec && sec <= current_sec) {
                total += buckets_[i].count.load(std::memory_order_relaxed);
            }
        }
        return total;
    }

    void reset() {
        for (size_t i = 0; i < kWindowSeconds; ++i) {
            buckets_[i].sec.store(-1, std::memory_order_relaxed);
            buckets_[i].count.store(0, std::memory_order_relaxed);
        }
    }

private:
    struct Bucket {
        std::atomic<int64_t> sec{-1};
        std::atomic<uint32_t> count{0};
    };
    std::array<Bucket, kWindowSeconds> buckets_{};
};

class TradingSystem {
public:
    explicit TradingSystem(ProdConfig cfg)
        : cfg_(std::move(cfg)),
          config_reloader_(cfg_.config_path),
          logger_(cfg_.log_dir),
          risk_(cfg_),
          session_manager_(cfg_),
          feed_(cfg_.symbol),
          gateway_(std::make_unique<PaperExecutionGateway>(
              oms_, pnl_, risk_, &logger_, cfg_.paper_fill_rate,
              cfg_.max_orders_per_second, cfg_.burst_orders,
              cfg_.paper_fill_on_ltp, cfg_.paper_market_slippage_bps,
              cfg_.paper_limit_fill_requires_price_through,
              cfg_.brokerage_per_executed_order_paise)),
          strategy_(make_strategy(cfg_)) {
        oms_.set_logger(&logger_);
        oms_.set_journal(&journal_);
        pnl_.set_journal(&journal_);
        apply_pnl_brokerage();  // MFT-160
        kill_switch_flag_path_ = cfg_.kill_switch_flag_path;
        intents_buffer_.reserve(2);
        books_.reserve(cfg_.instrument_keys.size());
        if (cfg_.use_live_feed || !cfg_.paper_trade) {
            instrument_master_loaded_ = instrument_master_.load_or_download(cfg_.upstox_instrument_cache_dir);
        }
        if (!cfg_.paper_trade) {
            UpstoxOrderGatewayOptions options;
            if (cfg_.upstox_sandbox) {
                if (auto sandbox_token = UpstoxAuth::env_or_dotenv("UPSTOX_SANDBOX_ACCESS_TOKEN")) {
                    options.access_token = *sandbox_token;
                }
            }
            if (options.access_token.empty()) {
                if (auto token = UpstoxAuth::env_or_dotenv("UPSTOX_ACCESS_TOKEN")) options.access_token = *token;
            }
            options.order_base_url = cfg_.upstox_order_base_url;
            options.account_base_url = cfg_.upstox_account_base_url;
            options.sandbox = cfg_.upstox_sandbox;
            options.product = cfg_.upstox_product;
            options.is_amo = cfg_.upstox_is_amo;
            options.slice = cfg_.upstox_slice_orders;
            options.market_protection = cfg_.upstox_market_protection;
            options.required_margin_multiplier = cfg_.upstox_required_margin_multiplier;
            options.minimum_available_margin_paise = cfg_.upstox_min_available_margin_paise;
            options.pre_resolve_dns = cfg_.pre_resolve_dns;
            options.dns_cache_timeout_sec = cfg_.dns_cache_ttl_sec;
            options.max_orders_per_second = cfg_.max_orders_per_second;
            options.burst_orders = cfg_.burst_orders;
            options.algo_name = cfg_.upstox_algo_name;
            options.egress_proxy_url = cfg_.network_egress_proxy_url;
            gateway_ = std::make_unique<UpstoxOrderGateway>(
                oms_, pnl_, risk_, instrument_master_loaded_ ? &instrument_master_ : nullptr,
                std::move(options), &logger_);
            // MFT-028: move broker I/O off the message thread. PaperExecutionGateway
            // has no network I/O, so we wrap only the live Upstox gateway.
            // See docs/mft_readiness/core_edit_authorizations/mft-028.md.
            gateway_ = std::make_unique<AsyncOrderGateway>(std::move(gateway_));
            gateway_kind_ = cfg_.upstox_sandbox ? "upstox_sandbox" : "upstox";
        } else if (cfg_.sandbox_shadow_orders) {
            // MFT-129: paper stays authoritative; each accepted order is also placed,
            // then cancelled, on the Upstox sandbox. SANDBOX token only -- no fallback
            // to the live one. See docs/mft_readiness/core_edit_authorizations/mft-129.md.
            const auto sandbox_token = UpstoxAuth::env_or_dotenv("UPSTOX_SANDBOX_ACCESS_TOKEN");
            if (sandbox_token && !sandbox_token->empty()) {
                auto shadow = std::make_unique<SandboxShadowGateway>(
                    std::move(gateway_), SandboxShadowGateway::sandbox_transport(*sandbox_token),
                    cfg_.sandbox_shadow_calls_per_second, &logger_);
                sandbox_shadow_ = shadow.get();
                gateway_ = std::move(shadow);
                gateway_kind_ = "paper+sandbox_shadow";
            } else {
                sandbox_shadow_missing_token_ = true;
            }
        }
        publish_api_config_state();
    }

    void set_promotion_state(PromotionState state) {
        promotion_state_.store(state, std::memory_order_release);
    }

    Metrics run_mock_session() {
        return run_messages(feed_.mock_session());
    }

    Metrics run_messages(const std::vector<NormalizedMessage>& messages) {
        VectorMarketDataSource source(messages);
        return run_stream(source);
    }

    Metrics run_stream(IMarketDataSource& source) {
        Metrics metrics;
        start_session(metrics);
        NormalizedMessage msg;
        const int64_t deadline = cfg_.duration_sec == 0 ? 0 : now_ns() + static_cast<int64_t>(cfg_.duration_sec) * 1'000'000'000LL;
        bool source_open = true;
        while (deadline == 0 || now_ns() < deadline) {
            // Checked every outer iteration (not just when a message is
            // queued) so the operator kill switch still works when the feed
            // is idle or stalled - exactly the condition it most needs to
            // work under.
            maybe_check_kill_switch_flag(metrics);
            maybe_check_feed_staleness();
            maybe_check_overnight_position_guard(metrics);
            if (source_open && source.next(msg)) {
                if (!enqueue_market_data(msg, metrics) && session_manager_.should_shutdown_feed()) break;
                drain_market_data_queue(metrics);
                if (session_manager_.should_shutdown_feed()) break;
                continue;
            }

            source_open = false;
            drain_market_data_queue(metrics);
            handle_pending_api_actions(metrics);
            maybe_check_overnight_position_guard(metrics);
            publish_metrics(metrics);
            if (deadline == 0) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
        drain_market_data_queue(metrics);
        finish_session(metrics);
        return metrics;
    }

    Metrics run_callback_stream(const std::function<size_t(const MarketDataSink&)>& producer) {
        Metrics metrics;
        start_session(metrics);
        MarketDataSink sink = [this, &metrics](const NormalizedMessage& msg) {
            if (session_manager_.should_shutdown_feed()) return false;
            if (msg.type == NormalizedMessage::Type::Idle) {
                service_idle(metrics);
                return !session_manager_.should_shutdown_feed();
            }
            const bool queued = enqueue_market_data(msg, metrics);
            drain_market_data_queue(metrics);
            return queued;
        };
        producer(sink);
        drain_market_data_queue(metrics);
        handle_pending_api_actions(metrics);
        maybe_check_overnight_position_guard(metrics);
        finish_session(metrics);
        return metrics;
    }

    // MFT-135: the live feed only calls the sink when a frame arrives, so without
    // this nothing below ran between ticks -- a queued /internal/killswitch waited
    // for the next tick and, on a stalled feed, never ran. Mirrors run_stream's idle
    // branch; an Idle message never reaches a book, a counter or the recorder.
    void service_idle(Metrics& metrics) {
        metrics.idle_polls++;
        maybe_check_kill_switch_flag(metrics);
        maybe_check_feed_staleness();
        handle_pending_api_actions(metrics);
        release_paced_delivery_intents(metrics);  // MFT-161: a quiet feed must not hold them
        maybe_check_overnight_position_guard(metrics);
        publish_metrics(metrics);
    }

    // MFT-062: allows manual market-data injection for degradation testing
    // without the immediate drain_market_data_queue() call found in run_stream().
    bool test_enqueue_market_data(const NormalizedMessage& msg, Metrics& metrics) {
        return enqueue_market_data(msg, metrics);
    }

    // MFT-086: same rationale as test_enqueue_market_data() above -- lets
    // integrated tests exercise the internal-API control-action path
    // (source/reason capture and logging) without needing a live socket
    // connection through internal_api_server_. Note the captured "source"
    // will be empty via this direct path (no real request is in flight, so
    // internal_api_server_.current_client_address() has nothing to report)
    // -- source-address CAPTURE itself is proven separately by a real
    // socket round trip against InternalAPIServer directly.
    InternalApiResponse test_handle_internal_api(std::string_view method, std::string_view path,
                                                 std::string_view body) {
        return handle_internal_api(method, path, body);
    }
    void test_drain_pending_api_actions(Metrics& metrics) {
        handle_pending_api_actions(metrics);
    }
    void test_finish_session(Metrics& metrics) {
        finish_session(metrics);
    }
    // MFT-161: the live feed logs through the engine's logger. It runs on the
    // engine thread (run_callback_stream), so the logger keeps one producer.
    AsyncJsonLogger* feed_logger() { return &logger_; }

    void drain_market_data_queue(Metrics& metrics) {
        NormalizedMessage queued;
        while (market_data_queue_.pop(queued)) {
            maybe_reload_config();
            maybe_check_kill_switch_flag(metrics);
            process_message(queued, metrics);
            publish_metrics(metrics);
        }
    }

    void process_message(const NormalizedMessage& msg, Metrics& metrics) {
        const int64_t t0 = msg.ts_ns > 0 ? msg.ts_ns : now_ns();
        handle_pending_api_actions(metrics);
        maybe_check_feed_staleness();
        metrics.messages++;

        if (msg.type == NormalizedMessage::Type::Disconnect) {
            metrics.reconnects++;
            logger_.log_fast("system", "WARN", "feed_disconnect",
                             std::string("\"symbol\":\"") + msg.symbol + "\"");
            return;
        }
        if (msg.type == NormalizedMessage::Type::Malformed) {
            metrics.malformed_messages++;
            logger_.log_fast("system", "WARN", "malformed_message_skipped",
                             std::string("\"symbol\":\"") + msg.symbol + "\"");
            return;
        }
        if (msg.type == NormalizedMessage::Type::FeedDrop) {
            metrics.shallow_depth_drops++;
            logger_.log_fast(
                "system", "WARN", "feed_tick_dropped_shallow_depth",
                std::string("\"symbol\":\"") + json_escape(msg.symbol) +
                    "\",\"observed_depth\":" + std::to_string(msg.observed_depth) +
                    ",\"required_depth\":" + std::to_string(msg.required_depth));
            return;
        }
        if (msg.type == NormalizedMessage::Type::Heartbeat) {
            metrics.heartbeats++;
            return;
        }

        L2OrderBook* book = nullptr;
        if (!books_.apply(msg, &book) || book == nullptr) {
            // MFT-006: book_gaps reports only the local book state machine
            // rejecting a non-consecutive handler sequence. It is not a live
            // packet-loss detector because the feed sequence is handler-made.
            const L2OrderBook* existing = books_.find(msg.symbol);
            if (existing && existing->gap_detected()) metrics.book_gaps++;
            if (existing && existing->stale_update()) metrics.stale_feed_events++;
            if (!existing) metrics.dropped_messages++;
            logger_.log_fast("system", "WARN", "book_update_rejected",
                             std::string("\"symbol\":\"") + msg.symbol + "\",\"seq\":" + std::to_string(msg.seq));
            return;
        }
        const int64_t now_wall = system_now_ns();
        last_tick_wall_ns_.store(now_wall, std::memory_order_release);
        rolling_rate_tracker_.record_tick(now_wall);
        update_book_snapshot(*book);

        pnl_.mark(book->symbol(), book->mid());
        retry_pending_flatten(book->symbol());  // MFT-156
        update_session_state(metrics);
        if (handle_session_actions(metrics)) {
            drain_reports(metrics);
        }
        if (gateway_->expire_gtd(now_ns()) > 0) drain_reports(metrics);
        // MFT-027: give every open order for this symbol a chance against
        // the book that just arrived -- a no-op in live mode (the real
        // broker matches its own resting orders); in paper mode this is
        // the only place an order that did not cross at submission ever
        // gets re-checked. See
        // docs/mft_readiness/core_edit_authorizations/mft-027.md.
        gateway_->reevaluate_open_orders(*book);
        drain_reports(metrics);
        // MFT-152 step 4: the INR daily loss limit judges intraday P&L; the
        // delivery book has its own limits, checked just below.
        if (!risk_.locked() && pnl_.intraday_total_pnl() < -cfg_.daily_loss_limit_paise) {
            risk_.trigger_kill_switch("daily loss limit");
            kill_flatten("daily loss limit");
            metrics.kill_switches++;
        }
        maybe_check_portfolio_limits();

        const int64_t signal_start = now_ns();
        intents_buffer_.clear();
        const SessionStatus session = session_manager_.status();
        // `observe_only` is the operator's blanket "look, do not touch". It was
        // parsed, hot-reloadable and set true in config.yaml but enforced NOWHERE
        // -- the factory returning a non-trading strategy for every name was the
        // only thing making it true in practice. The moment a strategy that emits
        // intents is registered, that flag becomes a lie unless it is checked
        // here. Checked inside the loop rather than at construction because the
        // config is hot-reloadable.
        if (!cfg_.observe_only &&
            !trading_paused_.load(std::memory_order_acquire) &&
            !risk_.overnight_position_guard_locked() &&
            session.can_place_orders && !session.eod_flatten_due && !session.square_off_due) {
            if (strategy_) strategy_->on_book(book->symbol(), *book, pnl_, intents_buffer_);
        }
        const int64_t signal_done = now_ns();
        const uint64_t signal_us = signal_done > signal_start ? static_cast<uint64_t>((signal_done - signal_start) / 1000) : 0;
        const uint64_t feed_to_signal_us = signal_done > t0 ? static_cast<uint64_t>((signal_done - t0) / 1000) : 0;
        metrics.signal_us += signal_us;
        metrics.signal_hist.record(signal_us);
        metrics.feed_to_signal_us += feed_to_signal_us;
        metrics.feed_to_signal_hist.record(feed_to_signal_us);

        // MFT-152 (ADR 0002): the product comes from the active strategy's
        // execution profile, never from strategy code -- whatever a strategy
        // put there is overwritten. Intraday leaves it Unset, so the gateway
        // sends the configured `upstox_product` exactly as before.
        const Product profile_product =
            is_portfolio_profile(cfg_, cfg_.active_strategy) ? Product::Delivery : Product::Unset;
        for (auto& intent : intents_buffer_) intent.product = profile_product;

        // MFT-152 step 5: a portfolio book's delivery intents are queued and
        // released at a steady rate instead of being rejected by the throttle.
        if (is_delivery(profile_product)) {
            for (const auto& intent : intents_buffer_) delivery_pacer_.enqueue(intent);
            intents_buffer_.clear();
        }

        for (const auto& intent : intents_buffer_) submit_intent(intent, *book, metrics);
        release_paced_delivery_intents(metrics);

        drain_reports(metrics);
        maybe_check_overnight_position_guard(metrics);
        const int64_t done = now_ns();
        const uint64_t e2e_us = done > t0 ? static_cast<uint64_t>((done - t0) / 1000) : 0;
        metrics.end_to_end_us += e2e_us;
        metrics.end_to_end_hist.record(e2e_us);
    }

    void start_session(Metrics& metrics) {
        last_source_ts_ns_ = 0;
        last_currentts_ns_ = 0;
        logger_.start();
        // Emitted here, not in the constructor: the logger's writer thread does
        // not exist until start(), so a constructor-time warning is written to
        // nothing. That is precisely the silent substitution this warning is
        // meant to end, so it must not itself be silent.
        warn_if_strategy_unsupported();
        if (sandbox_shadow_missing_token_) {
            logger_.log_fast("system", "WARN", "sandbox_shadow_disabled",
                             "\"reason\":\"UPSTOX_SANDBOX_ACCESS_TOKEN missing\",\"effect\":\"paper_only\"");
        }
        if (cfg_.health_port > 0) {
            if (internal_api_server_.start(cfg_.health_port,
                    [this](std::string_view method, std::string_view path, std::string_view body) {
                        return handle_internal_api(method, path, body);
                    })) {
                logger_.log_fast("system", "INFO", "internal_api_server_started",
                                 std::string("\"port\":") + std::to_string(internal_api_server_.port()));
            } else {
                logger_.log_fast("system", "WARN", "internal_api_server_start_failed",
                                 std::string("\"port\":") + std::to_string(cfg_.health_port));
            }
        }
        // MFT-024: enabled for both paper and live -- paper mode exercising
        // the identical persistence path is cheap and catches a bug here
        // before live mode ever runs, matching this project's own standing
        // rule against claiming live-readiness without current evidence.
        // Logged and continued on failure, not startup-blocking, matching
        // the internal_api_server_.start() pattern immediately above.
        if (!oms_.enable_persisted_order_sequence(cfg_.order_sequence_path)) {
            logger_.log_fast("system", "WARN", "order_sequence_persistence_failed",
                             std::string("\"path\":\"") + cfg_.order_sequence_path.string() + "\"");
        }
        // MFT-050: open the audit trail file for appending. Non-blocking on
        // failure -- logged and continued, matching the posture above.
        if (!oms_.enable_audit_trail(cfg_.audit_trail_path)) {
            logger_.log_fast("system", "WARN", "audit_trail_open_failed",
                             std::string("\"path\":\"") + cfg_.audit_trail_path.string() + "\"");
        }
        // MFT-063: unlike the post-state audit trail, the write-ahead journal
        // is a startup safety dependency. Keep the session fail-closed if it
        // cannot be opened, so no order or fill can be published without a
        // durable pre-state record.
        if (journal_.open(cfg_.order_fill_journal_path)) {
            JournalReplayState state = replay_write_ahead_journal(cfg_.order_fill_journal_path);
            if (state.valid) {
                oms_.restore_state(state.orders);
                pnl_.restore_positions(state.positions, state.position_states,
                                       state.delivery_realized_paise, state.delivery_realized_by_symbol,
                                       state.delivery_realized_today_paise);
                // MFT-143: what was restored, per position, so a restart can be
                // checked against the engine's own state (MFT-142 criterion 7).
                for (const auto& [symbol, qty] : state.positions) {
                    const auto ps = state.position_states.find(symbol);
                    const bool known = ps != state.position_states.end();
                    logger_.log_fast("system", "INFO", "journal_position_restored",
                                     std::string("\"symbol\":\"") + json_escape(symbol) +
                                         "\",\"qty\":" + std::to_string(qty) +
                                         ",\"product\":\"" + to_string(known ? ps->second.product : Product::Unset) +
                                         "\",\"avg_price_paise\":" + std::to_string(known ? ps->second.avg_price : 0));
                }
                logger_.log_fast("system", "INFO", "journal_recovery_complete",
                                 std::string("\"orders\":") + std::to_string(state.orders.size()) +
                                 ",\"positions\":" + std::to_string(state.positions.size()));
            } else {
                logger_.log_fast("system", "WARN", "journal_recovery_failed",
                                 std::string("\"error\":\"") + json_escape(state.error) + "\"");
            }
        } else {
            trading_paused_.store(true, std::memory_order_release);
            logger_.log_fast("system", "CRITICAL", "write_ahead_journal_open_failed",
                             std::string("\"path\":\"") + cfg_.order_fill_journal_path.string() + "\"");
        }
        // MFT-152 step 4: a lock survives a restart; so do the peak and baseline.
        portfolio_monitor_ = PortfolioRiskMonitor(cfg_.portfolio_state_path);
        portfolio_monitor_.load();
        delivery_pacer_ = DeliveryIntentPacer(cfg_.portfolio_orders_per_minute);  // MFT-152 step 5
        if (portfolio_monitor_.state().locked) {
            risk_.set_portfolio_lock(true);
            logger_.log_fast("risk", "CRITICAL", "portfolio_lock_restored",
                             std::string("\"reason\":\"") + json_escape(portfolio_monitor_.state().reason) + "\"");
        }
        publish_portfolio_view(true);
        if (!ProcessTuning::lock_memory_and_prefault()) {
            logger_.log_fast("system", "WARN", "memory_lock_failed");
        }
        if (cfg_.cpu_core >= 0 && !ProcessTuning::set_current_thread_realtime(99)) {
            logger_.log_fast("system", "WARN", "realtime_priority_failed",
                             std::string("\"priority\":99"));
        }
        books_.reserve(cfg_.instrument_keys.size());
        for (const auto& symbol : cfg_.instrument_keys) books_.ensure_symbol(symbol);
        {
            std::lock_guard<std::mutex> lock(book_snapshot_mutex_);
            latest_books_.clear();
            latest_books_.reserve(cfg_.instrument_keys.size());
        }
        if (cfg_.cpu_core >= 0 && !pin_current_thread(cfg_.cpu_core)) {
            logger_.log_fast("system", "WARN", "cpu_pin_failed",
                             std::string("\"cpu_core\":") + std::to_string(cfg_.cpu_core));
        }
        if (cfg_.pre_resolve_dns && (cfg_.use_live_feed || !cfg_.paper_trade)) {
            const bool order_ok = UpstoxHttpClient::pre_resolve_url(cfg_.upstox_order_base_url, cfg_.dns_cache_ttl_sec);
            const bool account_ok = UpstoxHttpClient::pre_resolve_url(cfg_.upstox_account_base_url, cfg_.dns_cache_ttl_sec);
            const bool api_ok = UpstoxHttpClient::pre_resolve_url("https://api.upstox.com", cfg_.dns_cache_ttl_sec);
            logger_.log_fast("system", order_ok && account_ok && api_ok ? "INFO" : "WARN", "dns_prewarm",
                             std::string("\"order\":") + (order_ok ? "true" : "false") +
                                 ",\"account\":" + (account_ok ? "true" : "false") +
                                 ",\"api\":" + (api_ok ? "true" : "false"));
        }
        logger_.log_fast("system", "INFO", "startup",
                         std::string("\"paper_trade\":") + (cfg_.paper_trade ? "true" : "false") +
                             ",\"symbol\":\"" + cfg_.symbol + "\"");
        if ((cfg_.use_live_feed || !cfg_.paper_trade) && !instrument_master_loaded_) {
            logger_.log_fast("system", "WARN", "upstox_instrument_master_unavailable");
        }
        publish_metrics(metrics);
        const bool recorder_started =
            market_data_recorder_.start(cfg_.market_data_recording_dir, cfg_.market_data_recording_enabled);
        if (cfg_.market_data_recording_enabled) {
            logger_.log_fast("system", recorder_started ? "INFO" : "ERROR", "market_data_recorder_start",
                             std::string("\"enabled\":true,\"dir\":\"") +
                                 cfg_.market_data_recording_dir.string() + "\"");
        }
    }

    IExecutionGateway* get_gateway() { return gateway_.get(); }

private:
    struct ApiBookSnapshot {
        std::string symbol;
        PriceTicks bid = 0;
        PriceTicks ask = 0;
        PriceTicks mid = 0;
        PriceTicks last_price = 0;
        Quantity bid_qty = 0;
        Quantity ask_qty = 0;
        uint64_t seq = 0;
        std::array<Level, kBookDepth> bids{};
        std::array<Level, kBookDepth> asks{};
    };

    // Config-derived fields the API thread reports. Both reload paths reassign
    // cfg_ wholesale on the engine thread, so the API thread must not read cfg_
    // strings itself; the engine thread publishes a copy here instead (MFT-126).
    struct ApiConfigState {
        std::string mode;
        bool paper_trade = true;
        std::string active_strategy;
        bool observe_only = true;
        bool strategy_constructible = false;
    };

    struct IntentPacingState {
        std::string symbol;
        std::string tag;
        Side side = Side::Buy;
        int64_t last_action_ns = 0;
    };

    bool enqueue_market_data(const NormalizedMessage& msg, Metrics& metrics) {
        record_feed_timestamp_quality(msg, metrics);
        NormalizedMessage item = msg;
        const int64_t capture_ns = now_ns();
        market_data_recorder_.record(msg, capture_ns);
        item.ts_ns = capture_ns;
        if (!market_data_queue_.push(std::move(item))) {
            metrics.dropped_messages++;
            logger_.log_fast("system", "WARN", "market_data_queue_overflow",
                             std::string("\"symbol\":\"") + item.symbol + "\"");
            return false;
        }
        return true;
    }

    void record_feed_timestamp_quality(const NormalizedMessage& msg, Metrics& metrics) {
        if (msg.type != NormalizedMessage::Type::Snapshot &&
            msg.type != NormalizedMessage::Type::Update) return;
        if (msg.source_ts_ns <= 0) return;

        if (last_source_ts_ns_ > 0 && msg.source_ts_ns >= last_source_ts_ns_) {
            const uint64_t delta_ns = static_cast<uint64_t>(msg.source_ts_ns - last_source_ts_ns_);
            metrics.feed_inter_tick_gap_us += delta_ns / 1'000;
        }
        if (msg.source_ts_from_currentts) {
            metrics.feed_currentts_observations++;
            if (last_currentts_ns_ > 0 && msg.source_ts_ns < last_currentts_ns_) {
                metrics.feed_currentts_regressions++;
            } else if (msg.source_ts_ns > last_currentts_ns_) {
                last_currentts_ns_ = msg.source_ts_ns;
            }
        }
        if (msg.source_ts_ns > last_source_ts_ns_) last_source_ts_ns_ = msg.source_ts_ns;
    }


    // ops/scripts/kill_switch.sh writes this flag file as the operator-facing
    // emergency stop. Poll it at the same cadence as config hot-reload
    // (roughly once per second) rather than on every tick, and drive it
    // through the same trigger_kill_switch/cancel_all/flatten_all path
    // already used by the DLL auto-trigger and the /internal/killswitch
    // HTTP endpoint, so all three kill paths behave identically.
    void maybe_check_kill_switch_flag(Metrics& metrics) {
        if (risk_.locked()) return;
        const int64_t current_ns = now_ns();
        if (current_ns - last_kill_switch_flag_check_ns_ < 1'000'000'000LL) return;
        last_kill_switch_flag_check_ns_ = current_ns;

        std::error_code ec;
        if (!std::filesystem::exists(kill_switch_flag_path_, ec) || ec) return;

        risk_.trigger_kill_switch("operator kill switch flag");
        kill_flatten("operator kill switch flag");
        metrics.kill_switches++;
        logger_.log_fast("risk", "ERROR", "operator_kill_switch_flag_triggered",
                         std::string("\"path\":\"") + kill_switch_flag_path_.string() + "\"");
    }

    // MFT-007: feed heartbeats and websocket liveness are not sufficient to
    // prove that a usable market-data tick is arriving. Once at least one
    // book update has been accepted, measure the wall-clock age of that last
    // accepted tick. A stale feed pauses new trading and cancels outstanding
    // orders. There is deliberately no matching auto-resume path: only the
    // explicit operator resume control may clear trading_paused_.
    bool feed_is_stale(int64_t now_wall = 0) const {
        const int64_t last_tick = last_tick_wall_ns_.load(std::memory_order_acquire);
        if (last_tick <= 0) return false;  // wait for the first usable tick
        if (now_wall <= 0) now_wall = system_now_ns();
        if (now_wall <= last_tick) return false;
        const uint64_t age_ms = static_cast<uint64_t>(now_wall - last_tick) / 1'000'000ULL;
        return age_ms >= cfg_.feed_staleness_timeout_ms;
    }

    void maybe_check_feed_staleness() {
        if (!feed_is_stale()) return;
        if (trading_paused_.exchange(true, std::memory_order_acq_rel)) return;
        gateway_->cancel_all();
        logger_.log_fast("risk", "ERROR", "feed_staleness_pause",
                         std::string("\"staleness_timeout_ms\":") +
                             std::to_string(cfg_.feed_staleness_timeout_ms));
    }

    void finish_session(Metrics& metrics) {
        // MFT-110: consolidate final drop counts from logger and market-data
        // recorder so metrics.csv and final metrics return values reflect all drops.
        metrics.dropped_messages += logger_.dropped() + market_data_recorder_.dropped();
        {
            std::lock_guard<std::mutex> lock(latest_metrics_mutex_);
            latest_metrics_ = metrics;
        }
        log_latency_snapshot_if_due(metrics);
        write_heartbeat_if_due();
        // MFT-129: let the last shadowed orders reach the sandbox (and be cancelled)
        // before the numbers are written. Bounded: ~2 orders/s at the default pace.
        if (sandbox_shadow_ && !sandbox_shadow_->drain(std::chrono::seconds(10))) {
            logger_.log_fast("system", "WARN", "sandbox_shadow_drain_timeout", "\"timeout_s\":10");
        }
        if (metrics.write_csv(cfg_.metrics_path)) append_sandbox_shadow_csv(cfg_.metrics_path);
        logger_.log_fast("system", "INFO", "shutdown",
                         std::string("\"realized_paise\":") + std::to_string(pnl_.realized_pnl()) +
                             ",\"unrealized_paise\":" + std::to_string(pnl_.unrealized_pnl()) +
                             ",\"orders\":" + std::to_string(metrics.orders) +
                             ",\"fills\":" + std::to_string(metrics.fills));
        if (market_data_recorder_.enabled() || market_data_recorder_.dropped() > 0) {
            logger_.log_fast("system", "INFO", "market_data_recorder_stop",
                             std::string("\"dropped\":") + std::to_string(market_data_recorder_.dropped()));
        }
        market_data_recorder_.stop();
        journal_.close();
        internal_api_server_.stop();
        logger_.stop();
    }

    void maybe_reload_config() {
        if (cfg_.config_path.empty()) return;
        const int64_t current_ns = now_ns();
        if (current_ns - last_config_reload_check_ns_ < 1'000'000'000LL) return;
        last_config_reload_check_ns_ = current_ns;

        ProdConfig candidate;
        if (!config_reloader_.reload_if_changed(candidate)) return;
        const std::string old_strategy = cfg_.active_strategy;
        cfg_ = apply_hot_reload_safe_fields(cfg_, candidate);
        risk_.update_config(cfg_);
        session_manager_.update_config(cfg_);
        gateway_->update_config(cfg_);
        if (!strategy_ || cfg_.active_strategy != old_strategy) {
            strategy_ = make_strategy(cfg_);
            warn_if_strategy_unsupported();
            strategy_->on_session_phase(last_session_phase_);
        } else if (strategy_) {
            strategy_->update_config(cfg_);
        }
        publish_api_config_state();
        logger_.log_fast("system", "INFO", "config_hot_reloaded",
                         std::string("\"config_path\":\"") + cfg_.config_path.string() + "\"");
    }

    void log_latency_snapshot_if_due(const Metrics& metrics) {
        const int64_t current_ns = now_ns();
        if (current_ns - last_latency_log_ns_ < 1'000'000'000LL) return;
        last_latency_log_ns_ = current_ns;
        logger_.log_fast(
            "latency", "INFO", "latency_snapshot",
            std::string("\"messages\":") + std::to_string(metrics.messages) +
                ",\"orders\":" + std::to_string(metrics.orders) +
                ",\"fills\":" + std::to_string(metrics.fills) +
                ",\"feed_to_signal_p50_us\":" + std::to_string(metrics.feed_to_signal_hist.percentile_upper_bound(0.50)) +
                ",\"feed_to_signal_p95_us\":" + std::to_string(metrics.feed_to_signal_hist.percentile_upper_bound(0.95)) +
                ",\"signal_p95_us\":" + std::to_string(metrics.signal_hist.percentile_upper_bound(0.95)) +
                ",\"risk_p95_us\":" + std::to_string(metrics.risk_hist.percentile_upper_bound(0.95)) +
                ",\"gateway_p95_us\":" + std::to_string(metrics.gateway_hist.percentile_upper_bound(0.95)) +
                ",\"fill_p95_us\":" + std::to_string(metrics.fill_hist.percentile_upper_bound(0.95)) +
                ",\"end_to_end_p95_us\":" + std::to_string(metrics.end_to_end_hist.percentile_upper_bound(0.95)));
    }

    void update_book_snapshot(const L2OrderBook& book) {
        ApiBookSnapshot snapshot;
        snapshot.symbol = book.symbol();
        snapshot.bid = book.best_bid().price;
        snapshot.ask = book.best_ask().price;
        snapshot.mid = book.mid();
        snapshot.last_price = book.mark_price();
        snapshot.bid_qty = book.best_bid().qty;
        snapshot.ask_qty = book.best_ask().qty;
        snapshot.seq = book.sequence();
        snapshot.bids = book.bids();
        snapshot.asks = book.asks();
        std::lock_guard<std::mutex> lock(book_snapshot_mutex_);
        for (auto& existing : latest_books_) {
            if (existing.symbol == snapshot.symbol) {
                existing = std::move(snapshot);
                return;
            }
        }
        latest_books_.push_back(std::move(snapshot));
    }

    std::vector<ApiBookSnapshot> book_snapshot() const {
        std::lock_guard<std::mutex> lock(book_snapshot_mutex_);
        return latest_books_;
    }

    // Engine thread only: at construction and after every config reload.
    void publish_api_config_state() {
        ApiConfigState state{cfg_.mode, cfg_.paper_trade, cfg_.active_strategy, cfg_.observe_only,
                             is_supported_strategy(cfg_.active_strategy, cfg_.paper_trade)};
        std::lock_guard<std::mutex> lock(api_config_mutex_);
        api_config_ = std::move(state);
    }

    ApiConfigState api_config_state() const {
        std::lock_guard<std::mutex> lock(api_config_mutex_);
        return api_config_;
    }

    void handle_pending_api_actions(Metrics& metrics) {
        if (api_reload_requested_.exchange(false, std::memory_order_acq_rel)) {
            std::string source, reason;
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                source = api_reload_source_;
                reason = api_reload_reason_;
            }
            force_reload_config(source, reason);
        }
        if (api_portfolio_flatten_requested_.exchange(false, std::memory_order_acq_rel)) {
            std::string source, reason;
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                source = api_portfolio_flatten_source_;
                reason = api_portfolio_flatten_reason_;
            }
            const std::string lock_reason = "operator liquidation: " + reason;
            portfolio_monitor_.lock(lock_reason);
            lock_portfolio(lock_reason);
            gateway_->cancel_all();
            note_flatten_skipped(gateway_->flatten_all(books_), "portfolio_flatten");
            logger_.log_fast("risk", "WARN", "portfolio_flatten_requested",
                             std::string("\"source\":\"") + json_escape(source) +
                                 "\",\"reason\":\"" + json_escape(reason) + "\"");
        }
        if (api_portfolio_ack_requested_.exchange(false, std::memory_order_acq_rel)) {
            std::string source;
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                source = api_portfolio_ack_source_;
            }
            const int64_t equity = portfolio_equity_paise();
            portfolio_monitor_.acknowledge(equity, ist_yyyymmdd());
            risk_.set_portfolio_lock(false);
            drop_pending_flatten("portfolio_flatten");  // MFT-156: the review decided to keep the book
            publish_portfolio_view(true);
            logger_.log_fast("risk", "WARN", "portfolio_lock_acknowledged",
                             std::string("\"source\":\"") + json_escape(source) +
                                 "\",\"rebased_equity_paise\":" + std::to_string(equity));
        }
        if (api_overnight_ack_requested_.exchange(false, std::memory_order_acq_rel)) {
            risk_.acknowledge_overnight_position_guard();
            logger_.log_fast("risk", "WARN", "overnight_position_guard_acknowledged",
                             "\"source\":\"internal_api\"");
        }
        if (api_resume_requested_.exchange(false, std::memory_order_acq_rel)) {
            std::string source, reason;
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                source = api_resume_source_;
                reason = api_resume_reason_;
            }
            trading_paused_.store(false, std::memory_order_release);
            logger_.log_fast("risk", "INFO", "trading_resumed",
                             std::string("\"source\":\"") + json_escape(source) +
                                 "\",\"reason\":\"" + json_escape(reason) + "\"");
        }
        if (api_pause_requested_.exchange(false, std::memory_order_acq_rel)) {
            std::string source, reason;
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                source = api_pause_source_;
                reason = api_pause_reason_;
            }
            trading_paused_.store(true, std::memory_order_release);
            logger_.log_fast("risk", "WARN", "trading_paused",
                             std::string("\"source\":\"") + json_escape(source) +
                                 "\",\"reason\":\"" + json_escape(reason) + "\"");
        }

        std::vector<OrderId> cancel_ids;
        {
            std::lock_guard<std::mutex> lock(api_control_mutex_);
            cancel_ids.swap(api_cancel_requests_);
        }
        for (OrderId id : cancel_ids) {
            if (gateway_->cancel(id)) {
                logger_.log_fast("orders", "INFO", "api_cancel_queued",
                                 std::string("\"cl_ord_id\":") + std::to_string(id));
            }
        }

        if (api_kill_requested_.exchange(false, std::memory_order_acq_rel)) {
            std::string reason, source;
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                reason = api_kill_reason_.empty() ? "internal api" : api_kill_reason_;
                source = api_kill_source_;
            }
            trading_paused_.store(true, std::memory_order_release);
            risk_.trigger_kill_switch(reason);
            kill_flatten(reason);
            metrics.kill_switches++;
            logger_.log_fast("risk", "ERROR", "api_kill_switch_triggered",
                             std::string("\"reason\":\"") + json_escape(reason) +
                                 "\",\"source\":\"" + json_escape(source) + "\"");
        }
    }

    bool force_reload_config(const std::string& source, const std::string& reason) {
        if (cfg_.config_path.empty()) return false;
        try {
            ProdConfig candidate = load_config(cfg_.config_path);
            const std::string old_strategy = cfg_.active_strategy;
            cfg_ = apply_hot_reload_safe_fields(cfg_, candidate);
            risk_.update_config(cfg_);
            session_manager_.update_config(cfg_);
            gateway_->update_config(cfg_);
            apply_pnl_brokerage();  // MFT-160: identical to startup; a reload changes nothing
            if (!strategy_ || cfg_.active_strategy != old_strategy) {
                strategy_ = make_strategy(cfg_);
                warn_if_strategy_unsupported();
                strategy_->on_session_phase(last_session_phase_);
            } else {
                strategy_->update_config(cfg_);
            }
            publish_api_config_state();
            logger_.log_fast("system", "INFO", "config_reloaded_by_api",
                             std::string("\"config_path\":\"") + cfg_.config_path.string() +
                                 "\",\"source\":\"" + json_escape(source) +
                                 "\",\"reason\":\"" + json_escape(reason) + "\"");
            return true;
        } catch (const std::exception& e) {
            logger_.log_fast("system", "ERROR", "config_reload_failed",
                             std::string("\"error\":\"") + json_escape(e.what()) +
                                 "\",\"source\":\"" + json_escape(source) +
                                 "\",\"reason\":\"" + json_escape(reason) + "\"");
            return false;
        }
    }

    InternalApiResponse handle_internal_api(std::string_view method,
                                            std::string_view path,
                                            std::string_view body) {
        const bool is_get = method == "GET";
        const bool is_post = method == "POST";
        if (is_get && (path == "/" || path == "/healthz" || path == "/readyz")) {
            return {200, "text/plain", "ok\n"};
        }
        if (is_get && path == "/metrics") {
            return {200, "text/plain; version=0.0.4", render_prometheus_metrics()};
        }
        if (is_get && path == "/internal/events") {
            return {200, "text/event-stream", render_internal_event_stream()};
        }
        if (is_get && path == "/internal/latency") return json_response(render_latency_json());
        if (is_get && path == "/internal/health") return json_response(render_health_json());
        if (is_get && path == "/internal/positions") return json_response(render_positions_json());
        if (is_get && path == "/internal/pnl") return json_response(render_pnl_json());
        if (is_get && path == "/internal/risk_metrics") return json_response(render_risk_metrics_json());
        if (is_get && path == "/internal/orders") return json_response(render_orders_json());
        if ((is_get || is_post) && path == "/internal/order/dry-run") {
            return json_response("{\"ok\":true,\"accepted\":true,\"paper_trade\":" +
                                 std::string(cfg_.paper_trade ? "true" : "false") + "}\n");
        }
        if (is_post && path == "/internal/killswitch") {
            const std::string reason = extract_json_string(body, "reason", "internal api kill switch");
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                api_kill_reason_ = reason;
                api_kill_source_ = internal_api_server_.current_client_address();
            }
            api_kill_requested_.store(true, std::memory_order_release);
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"killswitch\"}\n", 202);
        }
        if (is_post && path == "/internal/pause") {
            const std::string reason = extract_json_string(body, "reason", "internal api pause");
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                api_pause_reason_ = reason;
                api_pause_source_ = internal_api_server_.current_client_address();
            }
            api_pause_requested_.store(true, std::memory_order_release);
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"pause\"}\n", 202);
        }
        if (is_post && path == "/internal/resume") {
            const std::string reason = extract_json_string(body, "reason", "internal api resume");
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                api_resume_reason_ = reason;
                api_resume_source_ = internal_api_server_.current_client_address();
            }
            api_resume_requested_.store(true, std::memory_order_release);
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"resume\"}\n", 202);
        }
        // MFT-152 step 4: the human review of a portfolio lock decided to
        // continue. Clears the lock and re-bases peak and day baseline.
        // MFT-152 step 5: the explicit, audited liquidation of the delivery book
        // (a kill no longer does it). Cancels, flattens everything, locks.
        if (is_post && path == "/internal/portfolio/flatten") {
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                api_portfolio_flatten_source_ = internal_api_server_.current_client_address();
                api_portfolio_flatten_reason_ = extract_json_string(body, "reason", "internal api portfolio flatten");
            }
            api_portfolio_flatten_requested_.store(true, std::memory_order_release);
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"portfolio_flatten\"}\n", 202);
        }
        if (is_post && path == "/internal/portfolio/acknowledge") {
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                api_portfolio_ack_source_ = internal_api_server_.current_client_address();
            }
            api_portfolio_ack_requested_.store(true, std::memory_order_release);
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"portfolio_lock_acknowledge\"}\n", 202);
        }
        if (is_post && path == "/internal/overnight/acknowledge") {
            api_overnight_ack_requested_.store(true, std::memory_order_release);
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"overnight_guard_acknowledge\"}\n", 202);
        }
        if (is_post && path == "/internal/config/reload") {
            const std::string reason = extract_json_string(body, "reason", "internal api config reload");
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                api_reload_reason_ = reason;
                api_reload_source_ = internal_api_server_.current_client_address();
            }
            api_reload_requested_.store(true, std::memory_order_release);
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"reload_config\"}\n", 202);
        }
        if (is_post && path == "/internal/promote") {
            PromotionState current = promotion_state_.load(std::memory_order_acquire);
            if (current != PromotionState::STANDBY) {
                return json_response("{\"ok\":false,\"error\":\"invalid_promotion_state\",\"current\":\"" +
                                     std::string(to_string(current)) + "\"}\n", 400);
            }
            promotion_state_.store(PromotionState::ACTIVE, std::memory_order_release);
            logger_.log_fast("system", "INFO", "engine_promoted_to_active");
            return json_response("{\"ok\":true,\"action\":\"promote\",\"state\":\"ACTIVE\"}\n", 200);
        }
        if (is_post && path.starts_with("/internal/orders/") && path.ends_with("/cancel")) {
            const std::string_view id_part = path.substr(std::string_view("/internal/orders/").size());
            const size_t slash = id_part.find('/');
            const OrderId id = parse_order_id(id_part.substr(0, slash));
            if (id == 0) return json_response("{\"ok\":false,\"error\":\"bad_order_id\"}\n", 400);
            {
                std::lock_guard<std::mutex> lock(api_control_mutex_);
                api_cancel_requests_.push_back(id);
            }
            return json_response("{\"ok\":true,\"queued\":true,\"action\":\"cancel_order\"}\n", 202);
        }
        if (!is_get && !is_post) {
            return json_response("{\"ok\":false,\"error\":\"method_not_allowed\"}\n", 405);
        }
        return json_response("{\"ok\":false,\"error\":\"not_found\"}\n", 404);
    }

    InternalApiResponse json_response(std::string body, int status = 200) const {
        if (body.empty() || body.back() != '\n') body.push_back('\n');
        return {status, "application/json", std::move(body)};
    }

public:
    // MFT-110: continuously incorporate drops from MarketDataRecorder and
    // AsyncJsonLogger into latest_metrics_ on every publish cycle so GET /metrics
    // reflects drops in real time rather than only upon session shutdown.
    void publish_metrics(const Metrics& metrics) {
        {
            std::lock_guard<std::mutex> lock(latest_metrics_mutex_);
            latest_metrics_ = metrics;
            latest_metrics_.dropped_messages += logger_.dropped() + market_data_recorder_.dropped();
        }
        publish_portfolio_view();
        log_latency_snapshot_if_due(metrics);
        write_heartbeat_if_due();
    }

    Metrics metrics_snapshot() const {
        std::lock_guard<std::mutex> lock(latest_metrics_mutex_);
        return latest_metrics_;
    }

    uint64_t tick_count_per_minute(int64_t now_wall_ns = 0) const {
        if (now_wall_ns <= 0) now_wall_ns = system_now_ns();
        return rolling_rate_tracker_.rate_last_minute(now_wall_ns);
    }

    void record_tick_timestamp_ns(int64_t now_wall_ns) {
        last_tick_wall_ns_.store(now_wall_ns, std::memory_order_release);
        rolling_rate_tracker_.record_tick(now_wall_ns);
    }

    std::string render_health_json(int64_t now_wall = 0) const {
        const Metrics m = metrics_snapshot();
        const auto books = book_snapshot();
        if (now_wall <= 0) now_wall = system_now_ns();
        int64_t last_tick = last_tick_wall_ns_.load(std::memory_order_acquire);
        if (last_tick <= 0) last_tick = now_wall;
        const uint64_t ticks_last_min = rolling_rate_tracker_.rate_last_minute(now_wall);
        const ApiConfigState config = api_config_state();
        std::ostringstream out;
        out << "{\"ok\":true"
            << ",\"mode\":\"" << json_escape(config.mode) << "\""
            << ",\"paper_trade\":" << (config.paper_trade ? "true" : "false")
            << ",\"strategy\":{\"active\":\"" << json_escape(config.active_strategy) << "\""
            << ",\"observe_only\":" << (config.observe_only ? "true" : "false")
            << ",\"constructible\":" << (config.strategy_constructible ? "true" : "false") << "}"
            << ",\"market_data_queue\":{\"depth\":" << market_data_queue_.size_approx()
            << ",\"capacity\":" << market_data_queue_.capacity() << "}"
            << ",\"gateway\":{\"kind\":\"" << gateway_kind_ << "\""
            << ",\"last_reject\":\"" << to_string(m.last_reject_reason) << "\""
            << ",\"rejects_by_reason\":{";
        bool first_reject = true;
        for (size_t i = 0; i < m.rejects_by_reason.size(); ++i) {
            if (m.rejects_by_reason[i] == 0) continue;
            out << (first_reject ? "" : ",") << "\"" << to_string(static_cast<RejectReason>(i)) << "\":"
                << m.rejects_by_reason[i];
            first_reject = false;
        }
        out << "}}"
            << ",\"sandbox_shadow\":" << render_sandbox_shadow_json()
            << ",\"paused\":" << (trading_paused_.load(std::memory_order_acquire) ? "true" : "false")
            << ",\"promotion_state\":\"" << to_string(promotion_state_.load(std::memory_order_acquire)) << "\""
            << ",\"risk_locked\":" << (risk_.locked() ? "true" : "false")
            << ",\"overnight_position_guard\":" << (risk_.overnight_position_guard_locked() ? "true" : "false")
            << ",\"feed_stale\":" << (feed_is_stale(now_wall) ? "true" : "false")
            << ",\"feed_staleness_timeout_ms\":" << cfg_.feed_staleness_timeout_ms
            << ",\"last_tick_timestamp\":" << last_tick
            << ",\"tick_count_per_minute\":" << ticks_last_min
            << ",\"latency\":" << render_latency_payload(m)
            << ",\"messages\":" << m.messages
            << ",\"orders\":" << m.orders
            << ",\"fills\":" << m.fills
            << ",\"shallow_depth_drops\":" << m.shallow_depth_drops
            << ",\"feed_quality\":{\"inter_tick_gap_us\":" << m.feed_inter_tick_gap_us
            << ",\"currentts_observations\":" << m.feed_currentts_observations
            << ",\"currentts_regressions\":" << m.feed_currentts_regressions << "}"
            << ",\"instruments\":{";
        for (size_t i = 0; i < books.size(); ++i) {
            const auto& b = books[i];
            if (i) out << ",";
            out << "\"" << json_escape(b.symbol) << "\":{"
                << "\"bid\":" << paise_to_rupees(b.bid)
                << ",\"ask\":" << paise_to_rupees(b.ask)
                << ",\"mid\":" << paise_to_rupees(b.mid)
                << ",\"last_price\":" << paise_to_rupees(b.last_price)
                << ",\"ltp\":" << paise_to_rupees(b.last_price)
                << ",\"bid_qty\":" << b.bid_qty
                << ",\"ask_qty\":" << b.ask_qty
                << ",\"seq\":" << b.seq
                << ",\"bids\":" << render_levels(b.bids)
                << ",\"asks\":" << render_levels(b.asks)
                << "}";
        }
        out << "}}\n";
        return out.str();
    }

    // [[price_rupees, qty], ...] for populated levels only; an index book or a
    // shallow snapshot legitimately fills fewer than kBookDepth slots.
    static std::string render_levels(const std::array<Level, kBookDepth>& levels) {
        std::ostringstream out;
        out << "[";
        bool first = true;
        for (const auto& level : levels) {
            if (level.price <= 0 || level.qty <= 0) continue;
            out << (first ? "" : ",") << "[" << paise_to_rupees(level.price) << "," << level.qty << "]";
            first = false;
        }
        out << "]";
        return out.str();
    }

    // MFT-110: public accessor for testing market-data recorder drops
    MarketDataRecorder& market_data_recorder_for_test() { return market_data_recorder_; }
    // MFT-152 step 5: read-only views for the kill-semantics tests.
    const PositionPnL& pnl_for_test() const { return pnl_; }
    const PortfolioRiskState& portfolio_state_for_test() const { return portfolio_monitor_.state(); }

    // MFT-110: live Prometheus metrics endpoint renderer.
    // Emits normalized message counts, orders, fills, cancels, amends, drops,
    // reconnects, book gaps, stale feeds, malformed messages, heartbeats,
    // soft limit warnings, rejects, PnL gauges, kill switch state, and latency histograms.
    std::string render_prometheus_metrics() const {
        const Metrics m = metrics_snapshot();
        std::ostringstream out;
        out << "# HELP void_systems_messages_total Normalized market-data events processed\n";
        out << "# TYPE void_systems_messages_total counter\n";
        out << "void_systems_messages_total " << m.messages << "\n";

        out << "# HELP void_systems_orders_total Orders submitted\n";
        out << "# TYPE void_systems_orders_total counter\n";
        out << "void_systems_orders_total " << m.orders << "\n";

        out << "# HELP void_systems_fills_total Execution fills\n";
        out << "# TYPE void_systems_fills_total counter\n";
        out << "void_systems_fills_total " << m.fills << "\n";

        out << "# HELP void_systems_cancels_total Order cancels\n";
        out << "# TYPE void_systems_cancels_total counter\n";
        out << "void_systems_cancels_total " << m.cancels << "\n";

        out << "# HELP void_systems_amends_total Order amends\n";
        out << "# TYPE void_systems_amends_total counter\n";
        out << "void_systems_amends_total " << m.amends << "\n";

        out << "# HELP void_systems_dropped_messages_total Dropped market-data or log messages\n";
        out << "# TYPE void_systems_dropped_messages_total counter\n";
        out << "void_systems_dropped_messages_total " << m.dropped_messages << "\n";

        out << "# HELP void_systems_reconnects_total Feed reconnect events\n";
        out << "# TYPE void_systems_reconnects_total counter\n";
        out << "void_systems_reconnects_total " << m.reconnects << "\n";

        out << "# HELP void_systems_book_gaps_total Detected order-book sequence gaps\n";
        out << "# TYPE void_systems_book_gaps_total counter\n";
        out << "void_systems_book_gaps_total " << m.book_gaps << "\n";

        out << "# HELP void_systems_stale_feed_events_total Rejected stale feed updates\n";
        out << "# TYPE void_systems_stale_feed_events_total counter\n";
        out << "void_systems_stale_feed_events_total " << m.stale_feed_events << "\n";

        out << "# HELP void_systems_shallow_depth_drops_total Feed ticks dropped below the required book depth\n";
        out << "# TYPE void_systems_shallow_depth_drops_total counter\n";
        out << "void_systems_shallow_depth_drops_total " << m.shallow_depth_drops << "\n";

        out << "# HELP void_systems_malformed_messages_total Malformed feed messages\n";
        out << "# TYPE void_systems_malformed_messages_total counter\n";
        out << "void_systems_malformed_messages_total " << m.malformed_messages << "\n";

        out << "# HELP void_systems_heartbeats_total Feed heartbeat messages\n";
        out << "# TYPE void_systems_heartbeats_total counter\n";
        out << "void_systems_heartbeats_total " << m.heartbeats << "\n";

        out << "# HELP void_systems_soft_limit_warnings_total Soft risk-limit warnings\n";
        out << "# TYPE void_systems_soft_limit_warnings_total counter\n";
        out << "void_systems_soft_limit_warnings_total " << m.soft_limit_warnings << "\n";

        out << "# HELP void_systems_feed_inter_tick_gap_us_total Cumulative source-time between successive feed events\n";
        out << "# TYPE void_systems_feed_inter_tick_gap_us_total counter\n";
        out << "void_systems_feed_inter_tick_gap_us_total " << m.feed_inter_tick_gap_us << "\n";
        out << "# HELP void_systems_feed_currentts_observations_total Feed events sourced from Upstox currentTs\n";
        out << "# TYPE void_systems_feed_currentts_observations_total counter\n";
        out << "void_systems_feed_currentts_observations_total " << m.feed_currentts_observations << "\n";
        out << "# HELP void_systems_feed_currentts_regressions_total Non-monotonic Upstox currentTs observations\n";
        out << "# TYPE void_systems_feed_currentts_regressions_total counter\n";
        out << "void_systems_feed_currentts_regressions_total " << m.feed_currentts_regressions << "\n";

        out << "# HELP void_systems_rejects_total Order rejects\n";
        out << "# TYPE void_systems_rejects_total counter\n";
        uint64_t rejects = 0;
        for (const auto count : m.rejects_by_reason) rejects += count;
        out << "void_systems_rejects_total " << rejects << "\n";

        out << "# HELP void_systems_daily_pnl_paise Daily PnL in paise\n";
        out << "# TYPE void_systems_daily_pnl_paise gauge\n";
        out << "void_systems_daily_pnl_paise " << pnl_.daily_pnl() << "\n";

        out << "# HELP void_systems_realized_pnl_paise Realized PnL in paise\n";
        out << "# TYPE void_systems_realized_pnl_paise gauge\n";
        out << "void_systems_realized_pnl_paise " << pnl_.realized_pnl() << "\n";

        out << "# HELP void_systems_unrealized_pnl_paise Unrealized PnL in paise\n";
        out << "# TYPE void_systems_unrealized_pnl_paise gauge\n";
        out << "void_systems_unrealized_pnl_paise " << pnl_.unrealized_pnl() << "\n";

        out << "# HELP void_systems_max_drawdown_paise Peak-to-trough drawdown in paise\n";
        out << "# TYPE void_systems_max_drawdown_paise gauge\n";
        out << "void_systems_max_drawdown_paise " << pnl_.max_drawdown() << "\n";

        out << "# HELP void_systems_gross_exposure_paise Gross exposure in paise\n";
        out << "# TYPE void_systems_gross_exposure_paise gauge\n";
        out << "void_systems_gross_exposure_paise " << pnl_.gross_exposure() << "\n";

        out << "# HELP void_systems_kill_switches_total Kill switch activations\n";
        out << "# TYPE void_systems_kill_switches_total counter\n";
        out << "void_systems_kill_switches_total " << m.kill_switches << "\n";

        out << "# HELP void_systems_risk_locked Risk kill switch state\n";
        out << "# TYPE void_systems_risk_locked gauge\n";
        out << "void_systems_risk_locked " << (risk_.locked() ? 1 : 0) << "\n";
        out << "# HELP void_systems_overnight_position_guard Overnight position guard state\n";
        out << "# TYPE void_systems_overnight_position_guard gauge\n";
        out << "void_systems_overnight_position_guard " << (risk_.overnight_position_guard_locked() ? 1 : 0) << "\n";

        out << "# HELP void_systems_trading_paused Trading pause state\n";
        out << "# TYPE void_systems_trading_paused gauge\n";
        out << "void_systems_trading_paused " << (trading_paused_.load(std::memory_order_acquire) ? 1 : 0) << "\n";

        out << "# HELP void_systems_feed_stale Feed has exceeded the in-process staleness threshold\n";
        out << "# TYPE void_systems_feed_stale gauge\n";
        out << "void_systems_feed_stale " << (feed_is_stale() ? 1 : 0) << "\n";

        out << "# HELP void_systems_latency_us Trading latency histogram in microseconds\n";
        out << "# TYPE void_systems_latency_us histogram\n";
        emit_latency_histogram(out, "feed_to_signal", m.feed_to_signal_hist);
        emit_latency_histogram(out, "signal", m.signal_hist);
        emit_latency_histogram(out, "risk", m.risk_hist);
        emit_latency_histogram(out, "gateway", m.gateway_hist);
        emit_latency_histogram(out, "fill", m.fill_hist);
        emit_latency_histogram(out, "end_to_end", m.end_to_end_hist);

        for (const auto& [symbol, qty] : pnl_.open_positions()) {
            out << "void_systems_position_qty{symbol=\"" << json_escape(symbol) << "\"} " << qty << "\n";
        }
        return out.str();
    }

private:

    std::string render_internal_event_stream() const {
        const Metrics m = metrics_snapshot();
        std::ostringstream out;
        out << "retry: 1000\n"
            << "event: HEALTH\n"
            << "data: {\"type\":\"HEALTH\",\"messages\":" << m.messages
            << ",\"orders\":" << m.orders
            << ",\"fills\":" << m.fills
            << ",\"paused\":" << (trading_paused_.load(std::memory_order_acquire) ? "true" : "false")
            << ",\"risk_locked\":" << (risk_.locked() ? "true" : "false")
            << ",\"last_tick_timestamp\":" << last_tick_wall_ns_.load(std::memory_order_acquire)
            << "}\n\n";
        if (risk_.locked() || risk_.overnight_position_guard_locked()) {
            out << "event: RISK_BREACH\n"
                << "data: {\"type\":\"RISK_BREACH\",\"reason\":\""
                << json_escape(risk_.locked() ? risk_.kill_reason() : risk_.overnight_position_guard_reason())
                << "\"}\n\n";
        }
        return out.str();
    }

    std::string render_positions_json() const {
        const auto positions = pnl_.open_positions();
        const auto books = book_snapshot();
        std::ostringstream out;
        out << "{\"positions\":{";
        for (size_t i = 0; i < positions.size(); ++i) {
            const auto& [symbol, qty] = positions[i];
            PriceTicks mark = 0;
            for (const auto& book : books) {
                if (book.symbol == symbol) {
                    mark = book.last_price > 0 ? book.last_price : book.mid;
                    break;
                }
            }
            if (i) out << ",";
            out << "\"" << json_escape(symbol) << "\":{"
                << "\"qty\":" << qty
                << ",\"quantity\":" << qty
                << ",\"mark_price\":" << paise_to_rupees(mark)
                << ",\"price\":" << paise_to_rupees(mark)
                << ",\"value\":" << paise_to_rupees(safe_notional(mark, std::llabs(qty)))
                << ",\"value_paise\":" << safe_notional(mark, std::llabs(qty))
                << ",\"product\":\"" << to_string(pnl_.position_product(symbol)) << "\""  // MFT-162
                << "}";
        }
        out << "},\"count\":" << positions.size() << "}\n";
        return out.str();
    }

    std::string render_pnl_json() const {
        const int64_t realized = pnl_.realized_pnl();
        const int64_t unrealized = pnl_.unrealized_pnl();
        const int64_t total = realized + unrealized;
        std::ostringstream out;
        out << "{\"realized_pnl_paise\":" << realized
            << ",\"unrealized_pnl_paise\":" << unrealized
            << ",\"total_pnl_paise\":" << total
            << ",\"daily_pnl_paise\":" << pnl_.daily_pnl()
            << ",\"weekly_pnl_paise\":" << pnl_.weekly_pnl()
            << ",\"monthly_pnl_paise\":" << pnl_.monthly_pnl()
            << ",\"max_drawdown_paise\":" << pnl_.max_drawdown()
            << ",\"gross_exposure_paise\":" << pnl_.gross_exposure()
            << ",\"by_symbol\":{";
        const auto rows = pnl_.symbol_pnl();
        for (size_t i = 0; i < rows.size(); ++i) {
            const auto& row = rows[i];
            if (i) out << ",";
            out << "\"" << json_escape(row.symbol) << "\":{"
                << "\"net_qty\":" << row.net_qty
                << ",\"avg_price\":" << paise_to_rupees(row.avg_price)
                << ",\"avg_known\":" << (row.avg_known ? "true" : "false")
                << ",\"mark_price\":" << paise_to_rupees(row.mark)
                << ",\"realized_pnl_paise\":" << row.realized_pnl
                << ",\"unrealized_pnl_paise\":" << row.unrealized_pnl
                << ",\"product\":\"" << to_string(row.product) << "\""  // MFT-162
                << "}";
        }
        out << "}}\n";
        return out.str();
    }

    std::string render_risk_metrics_json() const {
        const Metrics m = metrics_snapshot();
        uint64_t rejects = 0;
        for (const auto count : m.rejects_by_reason) rejects += count;
        const double reject_rate = m.orders == 0 ? 0.0 : static_cast<double>(rejects) / static_cast<double>(m.orders);
        const double fill_rate = m.orders == 0 ? 0.0 : static_cast<double>(m.fills) / static_cast<double>(m.orders);
        const double cancel_rate = m.orders == 0 ? 0.0 : static_cast<double>(m.cancels) / static_cast<double>(m.orders);
        const double latency_ms = m.messages == 0 ? 0.0 : static_cast<double>(m.end_to_end_us) / static_cast<double>(m.messages) / 1000.0;
        std::ostringstream out;
        out << "{\"risk_locked\":" << (risk_.locked() ? "true" : "false")
            << ",\"kill_reason\":\"" << json_escape(risk_.kill_reason()) << "\""
            << ",\"overnight_position_guard\":" << (risk_.overnight_position_guard_locked() ? "true" : "false")
            << ",\"overnight_position_guard_reason\":\""
            << json_escape(risk_.overnight_position_guard_reason()) << "\""
            << ",\"paused\":" << (trading_paused_.load(std::memory_order_acquire) ? "true" : "false")
            << ",\"gross_exposure_paise\":" << pnl_.gross_exposure()
            << ",\"daily_pnl_paise\":" << pnl_.daily_pnl()
            << ",\"daily_loss_limit_paise\":" << cfg_.daily_loss_limit_paise
            << ",\"intraday_pnl_paise\":" << pnl_.intraday_total_pnl()  // MFT-162: what the limit judges
            << ",\"orders\":" << m.orders
            << ",\"fills\":" << m.fills
            << ",\"cancels\":" << m.cancels
            << ",\"rejects\":" << rejects
            << ",\"rejection_rate\":" << reject_rate
            << ",\"reject_rate\":" << reject_rate
            << ",\"fill_rate\":" << fill_rate
            << ",\"cancel_rate\":" << cancel_rate
            << ",\"order_rate\":" << m.orders
            << ",\"pnl_per_trade\":" << (m.fills == 0 ? 0.0 : static_cast<double>(pnl_.total_pnl()) / static_cast<double>(m.fills))
            << ",\"latency_ms\":" << latency_ms
            << ",\"book_gaps\":" << m.book_gaps
            << ",\"stale_feed_events\":" << m.stale_feed_events
            << ",\"kill_switches\":" << m.kill_switches;
        {  // MFT-156: positions a flatten could not reach yet
            std::lock_guard<std::mutex> lock(pending_flatten_mutex_);
            out << ",\"flatten_pending\":" << pending_flatten_.size() << ",\"flatten_pending_symbols\":[";
            bool first = true;
            for (const auto& [symbol, cause] : pending_flatten_) {
                out << (first ? "" : ",") << "{\"symbol\":\"" << json_escape(symbol) << "\",\"cause\":\""
                    << json_escape(cause) << "\"}";
                first = false;
            }
            out << "]";
        }
        {  // MFT-162: the delivery book against its limits (MFT-046 values)
            std::lock_guard<std::mutex> lock(portfolio_view_mutex_);
            const PortfolioView& v = portfolio_view_;
            out << ",\"portfolio\":{\"locked\":" << (v.locked ? "true" : "false")
                << ",\"reason\":\"" << json_escape(v.reason) << "\""
                << ",\"capital_paise\":" << static_cast<int64_t>(cfg_.portfolio_capital_inr * 100.0)
                << ",\"equity_paise\":" << v.equity_paise
                << ",\"peak_equity_paise\":" << v.peak_equity_paise
                << ",\"day_baseline_paise\":" << v.day_baseline_paise
                << ",\"max_drawdown_pct\":" << cfg_.portfolio_max_drawdown_pct
                << ",\"max_day_loss_pct\":" << cfg_.portfolio_max_day_loss_pct
                << ",\"paced_intents\":" << v.paced_intents << "}";
        }
        out << "}\n";
        return out.str();
    }

    std::string render_orders_json() const {
        const auto orders = oms_.open_orders();
        const int64_t ts = system_now_ns();
        std::ostringstream out;
        out << "{\"orders\":[";
        for (size_t i = 0; i < orders.size(); ++i) {
            const auto& order = orders[i];
            if (i) out << ",";
            out << "{\"id\":" << order.client_order_id
                << ",\"client_order_id\":" << order.client_order_id
                << ",\"exchange_order_id\":\"" << json_escape(order.exchange_order_id) << "\""
                << ",\"symbol\":\"" << json_escape(order.symbol) << "\""
                << ",\"side\":\"" << to_string(order.side) << "\""
                << ",\"type\":\"" << to_string(order.type) << "\""
                << ",\"status\":\"" << to_string(order.status) << "\""
                << ",\"qty\":" << order.qty
                << ",\"filled_qty\":" << order.filled_qty
                << ",\"leaves_qty\":" << order.leaves_qty()
                << ",\"price\":" << paise_to_rupees(order.price)
                << ",\"price_paise\":" << order.price
                << ",\"timestamp_ns\":" << ts
                << ",\"tag\":\"" << json_escape(order.tag) << "\""
                << "}";
        }
        out << "],\"count\":" << orders.size() << "}\n";
        return out.str();
    }

    std::string render_latency_json() const {
        const Metrics m = metrics_snapshot();
        std::ostringstream out;
        out << render_latency_payload(m) << "\n";
        return out.str();
    }

    static void append_latency_stage(std::ostringstream& out, const char* stage,
                                     const LatencyHistogram& hist, uint64_t total_us) {
        const uint64_t count = hist.count();
        out << "\"" << stage << "\":{"
            << "\"count\":" << count
            << ",\"total_us\":" << total_us
            << ",\"avg_us\":" << (count == 0 ? 0.0 : static_cast<double>(total_us) / static_cast<double>(count))
            << ",\"p50_us\":" << hist.percentile_upper_bound(0.50)
            << ",\"p95_us\":" << hist.percentile_upper_bound(0.95)
            << ",\"p99_us\":" << hist.percentile_upper_bound(0.99)
            << "}";
    }

    static std::string render_latency_payload(const Metrics& m) {
        std::ostringstream out;
        out << "{";
        append_latency_stage(out, "feed_to_signal", m.feed_to_signal_hist, m.feed_to_signal_us);
        out << ",";
        append_latency_stage(out, "signal", m.signal_hist, m.signal_us);
        out << ",";
        append_latency_stage(out, "risk", m.risk_hist, m.risk_us);
        out << ",";
        append_latency_stage(out, "gateway", m.gateway_hist, m.oms_us);
        out << ",";
        append_latency_stage(out, "fill", m.fill_hist, m.paper_fill_us);
        out << ",";
        append_latency_stage(out, "end_to_end", m.end_to_end_hist, m.end_to_end_us);
        out << "}";
        return out.str();
    }

    static std::string json_escape(std::string_view value) {
        std::string out;
        out.reserve(value.size());
        for (const char c : value) {
            switch (c) {
                case '\\': out += "\\\\"; break;
                case '"': out += "\\\""; break;
                case '\n': out += "\\n"; break;
                case '\r': out += "\\r"; break;
                case '\t': out += "\\t"; break;
                default: out.push_back(c); break;
            }
        }
        return out;
    }

    static void emit_latency_histogram(std::ostringstream& out, std::string_view stage, const LatencyHistogram& hist) {
        uint64_t cumulative = 0;
        for (size_t i = 0; i < LatencyHistogram::kLimits.size(); ++i) {
            cumulative += hist.buckets[i];
            out << "void_systems_latency_us_bucket{stage=\"" << stage << "\",le=\"" << LatencyHistogram::kLimits[i]
                << "\"} " << cumulative << "\n";
        }
        cumulative += hist.buckets[LatencyHistogram::kLimits.size()];
        out << "void_systems_latency_us_bucket{stage=\"" << stage << "\",le=\"+Inf\"} " << cumulative << "\n";
        out << "void_systems_latency_us_count{stage=\"" << stage << "\"} " << cumulative << "\n";
    }

    static std::string extract_json_string(std::string_view body,
                                           std::string_view key,
                                           std::string default_value) {
        const std::string needle = "\"" + std::string(key) + "\"";
        const size_t key_pos = body.find(needle);
        if (key_pos == std::string_view::npos) return default_value;
        const size_t colon = body.find(':', key_pos + needle.size());
        if (colon == std::string_view::npos) return default_value;
        const size_t first_quote = body.find('"', colon + 1);
        if (first_quote == std::string_view::npos) return default_value;
        std::string result;
        bool escaped = false;
        for (size_t i = first_quote + 1; i < body.size(); ++i) {
            const char c = body[i];
            if (escaped) {
                result.push_back(c);
                escaped = false;
            } else if (c == '\\') {
                escaped = true;
            } else if (c == '"') {
                return result.empty() ? default_value : result;
            } else {
                result.push_back(c);
            }
        }
        return default_value;
    }

    static OrderId parse_order_id(std::string_view value) {
        OrderId id = 0;
        for (const char c : value) {
            if (c < '0' || c > '9') return 0;
            id = id * 10 + static_cast<OrderId>(c - '0');
        }
        return id;
    }

    static int64_t system_now_ns() {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
    }

    void write_heartbeat_if_due() {
        if (cfg_.heartbeat_path.empty()) return;
        const int64_t now = system_now_ns();
        int64_t last = last_heartbeat_write_ns_.load(std::memory_order_acquire);
        if (now - last < 1'000'000'000LL) return;
        if (!last_heartbeat_write_ns_.compare_exchange_strong(
                last, now, std::memory_order_acq_rel, std::memory_order_acquire)) {
            return;
        }
        std::ofstream out(cfg_.heartbeat_path, std::ios::trunc);
        if (!out.is_open() && cfg_.heartbeat_path.has_parent_path()) {
            std::error_code ec;
            std::filesystem::create_directories(cfg_.heartbeat_path.parent_path(), ec);
            out.open(cfg_.heartbeat_path, std::ios::trunc);
        }
        if (out.is_open()) out << now << "\n";
    }

    // MFT-129: what the Upstox sandbox did with the shadowed paper orders.
    std::string render_sandbox_shadow_json() const {
        if (!sandbox_shadow_) {
            return std::string("{\"enabled\":false,\"reason\":\"") +
                   (!cfg_.paper_trade ? "not_paper" : !cfg_.sandbox_shadow_orders ? "off" : "no_sandbox_token") + "\"}";
        }
        const SandboxShadowStats s = sandbox_shadow_->stats();
        std::ostringstream out;
        out << "{\"enabled\":true,\"queued\":" << s.queued << ",\"dropped\":" << s.dropped
            << ",\"accepted\":" << s.accepted << ",\"rejected\":" << s.rejected
            << ",\"rate_limited\":" << s.rate_limited << ",\"cancelled\":" << s.cancelled
            << ",\"cancel_failed\":" << s.cancel_failed << ",\"ack_samples\":" << s.ack_samples
            << ",\"ack_p50_us\":" << s.ack_p50_us << ",\"ack_p95_us\":" << s.ack_p95_us
            << ",\"ack_p99_us\":" << s.ack_p99_us << ",\"ack_max_us\":" << s.ack_max_us
            << ",\"last_error\":\"" << json_escape(s.last_error) << "\"}";
        return out.str();
    }

    // Appended after Metrics::write_csv so metrics.csv (and the validation manifest
    // built from it) carries the broker's side next to paper's.
    void append_sandbox_shadow_csv(const std::filesystem::path& path) const {
        if (!sandbox_shadow_) return;
        const SandboxShadowStats s = sandbox_shadow_->stats();
        std::ofstream out(path, std::ios::app);
        out << "broker_shadow_queued," << s.queued << "\n"
            << "broker_shadow_dropped," << s.dropped << "\n"
            << "broker_accepted," << s.accepted << "\n"
            << "broker_rejected," << s.rejected << "\n"
            << "broker_rate_limited," << s.rate_limited << "\n"
            << "broker_cancelled," << s.cancelled << "\n"
            << "broker_cancel_failed," << s.cancel_failed << "\n"
            << "broker_ack_samples," << s.ack_samples << "\n"
            << "broker_ack_p50_us," << s.ack_p50_us << "\n"
            << "broker_ack_p95_us," << s.ack_p95_us << "\n"
            << "broker_ack_p99_us," << s.ack_p99_us << "\n"
            << "broker_ack_max_us," << s.ack_max_us << "\n";
    }

    // `is_supported_strategy` existed but was called only from the unit tests, so
    // a config naming a strategy this build cannot construct ran observe-only in
    // silence -- exactly what the factory's own comment promised would not
    // happen. Called from every site that constructs a strategy, including both
    // hot-reload paths, because that is where a stale name actually arrives.
    void warn_if_strategy_unsupported() {
        if (is_supported_strategy(cfg_.active_strategy, cfg_.paper_trade)) return;
        logger_.log_fast("system", "WARN", "active_strategy_unsupported",
                         std::string("\"active_strategy\":\"") + cfg_.active_strategy +
                             "\",\"paper_trade\":" + (cfg_.paper_trade ? "true" : "false") +
                             ",\"effect\":\"observe_only_substituted\"");
    }

    bool reconcile_existing_intent(const OrderIntent& intent, Metrics& metrics) {
        if (!is_limit_type(intent.type) || intent.tag.empty()) return false;

        const auto existing = oms_.find_open_order(intent.symbol, intent.side, intent.tag, intent.type);
        if (!existing) return false;

        if (existing->status == OrderStatus::PendingAck || existing->status == OrderStatus::CancelPending) {
            return true;
        }

        const bool price_matches = existing->price == intent.price;
        const bool qty_matches = existing->qty == intent.qty;
        if (price_matches && qty_matches && existing->leaves_qty() > 0) {
            return true;
        }

        if (intent_recently_touched(intent)) return true;

        if (existing->status == OrderStatus::Live && existing->filled_qty == 0) {
            const int64_t amend_start = now_ns();
            const bool amended = gateway_->amend(existing->client_order_id, intent.qty, intent.price);
            const uint64_t amend_us = static_cast<uint64_t>((now_ns() - amend_start) / 1000);
            metrics.oms_us += amend_us;
            metrics.gateway_hist.record(amend_us);
            if (amended) {
                mark_intent_touched(intent, now_ns());
                logger_.log_fast("orders", "INFO", "order_requote_amended",
                                 std::string("\"cl_ord_id\":") + std::to_string(existing->client_order_id) +
                                     ",\"symbol\":\"" + intent.symbol +
                                     "\",\"side\":\"" + to_string(intent.side) +
                                     "\",\"price_paise\":" + std::to_string(intent.price));
                return true;
            }
        }

        const int64_t cancel_start = now_ns();
        const bool cancelled = gateway_->cancel(existing->client_order_id);
        const uint64_t cancel_us = static_cast<uint64_t>((now_ns() - cancel_start) / 1000);
        metrics.oms_us += cancel_us;
        metrics.gateway_hist.record(cancel_us);
        if (cancelled) {
            mark_intent_touched(intent, now_ns());
            logger_.log_fast("orders", "INFO", "order_requote_cancelled",
                             std::string("\"cl_ord_id\":") + std::to_string(existing->client_order_id) +
                                 ",\"symbol\":\"" + intent.symbol +
                                 "\",\"side\":\"" + to_string(intent.side) + "\"");
        }
        return true;
    }

    void drain_reports(Metrics& metrics) {
        ExecutionReport report;
        while (gateway_->poll_report(report)) {
            if (report.type == ExecutionReport::Type::Fill) {
                metrics.fills++;
                metrics.paper_fill_us += 1;
                metrics.fill_hist.record(1);
                record_fill_and_maybe_pause(metrics);
            } else if (report.type == ExecutionReport::Type::Cancelled) {
                metrics.cancels++;
            } else if (report.type == ExecutionReport::Type::Amended) {
                metrics.amends++;
            }
        }
    }

    bool intent_recently_touched(const OrderIntent& intent) const {
        if (cfg_.quote_cooldown_ms == 0) return false;
        const int64_t cooldown_ns = static_cast<int64_t>(cfg_.quote_cooldown_ms) * 1'000'000LL;
        const int64_t current_ns = now_ns();
        for (const auto& state : intent_pacing_) {
            if (state.symbol == intent.symbol && state.tag == intent.tag && state.side == intent.side) {
                return state.last_action_ns > 0 && current_ns - state.last_action_ns < cooldown_ns;
            }
        }
        return false;
    }

    void mark_intent_touched(const OrderIntent& intent, int64_t action_ns) {
        if (cfg_.quote_cooldown_ms == 0) return;
        for (auto& state : intent_pacing_) {
            if (state.symbol == intent.symbol && state.tag == intent.tag && state.side == intent.side) {
                state.last_action_ns = action_ns;
                return;
            }
        }
        if (intent_pacing_.size() >= 64) intent_pacing_.erase(intent_pacing_.begin());
        intent_pacing_.push_back({intent.symbol, intent.tag, intent.side, action_ns});
    }

    void record_fill_and_maybe_pause(Metrics&) {
        if (cfg_.max_fills_per_minute == 0 || fill_limit_pause_triggered_) return;
        const int64_t current_ns = now_ns();
        fill_timestamps_[fill_timestamp_write_] = current_ns;
        fill_timestamp_write_ = (fill_timestamp_write_ + 1) % fill_timestamps_.size();
        fill_timestamp_count_ = std::min(fill_timestamp_count_ + 1, fill_timestamps_.size());
        size_t recent = 0;
        for (size_t i = 0; i < fill_timestamp_count_; ++i) {
            const int64_t ts = fill_timestamps_[i];
            if (ts > 0 && current_ns - ts <= 60'000'000'000LL) recent++;
        }
        if (recent > cfg_.max_fills_per_minute) {
            fill_limit_pause_triggered_ = true;
            trading_paused_.store(true, std::memory_order_release);
            gateway_->cancel_all();
            logger_.log_fast("risk", "WARN", "trading_paused",
                             std::string("\"reason\":\"max fills per minute\",\"fills_last_minute\":") +
                                 std::to_string(recent));
        }
    }

    void update_session_state(Metrics&) {
        const SessionStatus status = session_manager_.status();
        if (!session_phase_seen_ || status.phase != last_session_phase_) {
            session_phase_seen_ = true;
            last_session_phase_ = status.phase;
            if (strategy_) strategy_->on_session_phase(status.phase);
            logger_.log_fast("system", "INFO", "session_phase_changed",
                             std::string("\"phase\":\"") + to_string(status.phase) +
                                 "\",\"ist_seconds\":" + std::to_string(status.ist_seconds_since_midnight));
        }
    }

    bool handle_session_actions(Metrics& metrics) {
        const SessionStatus status = session_manager_.status();
        bool acted = false;
        // MFT-152: EOD flatten and square-off are intraday controls and act on
        // intraday positions only; a delivery position is held by design.
        if (cfg_.auto_eod_flatten && status.eod_flatten_due && !eod_flatten_triggered_) {
            eod_flatten_triggered_ = true;
            gateway_->cancel_all();
            note_flatten_skipped(gateway_->flatten_intraday(books_), "eod_flatten");
            if (const size_t dropped = delivery_pacer_.clear(); dropped > 0) {  // MFT-152 step 5
                logger_.log_fast("orders", "WARN", "paced_delivery_intents_dropped",
                                 std::string("\"count\":") + std::to_string(dropped) + ",\"cause\":\"eod\"");
            }
            logger_.log_fast("risk", "WARN", "eod_flatten_triggered",
                             std::string("\"ist_seconds\":") + std::to_string(status.ist_seconds_since_midnight));
            acted = true;
        }
        if (cfg_.auto_intraday_squareoff && status.square_off_due && !squareoff_triggered_) {
            squareoff_triggered_ = true;
            gateway_->cancel_all();
            note_flatten_skipped(gateway_->flatten_intraday(books_), "intraday_squareoff");
            metrics.kill_switches++;
            logger_.log_fast("risk", "ERROR", "intraday_squareoff_triggered",
                             std::string("\"ist_seconds\":") + std::to_string(status.ist_seconds_since_midnight));
            acted = true;
        }
        return acted;
    }

    // One intent through reconcile, cooldown and IExecutionGateway -> RiskGate
    // -> OMS. The per-tick loop's body, unchanged, so paced delivery intents
    // take exactly the same path with their own symbol's book (MFT-152 step 5).
    void submit_intent(const OrderIntent& intent, const L2OrderBook& target_book, Metrics& metrics) {
        if (reconcile_existing_intent(intent, metrics)) {
            drain_reports(metrics);
            return;
        }
        if (intent_recently_touched(intent)) {
            logger_.log_fast("orders", "INFO", "intent_skipped_quote_cooldown",
                             std::string("\"symbol\":\"") + intent.symbol +
                                 "\",\"side\":\"" + to_string(intent.side) +
                                 "\",\"tag\":\"" + json_escape(intent.tag) + "\"");
            return;
        }
        const int64_t gateway_start = now_ns();
        const OrderId id = gateway_->submit(intent, target_book);
        const uint64_t gateway_us = static_cast<uint64_t>((now_ns() - gateway_start) / 1000);
        const uint64_t risk_us = gateway_->last_risk_us();
        metrics.risk_us += risk_us;
        metrics.risk_hist.record(risk_us);
        metrics.oms_us += gateway_us;
        metrics.gateway_hist.record(gateway_us);
        if (gateway_->last_soft_warning()) metrics.soft_limit_warnings++;
        if (id == 0) {
            const RejectReason reason = gateway_->last_reject();
            if (reason != RejectReason::None) {
                metrics.record_reject(reason);
                if (reason == RejectReason::DailyLoss) {
                    risk_.trigger_kill_switch("daily loss limit");
                    kill_flatten("daily loss limit");
                    metrics.kill_switches++;
                }
            }
            return;
        }
        metrics.orders++;
        mark_intent_touched(intent, now_ns());
        drain_reports(metrics);
    }

    // MFT-152 step 5: released only while the book may trade at all.
    void release_paced_delivery_intents(Metrics& metrics) {
        if (delivery_pacer_.size() == 0) return;
        if (cfg_.observe_only || trading_paused_.load(std::memory_order_acquire) || risk_.locked() ||
            risk_.portfolio_locked() || !session_manager_.status().can_place_orders) {
            return;
        }
        const auto released = delivery_pacer_.release(now_ns(), [this](const OrderIntent& intent) {
            const L2OrderBook* target = books_.find(intent.symbol);
            return target != nullptr && target->mid() > 0;
        });
        for (const auto& intent : released) submit_intent(intent, *books_.find(intent.symbol), metrics);
    }

    // MFT-152 step 5 (ADR 0002 section 6, signed off): every kill path cancels
    // all orders and flattens INTRADAY positions; a delivery book is frozen by
    // the portfolio lock, not dumped at market. The kill switch itself still
    // blocks every order. Liquidation is POST /internal/portfolio/flatten.
    void kill_flatten(const std::string& reason) {
        gateway_->cancel_all();
        note_flatten_skipped(gateway_->flatten_intraday(books_), "kill: " + reason);
        const size_t dropped = delivery_pacer_.clear();
        if (pnl_.has_delivery_positions() && !risk_.portfolio_locked()) {
            const std::string lock_reason = "kill switch: " + reason;
            portfolio_monitor_.lock(lock_reason);
            lock_portfolio(lock_reason);
        }
        if (dropped > 0) {
            logger_.log_fast("orders", "WARN", "paced_delivery_intents_dropped",
                             std::string("\"count\":") + std::to_string(dropped) + ",\"cause\":\"kill\"");
        }
    }

    // MFT-160: brokerage is charged exactly once per order. The paper gateway
    // charges it itself (x (1 + GST), once per order), so PositionPnL must not;
    // the live Upstox gateway charges nothing, so PositionPnL does. Called at
    // startup and on every reload, so a reload changes nothing.
    void apply_pnl_brokerage() {
        pnl_.set_brokerage_per_executed_order(cfg_.paper_trade ? 0 : cfg_.brokerage_per_executed_order_paise);
    }

    // MFT-156: a flatten that could not reach a symbol (no book yet, no valid
    // mid, or refused) is remembered and retried on that symbol's next valid
    // book -- ONE symbol at a time, never a repeated full flatten, which in live
    // could double-sell while earlier flatten orders are still in flight.
    void note_flatten_skipped(const std::vector<std::string>& skipped, const std::string& cause) {
        if (skipped.empty()) return;
        std::lock_guard<std::mutex> lock(pending_flatten_mutex_);
        for (const auto& symbol : skipped) {
            pending_flatten_[symbol] = cause;
            logger_.log_fast("risk", "WARN", "flatten_pending",
                             std::string("\"symbol\":\"") + json_escape(symbol) + "\",\"cause\":\"" +
                                 json_escape(cause) + "\"");
        }
        pending_flatten_count_.store(pending_flatten_.size(), std::memory_order_release);
    }

    void retry_pending_flatten(const std::string& symbol) {
        if (pending_flatten_count_.load(std::memory_order_acquire) == 0) return;
        std::lock_guard<std::mutex> lock(pending_flatten_mutex_);
        const auto it = pending_flatten_.find(symbol);
        if (it == pending_flatten_.end()) return;
        if (!gateway_->flatten_symbol(symbol, books_)) return;  // still unreachable: keep waiting
        logger_.log_fast("risk", "WARN", "flatten_pending_done",
                         std::string("\"symbol\":\"") + json_escape(symbol) + "\",\"cause\":\"" +
                             json_escape(it->second) + "\"");
        pending_flatten_.erase(it);
        pending_flatten_count_.store(pending_flatten_.size(), std::memory_order_release);
    }

    void drop_pending_flatten(const std::string& cause) {
        std::lock_guard<std::mutex> lock(pending_flatten_mutex_);
        for (auto it = pending_flatten_.begin(); it != pending_flatten_.end();) {
            if (it->second != cause) {
                ++it;
                continue;
            }
            logger_.log_fast("risk", "WARN", "flatten_pending_dropped",
                             std::string("\"symbol\":\"") + json_escape(it->first) + "\",\"cause\":\"" +
                                 json_escape(cause) + "\"");
            it = pending_flatten_.erase(it);
        }
        pending_flatten_count_.store(pending_flatten_.size(), std::memory_order_release);
    }

    // MFT-152 step 4. Book equity = configured capital + delivery P&L.
    int64_t portfolio_equity_paise() const {
        return static_cast<int64_t>(cfg_.portfolio_capital_inr * 100.0) + pnl_.delivery_pnl();
    }

    static int ist_yyyymmdd() {
        const auto ist = std::chrono::system_clock::now() + std::chrono::minutes(330);
        const std::time_t t = std::chrono::system_clock::to_time_t(ist);
        std::tm tm{};
        gmtime_r(&t, &tm);
        return (tm.tm_year + 1900) * 10000 + (tm.tm_mon + 1) * 100 + tm.tm_mday;
    }

    void lock_portfolio(const std::string& reason) {
        risk_.set_portfolio_lock(true);
        delivery_pacer_.clear();  // MFT-152 step 5: nothing queued fires after a lock
        logger_.log_fast("risk", "CRITICAL", "portfolio_lock_triggered",
                         std::string("\"reason\":\"") + json_escape(reason) + "\"");
        publish_portfolio_view(true);
    }

    // MFT-162: the delivery book's state for the read-only API. Copied here, on
    // the engine thread, so the API thread never reads the monitor or the pacer.
    // At most every 200 ms from publish_metrics (which runs per message); a
    // lock or an acknowledgement publishes at once.
    void publish_portfolio_view(bool force = false) {
        const int64_t now = now_ns();
        if (!force && now - last_portfolio_view_ns_ < 200'000'000) return;
        last_portfolio_view_ns_ = now;
        const PortfolioRiskState& state = portfolio_monitor_.state();
        PortfolioView view{state.locked, state.reason, portfolio_equity_paise(), state.peak_equity_paise,
                           state.day_baseline_paise, delivery_pacer_.size()};
        std::lock_guard<std::mutex> lock(portfolio_view_mutex_);
        portfolio_view_ = std::move(view);
    }

    void maybe_check_portfolio_limits() {
        if (!pnl_.has_delivery_positions() || risk_.portfolio_locked()) return;
        if (!portfolio_limits_configured(cfg_)) {
            const std::string reason = "delivery positions held but portfolio limits are not configured";
            portfolio_monitor_.lock(reason);
            lock_portfolio(reason);
            return;
        }
        // Restored positions sit at cost until a live price arrives; judging a
        // drawdown on cost prices would read zero, so wait for every mark.
        if (!pnl_.delivery_positions_marked()) return;
        const PortfolioLimits limits{static_cast<int64_t>(cfg_.portfolio_capital_inr * 100.0),
                                     cfg_.portfolio_max_drawdown_pct, cfg_.portfolio_max_day_loss_pct};
        if (const auto breach = portfolio_monitor_.evaluate(portfolio_equity_paise(), limits, ist_yyyymmdd())) {
            lock_portfolio(*breach);
        }
    }

    void maybe_check_overnight_position_guard(Metrics&) {
        // MFT-152: "survived square-off" is only a fault for an intraday
        // position; a delivery position outside hours is the point of it.
        const auto positions = pnl_.open_intraday_positions();
        if (positions.empty()) {
            if (!risk_.overnight_position_guard_locked()) overnight_guard_latched_ = false;
            return;
        }

        if (overnight_guard_latched_) return;
        const SessionStatus status = session_manager_.status();
        if (status.phase == IndiaMarketPhase::Normal) return;

        overnight_guard_latched_ = true;
        risk_.trigger_overnight_position_guard("position survived square-off");
        gateway_->cancel_all();
        note_flatten_skipped(gateway_->flatten_intraday(books_), "overnight_guard");
        logger_.log_fast(
            "risk", "CRITICAL", "overnight_position_guard_triggered",
            std::string("\"phase\":\"") + to_string(status.phase) +
                "\",\"ist_seconds\":" + std::to_string(status.ist_seconds_since_midnight) +
                ",\"positions\":" + std::to_string(positions.size()));
    }

    ProdConfig cfg_;
    ConfigReloader config_reloader_;
    AsyncJsonLogger logger_;
    MarketDataRecorder market_data_recorder_;
    WriteAheadJournal journal_;
    OrderManager oms_;
    PositionPnL pnl_;
    RiskGate risk_;
    SessionManager session_manager_;
    FeedHandler feed_;
    FixedL2BookStore books_;
    UpstoxInstrumentMaster instrument_master_;
    bool instrument_master_loaded_ = false;
    SpscQueue<NormalizedMessage, kQueueCapacity> market_data_queue_;
    std::unique_ptr<IExecutionGateway> gateway_;
    std::unique_ptr<IStrategy> strategy_;
    std::vector<IntentPacingState> intent_pacing_;
    std::array<int64_t, 1024> fill_timestamps_{};
    size_t fill_timestamp_write_ = 0;
    size_t fill_timestamp_count_ = 0;
    bool fill_limit_pause_triggered_ = false;
    std::vector<OrderIntent> intents_buffer_;
    InternalAPIServer internal_api_server_;
    mutable std::mutex latest_metrics_mutex_;
    Metrics latest_metrics_;
    mutable std::mutex book_snapshot_mutex_;
    std::vector<ApiBookSnapshot> latest_books_;
    mutable std::mutex api_config_mutex_;
    ApiConfigState api_config_;
    const char* gateway_kind_ = "paper";  // set once in the constructor, never changed
    SandboxShadowGateway* sandbox_shadow_ = nullptr;  // owned by gateway_ when set (MFT-129)
    bool sandbox_shadow_missing_token_ = false;
    std::atomic<int64_t> last_tick_wall_ns_{0};
    int64_t last_source_ts_ns_ = 0;
    int64_t last_currentts_ns_ = 0;
    RollingRateTracker rolling_rate_tracker_;
    std::atomic<bool> trading_paused_{false};
    std::atomic<bool> api_kill_requested_{false};
    std::atomic<bool> api_pause_requested_{false};
    std::atomic<bool> api_resume_requested_{false};
    std::atomic<bool> api_overnight_ack_requested_{false};
    std::atomic<bool> api_portfolio_ack_requested_{false};  // MFT-152 step 4
    mutable std::mutex pending_flatten_mutex_;                 // MFT-156: read by the API thread
    std::map<std::string, std::string> pending_flatten_;      // symbol -> cause
    std::atomic<size_t> pending_flatten_count_{0};
    std::string api_portfolio_ack_source_;
    PortfolioRiskMonitor portfolio_monitor_;  // MFT-152 step 4
    DeliveryIntentPacer delivery_pacer_;       // MFT-152 step 5
    struct PortfolioView {                     // MFT-162: engine-thread copy for the API
        bool locked = false;
        std::string reason;
        int64_t equity_paise = 0;
        int64_t peak_equity_paise = 0;
        int64_t day_baseline_paise = 0;
        size_t paced_intents = 0;
    };
    mutable std::mutex portfolio_view_mutex_;
    PortfolioView portfolio_view_;
    int64_t last_portfolio_view_ns_ = 0;
    std::atomic<bool> api_portfolio_flatten_requested_{false};
    std::string api_portfolio_flatten_source_;
    std::string api_portfolio_flatten_reason_;
    std::atomic<bool> api_reload_requested_{false};
    std::atomic<PromotionState> promotion_state_{PromotionState::STARTUP};
    mutable std::mutex api_control_mutex_;
    std::string api_kill_reason_;
    std::string api_pause_reason_;
    // MFT-086: source address (from InternalAPIServer::current_client_address())
    // captured at request time, alongside reason where the endpoint didn't
    // already accept one (resume, reload -- kill/pause already had reason).
    std::string api_kill_source_;
    std::string api_pause_source_;
    std::string api_resume_source_;
    std::string api_resume_reason_;
    std::string api_reload_source_;
    std::string api_reload_reason_;
    std::vector<OrderId> api_cancel_requests_;
    std::atomic<int64_t> last_heartbeat_write_ns_{0};
    int64_t last_latency_log_ns_ = 0;
    int64_t last_config_reload_check_ns_ = 0;
    int64_t last_kill_switch_flag_check_ns_ = 0;
    std::filesystem::path kill_switch_flag_path_ = "runtime/kill_switch.flag";
    IndiaMarketPhase last_session_phase_ = IndiaMarketPhase::Closed;
    bool session_phase_seen_ = false;
    bool eod_flatten_triggered_ = false;
    bool squareoff_triggered_ = false;
    bool overnight_guard_latched_ = false;
};

} // namespace hft::prod

#endif // HFT_PROD_CORE_H
