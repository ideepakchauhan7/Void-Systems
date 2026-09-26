// ============================================================================
// File: risk/pretrade/risk_gate.h
// Purpose: Pre-trade risk gate enforcing hard limits, exposure, price sanity, DLL, and kill switch state.
// ============================================================================

#ifndef EVENT_STREET_RISK_PRETRADE_RISK_GATE_H
#define EVENT_STREET_RISK_PRETRADE_RISK_GATE_H

#include "apps/trading-core/orderbook/l2_book.h"
#include "apps/trading-core/oms/order_manager.h"
#include "apps/trading-core/pnl/pnl_engine.h"
#include "markets/connectivity/session/session_manager.h"
#include "core/config/config.h"
#include <atomic>
#include <cstdlib>
#include <mutex>
#include <string>
#include <utility>

namespace hft::prod {

struct RiskDecision {
    RejectReason reason = RejectReason::None;
    bool soft_warning = false;
    RejectReason soft_reason = RejectReason::None;
    bool holding_time_breached = false;
    bool allowed() const { return reason == RejectReason::None; }
};

class RiskGate {
public:
    explicit RiskGate(ProdConfig cfg) : cfg_(std::move(cfg)) {}

    void update_config(ProdConfig cfg) {
        std::lock_guard<std::mutex> lock(cfg_mutex_);
        cfg_ = std::move(cfg);
    }

    RiskDecision check(const OrderIntent& intent, const L2OrderBook& book,
                       const OrderManager& oms, const PositionPnL& pnl,
                       bool allow_reduce_only = false) const {
        const ProdConfig cfg = config_snapshot();
        if (intent.qty <= 0) return {RejectReason::BadQuantity};
        if (is_limit_type(intent.type) && intent.price <= 0) return {RejectReason::BadPrice};
        if (is_stop_type(intent.type)) {
            const PriceTicks trigger = intent.trigger_price > 0 ? intent.trigger_price : intent.stop_loss_price;
            if (trigger <= 0) return {RejectReason::BadPrice};
        }
        if (intent.qty > single_order_qty_cap(cfg, intent.product) && !allow_reduce_only) return {RejectReason::MaxOrderSize};
        const SessionStatus session = SessionManager::status_for_config(cfg);
        if (!session.can_place_orders) return {RejectReason::MarketClosed};
        if (cfg.enforce_fo_lot_size && SessionManager::is_fo_symbol(intent.symbol) &&
            cfg.default_fo_lot_size > 1 && intent.qty % cfg.default_fo_lot_size != 0) {
            return {RejectReason::BadQuantity};
        }

        const PriceTicks reference = book.mid();
        if (reference <= 0) return {RejectReason::BookInvalid};
        const PriceTicks trigger = intent.trigger_price > 0 ? intent.trigger_price : intent.stop_loss_price;
        const PriceTicks order_price = is_market_type(intent.type)
            ? (trigger > 0 ? trigger : reference)
            : intent.price;
        const Quantity signed_qty = intent.side == Side::Buy ? intent.qty : -intent.qty;
        const Quantity base = pnl.net_qty(intent.symbol) + oms.open_leaves_for_symbol(intent.symbol);
        const Quantity projected = base + signed_qty;
        const bool reducing = std::llabs(projected) < std::llabs(base);

        if (kill_switch_.load(std::memory_order_acquire) && !(allow_reduce_only && reducing)) {
            return {RejectReason::KillSwitch};
        }
        if (overnight_position_guard_.load(std::memory_order_acquire) &&
            !(allow_reduce_only && reducing)) {
            return {RejectReason::OvernightPositionGuard};
        }
        // MFT-152: one product per open position. A sell of a delivery holding
        // sent as intraday would open an MIS short beside the CNC long, and the
        // reverse strands a delivery position the session controls ignore.
        // Checked for reducing orders too: a flatten must carry the position's
        // own product, which every flatten path now does.
        const Product held_product = pnl.position_product(intent.symbol);
        if (pnl.net_qty(intent.symbol) != 0 && is_delivery(held_product) != is_delivery(intent.product)) {
            return {RejectReason::ProductMismatch};
        }
        // MFT-152 step 4: the portfolio book trades only while its limits are
        // configured and not breached. A locked book is frozen: the strategy
        // may neither buy nor sell it; only a reduce-only flatten passes.
        if (is_delivery(intent.product) && !(allow_reduce_only && reducing) &&
            (!portfolio_limits_configured(cfg) || portfolio_lock_.load(std::memory_order_acquire))) {
            return {RejectReason::PortfolioRiskLimit};
        }
        // MFT-030: reject with OrderSlotsExhausted when OMS capacity is exhausted
        if (oms.is_exhausted() && !reducing) return {RejectReason::OrderSlotsExhausted};
        if (oms.open_order_count() >= cfg.max_open_orders && !reducing) return {RejectReason::MaxOpenOrders};
        if (SessionManager::is_fo_symbol(intent.symbol) &&
            std::llabs(projected) > cfg.fo_client_position_limit_qty && !reducing) {
            return {RejectReason::PositionLimit};
        }
        if (std::llabs(projected) > position_qty_cap(cfg, intent.product) && !reducing) return {RejectReason::PositionLimit};
        const NotionalPaise projected_symbol_notional = safe_notional(reference, std::llabs(projected));
        if (cfg.max_symbol_notional_paise > 0 && projected_symbol_notional > cfg.max_symbol_notional_paise && !reducing) {
            return {RejectReason::PositionLimit};
        }
        bool holding_time_breached = false;
        // MFT-152: the holding cap is an intraday control; a delivery position
        // is held by design (ADR 0002). Positions are never Delivery unless the
        // active strategy's execution profile is "portfolio".
        if (cfg.max_position_holding_time_sec > 0 && !is_delivery(held_product)) {
            const int64_t age_sec = pnl.position_age_sec(intent.symbol, now_ns());
            if (age_sec >= static_cast<int64_t>(cfg.max_position_holding_time_sec)) {
                holding_time_breached = true;
                if (!reducing && !allow_reduce_only) {
                    return {RejectReason::PositionLimit, false, RejectReason::None, true};
                }
            }
        }
        const int circuit_bps = SessionManager::circuit_limit_bps(intent.symbol, cfg);
        if (circuit_bps > 0 && std::llabs(order_price - reference) * 10000 > reference * circuit_bps) {
            return {RejectReason::CircuitBreaker};
        }
        if (std::llabs(order_price - reference) * 10000 > reference * cfg.price_sanity_bps) {
            return {RejectReason::PriceSanity};
        }

        const NotionalPaise order_notional = safe_notional(order_price, intent.qty);
        if (order_notional > cfg.max_order_value_paise && !allow_reduce_only) return {RejectReason::FatFinger};
        if (pnl.gross_exposure() + oms.open_notional_paise() + order_notional >
                cfg.max_gross_exposure_paise && !reducing) {
            return {RejectReason::GrossExposure};
        }
        // MFT-152 step 4: intraday P&L only; delivery P&L has the portfolio limits.
        if (pnl.intraday_total_pnl() < -cfg.daily_loss_limit_paise && !(allow_reduce_only && reducing)) {
            return {RejectReason::DailyLoss};
        }

        // MFT-044 / MFT-027: FillRateAnomaly checks execution quality once a 20-order
        // warm-up sample has been submitted (fills / submitted < cfg.min_fill_rate).
        //
        // Passive / resting strategy interaction:
        // Passive limit orders do not cross the book at submit time and rest in the OMS.
        // Prior to MFT-027, paper mode never re-evaluated resting orders, so passive orders
        // could never fill, permanently locking fills_ at 0 and triggering spurious
        // FillRateAnomaly rejections on order 21+.
        //
        // With MFT-027, PaperExecutionGateway::reevaluate_open_orders() re-evaluates open
        // orders against every incoming L2 book under strict price-through semantics. When
        // the market moves through resting orders, fills are executed and registered via
        // record_fill(), maintaining an honest fill rate for passive strategies.
        //
        // Operational guidance (docs/runbook.md):
        // If testing purely passive execution or maker strategies during quiet/low-turnover
        // market regimes where fill rates legitimately drop below cfg.min_fill_rate (default 0.05),
        // operators can safely hot-reload min_fill_rate (e.g. set to 0.0) in config.yaml without
        // affecting hard limits (max_position_qty, max_gross_exposure, daily_loss_limit, etc.).
        const double submitted = static_cast<double>(submitted_.load(std::memory_order_relaxed));
        if (submitted >= 20.0) {
            const double fill_rate = static_cast<double>(fills_.load(std::memory_order_relaxed)) / submitted;
            if (fill_rate < cfg.min_fill_rate && !allow_reduce_only) return {RejectReason::FillRateAnomaly};
        }
        RiskDecision decision;
        if (holding_time_breached) {
            decision.holding_time_breached = true;
            decision.soft_warning = true;
            decision.soft_reason = RejectReason::PositionLimit;
        }
        if (!allow_reduce_only && !reducing) {
            const Quantity soft_position = static_cast<Quantity>(
                static_cast<double>(position_qty_cap(cfg, intent.product)) * cfg.soft_limit_ratio);
            const NotionalPaise soft_symbol_notional = static_cast<NotionalPaise>(
                static_cast<double>(cfg.max_symbol_notional_paise) * cfg.soft_limit_ratio);
            const NotionalPaise soft_order_notional = static_cast<NotionalPaise>(
                static_cast<double>(cfg.max_order_value_paise) * cfg.soft_limit_ratio);
            const NotionalPaise soft_gross = static_cast<NotionalPaise>(
                static_cast<double>(cfg.max_gross_exposure_paise) * cfg.soft_limit_ratio);
            const NotionalPaise projected_gross = pnl.gross_exposure() + oms.open_notional_paise() + order_notional;
            if (soft_position > 0 && std::llabs(projected) >= soft_position) {
                decision.soft_warning = true;
                decision.soft_reason = RejectReason::PositionLimit;
            } else if (soft_symbol_notional > 0 && projected_symbol_notional >= soft_symbol_notional) {
                decision.soft_warning = true;
                decision.soft_reason = RejectReason::PositionLimit;
            } else if (soft_order_notional > 0 && order_notional >= soft_order_notional) {
                decision.soft_warning = true;
                decision.soft_reason = RejectReason::FatFinger;
            } else if (soft_gross > 0 && projected_gross >= soft_gross) {
                decision.soft_warning = true;
                decision.soft_reason = RejectReason::GrossExposure;
            } else if (cfg.daily_loss_limit_paise > 0 &&
                       pnl.intraday_total_pnl() <= -static_cast<NotionalPaise>(
                           static_cast<double>(cfg.daily_loss_limit_paise) * cfg.soft_limit_ratio)) {
                decision.soft_warning = true;
                decision.soft_reason = RejectReason::DailyLoss;
            }
        }
        return decision;
    }

    void record_submit() { submitted_.fetch_add(1, std::memory_order_relaxed); }
    void record_fill() { fills_.fetch_add(1, std::memory_order_relaxed); }

    bool can_cancel_orders() const {
        return SessionManager::status_for_config(config_snapshot()).can_cancel_orders;
    }

    void trigger_kill_switch(std::string reason) {
        {
            std::lock_guard<std::mutex> lock(reason_mutex_);
            kill_reason_ = std::move(reason);
        }
        kill_time_ns_.store(now_ns(), std::memory_order_release);
        kill_switch_.store(true, std::memory_order_release);
    }

    bool locked() const { return kill_switch_.load(std::memory_order_acquire); }

    void trigger_overnight_position_guard(std::string reason) {
        {
            std::lock_guard<std::mutex> lock(reason_mutex_);
            overnight_guard_reason_ = std::move(reason);
        }
        overnight_position_guard_.store(true, std::memory_order_release);
    }

    void acknowledge_overnight_position_guard() {
        overnight_position_guard_.store(false, std::memory_order_release);
        std::lock_guard<std::mutex> lock(reason_mutex_);
        overnight_guard_reason_.clear();
    }

    // MFT-152 step 4: set by the engine's portfolio monitor, cleared only by the
    // operator acknowledgement.
    void set_portfolio_lock(bool locked) { portfolio_lock_.store(locked, std::memory_order_release); }
    bool portfolio_locked() const { return portfolio_lock_.load(std::memory_order_acquire); }

    bool overnight_position_guard_locked() const {
        return overnight_position_guard_.load(std::memory_order_acquire);
    }

    std::string overnight_position_guard_reason() const {
        std::lock_guard<std::mutex> lock(reason_mutex_);
        return overnight_guard_reason_;
    }

    std::string kill_reason() const {
        std::lock_guard<std::mutex> lock(reason_mutex_);
        return kill_reason_;
    }

    bool is_holding_time_breached(const std::string& symbol, const PositionPnL& pnl, int64_t now_ts = 0) const {
        const ProdConfig cfg = config_snapshot();
        if (cfg.max_position_holding_time_sec == 0) return false;
        if (is_delivery(pnl.position_product(symbol))) return false;  // MFT-152
        return pnl.has_holding_time_breach(symbol, cfg.max_position_holding_time_sec, now_ts);
    }

private:
    ProdConfig config_snapshot() const {
        std::lock_guard<std::mutex> lock(cfg_mutex_);
        return cfg_;
    }

    ProdConfig cfg_;
    mutable std::mutex cfg_mutex_;
    std::atomic<bool> kill_switch_{false};
    std::atomic<bool> overnight_position_guard_{false};
    std::atomic<bool> portfolio_lock_{false};  // MFT-152 step 4
    std::atomic<uint64_t> submitted_{0};
    std::atomic<uint64_t> fills_{0};
    std::atomic<int64_t> kill_time_ns_{0};
    mutable std::mutex reason_mutex_;
    std::string kill_reason_;
    std::string overnight_guard_reason_;
};

} // namespace hft::prod

#endif // EVENT_STREET_RISK_PRETRADE_RISK_GATE_H
