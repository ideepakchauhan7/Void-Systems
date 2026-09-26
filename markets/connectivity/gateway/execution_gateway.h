// ============================================================================
// File: connectivity/gateway/execution_gateway.h
// Purpose: Execution gateway interface and paper execution simulator.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_GATEWAY_EXECUTION_GATEWAY_H
#define EVENT_STREET_CONNECTIVITY_GATEWAY_EXECUTION_GATEWAY_H

#include "apps/trading-core/orderbook/l2_book.h"
#include "apps/trading-core/oms/order_manager.h"
#include "apps/trading-core/pnl/pnl_engine.h"
#include "core/logging/async_json_logger.h"
#include "markets/risk/pretrade/risk_gate.h"
#include "markets/strategies/costs/india_transaction_costs.h"
#include <deque>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdlib>
#include <mutex>
#include <string>
#include <vector>
#include <unordered_set>
#include <utility>

namespace hft::prod {

struct ExecutionReport {
    enum class Type { Accepted, Rejected, Cancelled, Amended, Fill } type = Type::Accepted;
    OrderId client_order_id = 0;
    std::string broker_order_id;
    RejectReason reject_reason = RejectReason::None;
    Fill fill;
    int64_t ts_ns = 0;
};

class IExecutionGateway {
public:
    virtual ~IExecutionGateway() = default;
    virtual OrderId submit(const OrderIntent& intent, const L2OrderBook& book) = 0;
    virtual bool cancel(OrderId id) = 0;
    virtual bool amend(OrderId id, Quantity qty, PriceTicks price) = 0;
    virtual bool poll_report(ExecutionReport& out) = 0;
    virtual size_t expire_gtd(int64_t) { return 0; }
    virtual void update_config(const ProdConfig&) {}
    virtual void cancel_all() {}
    // MFT-156: each flatten returns the symbols it could NOT submit (no book
    // yet, no valid mid, or refused) so the caller can retry them on the
    // symbol's next book instead of leaving the position silently open.
    virtual std::vector<std::string> flatten_all(const FixedL2BookStore&) { return {}; }
    // MFT-152: intraday positions only; a delivery position is held by design.
    // Used by the session controls and, since MFT-152 step 5, by every kill path
    // (a delivery book is frozen by the portfolio lock instead). ADR 0002.
    virtual std::vector<std::string> flatten_intraday(const FixedL2BookStore&) { return {}; }
    // MFT-156: flatten one symbol's open position, whatever its product. True
    // when submitted or when there is nothing to flatten.
    virtual bool flatten_symbol(const std::string&, const FixedL2BookStore&) { return true; }
    // MFT-027: re-evaluate every open order for this book's symbol
    // against the book that just arrived. No-op by default -- a real
    // broker (UpstoxOrderGateway) manages its own resting-order matching;
    // this only matters for PaperExecutionGateway, where maybe_fill() was
    // otherwise reachable only from submit(), so an order that did not
    // cross at the instant of submission could never fill no matter how
    // far the market subsequently moved through it. See
    // docs/mft_readiness/core_edit_authorizations/mft-027.md.
    virtual void reevaluate_open_orders(const L2OrderBook&) {}
    virtual RejectReason last_reject() const { return RejectReason::None; }
    virtual bool last_soft_warning() const { return false; }
    virtual RejectReason last_soft_reason() const { return RejectReason::None; }
    virtual uint64_t last_risk_us() const { return 0; }
};

class OrderThrottleLimiter {
public:
    OrderThrottleLimiter(uint64_t per_second, uint64_t burst)
        : per_second_(std::max<uint64_t>(1, per_second)),
          burst_(std::max<uint64_t>(1, burst)),
          tokens_(static_cast<double>(std::max<uint64_t>(1, burst))),
          last_refill_ns_(now_ns()) {}

    bool try_acquire() {
        std::lock_guard<std::mutex> lock(mutex_);
        refill_locked();
        if (tokens_ < 1.0) return false;
        tokens_ -= 1.0;
        return true;
    }

private:
    void refill_locked() {
        const int64_t now = now_ns();
        const double elapsed = static_cast<double>(now - last_refill_ns_) / 1'000'000'000.0;
        if (elapsed <= 0.0) return;
        tokens_ = std::min<double>(static_cast<double>(burst_), tokens_ + elapsed * static_cast<double>(per_second_));
        last_refill_ns_ = now;
    }

    uint64_t per_second_;
    uint64_t burst_;
    double tokens_;
    int64_t last_refill_ns_;
    std::mutex mutex_;
};

// MFT-032: PaperExecutionGateway simulates realistic local order execution,
// fill matching, order throttling, and India statutory transaction costs
// (STT, GST, exchange/SEBI turnover charges, stamp duty, brokerage per MFT-047).
//
// MARGIN PARITY ARCHITECTURAL STATEMENT:
// PaperExecutionGateway does NOT model broker-side margin accounts or query
// broker fund APIs (such as Upstox /v3/user/get-funds-and-margin). All pre-trade
// sizing, position, and capital constraints in paper execution are enforced
// exclusively by the in-memory RiskGate (max_gross_exposure_paise,
// max_order_value_paise, max_position_qty, daily_loss_limit_paise).
//
// WHAT THIS HIDES RELATIVE TO LIVE EXECUTION:
// 1. Broker Cash & Collateral Depletion: In live mode, UpstoxOrderGateway::margin_check()
//    verifies that real available cash/collateral covers required margin (* 1.10 multiplier).
//    Paper mode permits order submission up to max_gross_exposure_paise regardless
//    of simulated account cash balance or unpledged collateral availability.
// 2. Dynamic Leverage & F&O SPAN Spikes: Paper mode does not simulate intraday
//    MIS margin multipliers or exchange SPAN + Exposure margin spikes on F&O legs.
// 3. SEBI Peak-Margin Snapshots & Broker Liquidations: Paper mode does not model
//    intraday peak margin compliance windows or broker RMS auto-square-off actions.
// 4. Broker Funds Query Latency: UpstoxOrderGateway queries the REST funds endpoint
//    prior to submission, introducing ~50-150ms HTTP latency. Paper execution bypasses
//    this network hop, executing RiskGate checks in sub-microsecond time.
//
// See docs/runbook.md § Margin Parity: Paper vs Live Execution for full operational guidance.
class PaperExecutionGateway final : public IExecutionGateway {
public:
    PaperExecutionGateway(OrderManager& oms, PositionPnL& pnl, RiskGate& risk, AsyncJsonLogger* logger,
                          double fill_rate, uint64_t max_orders_per_second = 15, uint64_t burst_orders = 10,
                          bool fill_on_ltp = false, int market_slippage_bps = 0,
                          bool limit_fill_requires_price_through = true,
                          NotionalPaise brokerage_per_executed_order_paise = rupees_to_paise(20.0))
        : oms_(oms),
          pnl_(pnl),
          risk_(risk),
          logger_(logger),
          fill_rate_(fill_rate),
          throttle_(max_orders_per_second, burst_orders),
          fill_on_ltp_(fill_on_ltp),
          market_slippage_bps_(std::clamp(market_slippage_bps, 0, 1000)),
          limit_fill_requires_price_through_(limit_fill_requires_price_through),
          brokerage_per_executed_order_paise_(std::max<NotionalPaise>(0, brokerage_per_executed_order_paise)) {}

    OrderId submit(const OrderIntent& intent, const L2OrderBook& book) override {
        return submit_impl(intent, book, false, false);
    }

    bool cancel(OrderId id) override {
        if (!risk_.can_cancel_orders()) {
            last_reject_.store(RejectReason::MarketClosed, std::memory_order_relaxed);
            return false;
        }
        const bool ok = oms_.cancel(id) && oms_.cancelled(id);
        if (ok) push_report({ExecutionReport::Type::Cancelled, id, {}, RejectReason::None, {}, now_ns()});
        return ok;
    }

    bool amend(OrderId id, Quantity qty, PriceTicks price) override {
        const bool ok = oms_.amend(id, qty, price);
        if (ok) push_report({ExecutionReport::Type::Amended, id, {}, RejectReason::None, {}, now_ns()});
        return ok;
    }

    bool poll_report(ExecutionReport& out) override {
        if (simulated_latency_ns_.load(std::memory_order_relaxed) > 0) {
            if (!pending_reports_.empty()) {
                if (now_ns() >= pending_reports_.front().ts_ns) {
                    out = std::move(pending_reports_.front());
                    pending_reports_.pop_front();
                    return true;
                }
            }
        }
        return reports_.pop(out);
    }

    void set_simulated_latency(int64_t ns) {
        simulated_latency_ns_.store(ns, std::memory_order_relaxed);
    }

    void update_config(const ProdConfig& cfg) override {
        fill_rate_ = std::clamp(cfg.paper_fill_rate, 0.0, 1.0);
        fill_on_ltp_ = cfg.paper_fill_on_ltp;
        market_slippage_bps_ = std::clamp(cfg.paper_market_slippage_bps, 0, 1000);
        limit_fill_requires_price_through_ = cfg.paper_limit_fill_requires_price_through;
        brokerage_per_executed_order_paise_ = std::max<NotionalPaise>(0, cfg.brokerage_per_executed_order_paise);
    }

    size_t expire_gtd(int64_t current_time_ns = now_ns()) override {
        const auto expired = oms_.expire_gtd(current_time_ns);
        for (const OrderId id : expired) {
            push_report({ExecutionReport::Type::Cancelled, id, {}, RejectReason::Expired, {}, now_ns()});
        }
        return expired.size();
    }

    void cancel_all() override {
        for (const auto& order : oms_.open_orders()) cancel(order.client_order_id);
    }

    void flatten_all(const L2OrderBook& active_book) {
        for (const auto& [symbol, qty] : pnl_.open_positions()) {
            if (qty == 0 || symbol != active_book.symbol()) continue;
            OrderIntent flatten;
            flatten.symbol = symbol;
            flatten.side = qty > 0 ? Side::Sell : Side::Buy;
            flatten.type = OrderType::Market;
            flatten.qty = std::llabs(qty);
            flatten.price = active_book.mid();
            flatten.tag = "emergency_flatten";
            flatten.product = pnl_.position_product(symbol);  // MFT-152
            submit_impl(flatten, active_book, true, true);
        }
    }

    // MFT-027: the only place a resting (already-accepted) order gets a
    // second chance to fill, since maybe_fill() from submit_impl() only
    // ever sees the book at the instant of submission. Reconstructs a
    // synthetic OrderIntent from each open OrderRecord for this book's
    // symbol -- using leaves_qty() rather than the original qty, so a
    // partially-filled order is only checked for its remaining amount --
    // and calls maybe_fill() directly, bypassing throttle/risk/
    // queue-overflow: the order was already accepted and risk-checked
    // once at submission, so re-evaluation here is purely a
    // fill-matching question, not a resubmission. Reuses the same
    // crosses_limit()/limit_fill_requires_price_through_ semantics
    // maybe_fill() already applies at submission time -- no separate,
    // stricter rule is introduced. See
    // docs/mft_readiness/core_edit_authorizations/mft-027.md.
    void reevaluate_open_orders(const L2OrderBook& book) override {
        for (const auto& rec : oms_.open_orders()) {
            if (rec.symbol != book.symbol()) continue;
            const Quantity remaining = rec.leaves_qty();
            if (remaining <= 0) continue;
            OrderIntent synthetic(rec.symbol, rec.side, rec.type, remaining, rec.price, rec.tag,
                                  rec.client_order_id);
            synthetic.time_in_force = rec.time_in_force;
            synthetic.order_class = rec.order_class;
            synthetic.expire_time_ns = rec.expire_time_ns;
            synthetic.take_profit_price = rec.take_profit_price;
            synthetic.stop_loss_price = rec.stop_loss_price;
            synthetic.trigger_price = rec.trigger_price;
            synthetic.parent_order_id = rec.parent_order_id;
            synthetic.product = rec.product;
            maybe_fill(rec.client_order_id, synthetic, book, false);
        }
    }

    std::vector<std::string> flatten_all(const FixedL2BookStore& books) override {
        return flatten_positions(pnl_.open_positions(), books);
    }
    std::vector<std::string> flatten_intraday(const FixedL2BookStore& books) override {
        return flatten_positions(pnl_.open_intraday_positions(), books);
    }
    bool flatten_symbol(const std::string& symbol, const FixedL2BookStore& books) override {
        const Quantity qty = pnl_.net_qty(symbol);
        return qty == 0 || flatten_positions({{symbol, qty}}, books).empty();
    }

    RejectReason last_reject() const override { return last_reject_.load(std::memory_order_relaxed); }
    bool last_soft_warning() const override { return last_soft_warning_.load(std::memory_order_relaxed); }
    RejectReason last_soft_reason() const override { return last_soft_reason_.load(std::memory_order_relaxed); }
    uint64_t last_risk_us() const override { return last_risk_us_.load(std::memory_order_relaxed); }

private:
    std::vector<std::string> flatten_positions(const std::vector<std::pair<std::string, Quantity>>& positions,
                                               const FixedL2BookStore& books) {
        std::vector<std::string> skipped;  // MFT-156
        for (const auto& [symbol, qty] : positions) {
            if (qty == 0) continue;
            const L2OrderBook* book = books.find(symbol);
            if (!book || book->mid() <= 0) {
                skipped.push_back(symbol);
                continue;
            }
            OrderIntent flatten;
            flatten.symbol = symbol;
            flatten.side = qty > 0 ? Side::Sell : Side::Buy;
            flatten.type = OrderType::Market;
            flatten.qty = std::llabs(qty);
            flatten.price = book->mid();
            flatten.tag = "emergency_flatten";
            flatten.product = pnl_.position_product(symbol);  // MFT-152: close in the position's own product
            if (submit_impl(flatten, *book, true, true) == 0) skipped.push_back(symbol);
        }
        return skipped;
    }

    OrderId submit_impl(const OrderIntent& intent, const L2OrderBook& book,
                        bool allow_reduce_only, bool force_full_fill) {
        last_reject_.store(RejectReason::None, std::memory_order_relaxed);
        last_soft_warning_.store(false, std::memory_order_relaxed);
        last_soft_reason_.store(RejectReason::None, std::memory_order_relaxed);
        if (intent.time_in_force == TimeInForce::GTD && intent.expire_time_ns > 0 && intent.expire_time_ns <= now_ns()) {
            last_reject_.store(RejectReason::Expired, std::memory_order_relaxed);
            return 0;
        }
        if (!allow_reduce_only && !throttle_.try_acquire()) {
            last_reject_.store(RejectReason::OrderThrottle, std::memory_order_relaxed);
            return 0;
        }
        // MFT-032: Paper execution relies entirely on RiskGate for pre-trade capital
        // and sizing constraints (max_gross_exposure_paise, max_order_value_paise). Unlike
        // UpstoxOrderGateway::margin_check(), no broker available-margin API call is
        // performed here. See class header documentation and docs/runbook.md § Margin Parity.
        const int64_t risk_start = now_ns();
        const auto decision = risk_.check(intent, book, oms_, pnl_, allow_reduce_only);
        last_risk_us_.store(static_cast<uint64_t>((now_ns() - risk_start) / 1000), std::memory_order_relaxed);
        if (!decision.allowed()) {
            last_reject_.store(decision.reason, std::memory_order_relaxed);
            if (logger_) {
                logger_->log_fast("risk", "WARN", "order_rejected",
                                  std::string("\"reason\":\"") + to_string(decision.reason) +
                                      "\",\"symbol\":\"" + intent.symbol + "\"");
            }
            return 0;
        }
        if (decision.soft_warning) {
            last_soft_warning_.store(true, std::memory_order_relaxed);
            last_soft_reason_.store(decision.soft_reason, std::memory_order_relaxed);
            if (logger_) {
                logger_->log_fast("risk", "WARN", "soft_limit_warning",
                                  std::string("\"reason\":\"") + to_string(decision.soft_reason) +
                                      "\",\"symbol\":\"" + intent.symbol + "\"");
            }
        }

        const OrderId id = oms_.submit(intent);
        if (id == 0) {
            const RejectReason reason = (oms_.last_reject_reason() != RejectReason::None)
                ? oms_.last_reject_reason()
                : (oms_.is_exhausted() ? RejectReason::OrderSlotsExhausted : RejectReason::QueueOverflow);
            last_reject_.store(reason, std::memory_order_relaxed);
            if (logger_) {
                logger_->log_fast("orders", "WARN", "order_submit_failed",
                                  std::string("\"reason\":\"") + to_string(reason) +
                                  "\",\"symbol\":\"" + intent.symbol + "\"");
            }
            return 0;
        }
        risk_.record_submit();
        oms_.acknowledge(id, "PAPER-" + std::to_string(id));
        push_report({ExecutionReport::Type::Accepted, id, "PAPER-" + std::to_string(id),
                     RejectReason::None, {}, now_ns()});
        if (logger_) {
            logger_->log_fast("orders", "INFO", "order_accepted",
                              std::string("\"cl_ord_id\":") + std::to_string(id) +
                                  ",\"symbol\":\"" + intent.symbol + "\",\"side\":\"" + to_string(intent.side) +
                                  "\",\"qty\":" + std::to_string(intent.qty) +
                                  ",\"price_paise\":" + std::to_string(intent.price));
        }
        maybe_fill(id, intent, book, force_full_fill);
        return id;
    }

    void maybe_fill(OrderId id, const OrderIntent& intent, const L2OrderBook& book, bool force_full_fill) {
        if (fill_rate_ <= 0.0 && !force_full_fill) {
            if (intent.time_in_force == TimeInForce::IOC || intent.time_in_force == TimeInForce::FOK) cancel(id);
            return;
        }
        const auto opposite = intent.side == Side::Buy ? book.best_ask() : book.best_bid();
        const PriceTicks mark = book.mark_price();
        const PriceTicks trigger = intent.trigger_price > 0 ? intent.trigger_price : intent.stop_loss_price;
        if (is_stop_type(intent.type)) {
            const bool triggered = intent.side == Side::Buy ? mark >= trigger : mark <= trigger;
            if (!triggered) return;
        }
        PriceTicks fill_price = opposite.price;
        bool crosses = is_market_type(intent.type) || crosses_limit(intent.side, intent.price, opposite.price);
        const PriceTicks ltp = book.last_trade();
        if (fill_on_ltp_ && ltp > 0) {
            if (is_market_type(intent.type)) {
                crosses = true;
                fill_price = apply_slippage(ltp, intent.side);
            } else {
                crosses = crosses_limit(intent.side, intent.price, ltp);
                fill_price = intent.price;
            }
        }
        if (!crosses || fill_price <= 0 || opposite.qty <= 0) {
            if (intent.time_in_force == TimeInForce::IOC || intent.time_in_force == TimeInForce::FOK) cancel(id);
            return;
        }
        if (intent.time_in_force == TimeInForce::FOK && opposite.qty < intent.qty && !force_full_fill) {
            cancel(id);
            return;
        }

        Quantity fill_qty = intent.qty;
        if (!force_full_fill) {
            fill_qty = intent.time_in_force == TimeInForce::FOK
                ? intent.qty
                : std::min(intent.qty, opposite.qty);
            if (fill_rate_ < 1.0 && intent.time_in_force != TimeInForce::FOK) {
                fill_qty = std::max<Quantity>(1, static_cast<Quantity>(fill_qty * fill_rate_));
            }
        }
        auto fill = oms_.on_fill(id, fill_qty, fill_price);
        if (!fill) return;

        pnl_.apply_fill(*fill);
        // MFT-159: a delivery fill pays the delivery stack (STT on both sides);
        // anything else the intraday stack, as before.
        const auto cost_class = is_delivery(fill->product) ? void_systems::costs::InstrumentClass::EquityDelivery
                                                           : void_systems::costs::InstrumentClass::EquityIntraday;
        const auto rates = void_systems::costs::rates_for(cost_class);
        if (brokerage_charged_.insert(id).second) {
            const auto brokerage_with_gst = static_cast<NotionalPaise>(std::llround(
                static_cast<double>(brokerage_per_executed_order_paise_) * (1.0 + rates.gst_rate)));
            pnl_.apply_fee(fill->symbol, brokerage_with_gst, fill->product, id);
        }
        const auto statutory = void_systems::costs::one_side(
            static_cast<double>(safe_notional(fill->price, fill->qty)), fill->side == Side::Sell, cost_class);
        pnl_.apply_fee(fill->symbol, static_cast<NotionalPaise>(std::llround(
            statutory.total() - statutory.brokerage * (1.0 + rates.gst_rate))), fill->product, id);
        risk_.record_fill();
        push_report({ExecutionReport::Type::Fill, id, {}, RejectReason::None, *fill, now_ns()});
        if (intent.order_class == OrderClass::Bracket && fill->leaves_qty == 0) {
            arm_bracket_children(id, intent, book);
        }
        if (fill->leaves_qty > 0 && intent.time_in_force == TimeInForce::IOC) {
            cancel(id);
        }
        if (logger_) {
            logger_->log_fast("orders", "INFO", "fill",
                              std::string("\"cl_ord_id\":") + std::to_string(id) +
                                  ",\"symbol\":\"" + fill->symbol + "\",\"qty\":" +
                                  std::to_string(fill->qty) + ",\"price_paise\":" +
                                  std::to_string(fill->price));
            logger_->log_fast("pnl", "INFO", "pnl_update",
                              std::string("\"realized_paise\":") + std::to_string(pnl_.realized_pnl()) +
                                  ",\"unrealized_paise\":" + std::to_string(pnl_.unrealized_pnl()));
        }
    }

    void arm_bracket_children(OrderId parent_id, const OrderIntent& parent, const L2OrderBook& book) {
        if (parent.take_profit_price <= 0 && parent.stop_loss_price <= 0) return;
        const Side exit_side = parent.side == Side::Buy ? Side::Sell : Side::Buy;
        auto submit_child = [&](PriceTicks price, std::string tag) {
            if (price <= 0) return;
            OrderIntent child(parent.symbol, exit_side, OrderType::Limit, parent.qty, price, std::move(tag));
            child.time_in_force = TimeInForce::DAY;
            child.order_class = OrderClass::Single;
            child.parent_order_id = parent_id;
            child.product = parent.product;  // MFT-152
            if (!risk_.check(child, book, oms_, pnl_, true).allowed()) return;
            const OrderId child_id = oms_.submit(child);
            if (child_id == 0) return;
            risk_.record_submit();
            oms_.acknowledge(child_id, "PAPER-BRACKET-" + std::to_string(child_id));
            push_report({ExecutionReport::Type::Accepted, child_id, "PAPER-BRACKET-" + std::to_string(child_id),
                         RejectReason::None, {}, now_ns()});
        };
        submit_child(parent.take_profit_price, "bracket_take_profit");
        submit_child(parent.stop_loss_price, "bracket_stop_loss");
    }

    void push_report(const ExecutionReport& report) {
        if (simulated_latency_ns_.load(std::memory_order_relaxed) > 0) {
            ExecutionReport delayed = report;
            delayed.ts_ns = now_ns() + simulated_latency_ns_.load(std::memory_order_relaxed);
            pending_reports_.push_back(std::move(delayed));
            return;
        }
        if (!reports_.push(report) && logger_) {
            logger_->log_fast("system", "WARN", "execution_report_queue_overflow");
        }
    }

    PriceTicks apply_slippage(PriceTicks price, Side side) const {
        if (market_slippage_bps_ <= 0 || price <= 0) return price;
        const PriceTicks slip = std::max<PriceTicks>(1, price * market_slippage_bps_ / 10000);
        return side == Side::Buy ? price + slip : std::max<PriceTicks>(1, price - slip);
    }

    bool crosses_limit(Side side, PriceTicks limit_price, PriceTicks market_price) const {
        if (limit_price <= 0 || market_price <= 0) return false;
        if (limit_fill_requires_price_through_) {
            return side == Side::Buy ? limit_price > market_price : limit_price < market_price;
        }
        return side == Side::Buy ? limit_price >= market_price : limit_price <= market_price;
    }

    OrderManager& oms_;
    PositionPnL& pnl_;
    RiskGate& risk_;
    AsyncJsonLogger* logger_;
    double fill_rate_;
    OrderThrottleLimiter throttle_;
    bool fill_on_ltp_ = false;
    int market_slippage_bps_ = 0;
    bool limit_fill_requires_price_through_ = true;
    NotionalPaise brokerage_per_executed_order_paise_ = rupees_to_paise(20.0);
    std::unordered_set<OrderId> brokerage_charged_;
    SpscQueue<ExecutionReport, 1024> reports_;
    std::deque<ExecutionReport> pending_reports_;
    std::atomic<int64_t> simulated_latency_ns_{0};
    std::atomic<RejectReason> last_reject_{RejectReason::None};
    std::atomic<bool> last_soft_warning_{false};
    std::atomic<RejectReason> last_soft_reason_{RejectReason::None};
    std::atomic<uint64_t> last_risk_us_{0};
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_GATEWAY_EXECUTION_GATEWAY_H
