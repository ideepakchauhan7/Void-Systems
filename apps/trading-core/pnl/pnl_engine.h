// ============================================================================
// File: core/pnl/pnl_engine.h
// Purpose: FIFO realized PnL, mark-to-market unrealized PnL, rollups, and drawdown tracking.
// ============================================================================

#ifndef EVENT_STREET_CORE_PNL_PNL_ENGINE_H
#define EVENT_STREET_CORE_PNL_PNL_ENGINE_H

#include "apps/trading-core/oms/order_manager.h"
#include <algorithm>
#include <cstdlib>
#include <deque>
#include <limits>
#include <mutex>
#include <string>
#include <unordered_set>
#include <unordered_map>
#include <utility>
#include <vector>

namespace hft::prod {

class PositionPnL {
public:
    void set_journal(WriteAheadJournal* journal) {
        std::lock_guard<std::mutex> lock(mutex_);
        journal_ = journal;
    }

    NotionalPaise brokerage_per_executed_order() const {  // MFT-160
        std::lock_guard<std::mutex> lock(mutex_);
        return brokerage_per_executed_order_paise_;
    }

    void set_brokerage_per_executed_order(NotionalPaise fee_paise) {
        std::lock_guard<std::mutex> lock(mutex_);
        brokerage_per_executed_order_paise_ = std::max<NotionalPaise>(0, fee_paise);
    }

    bool apply_fill(const Fill& fill) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (journal_) {
            const std::string record = std::string("{\"schema\":\"mft-063-v1\",\"event\":\"pnl_fill\"") +
                ",\"ts_ns\":" + std::to_string(now_ns()) +
                ",\"ts_wall_ns\":" + std::to_string(now_wall_ns()) +
                ",\"client_order_id\":" + std::to_string(fill.client_order_id) +
                ",\"symbol\":\"" + journal_json_escape(fill.symbol) +
                "\",\"side\":\"" + to_string(fill.side) +
                "\",\"qty\":" + std::to_string(fill.qty) +
                ",\"price\":" + std::to_string(fill.price) +
                ",\"fill_ts_ns\":" + std::to_string(fill.ts_ns) +
                ",\"leaves_qty\":" + std::to_string(fill.leaves_qty) +
                ",\"product\":\"" + to_string(fill.product) + "\"}";
            if (!journal_->append(record)) return false;
        }
        auto& pos = positions_[fill.symbol];
        const Product held_product = pos.net_qty == 0 ? Product::Unset : pos.product;
        if (brokerage_per_executed_order_paise_ > 0 &&
            fee_charged_orders_.insert(fill.client_order_id).second) {
            journal_fee_locked(fill.symbol, brokerage_per_executed_order_paise_, fill.product, fill.client_order_id);
            pos.realized_pnl -= brokerage_per_executed_order_paise_;
            if (is_delivery(fill.product)) delivery_session_realized_ -= brokerage_per_executed_order_paise_;
        }
        const int64_t realized_before = pos.realized_pnl;
        const Quantity signed_qty = fill.side == Side::Buy ? fill.qty : -fill.qty;
        const bool was_flat = pos.net_qty == 0;
        apply_fifo_locked(pos, signed_qty, fill.price, fill.ts_ns);
        // MFT-152 step 4: what closing a delivery position realized.
        if (is_delivery(held_product)) delivery_session_realized_ += pos.realized_pnl - realized_before;
        pos.net_qty += signed_qty;
        if (pos.net_qty == 0) pos.product = Product::Unset;
        else if (was_flat) pos.product = fill.product;
        pos.last_price = fill.price;
        recompute_rollups_locked();
        update_drawdown_locked(current_total_pnl_locked());
        return true;
    }

    // MFT-159: a delivery fee is the delivery book's cost, not an intraday loss,
    // and it is journaled so a restart keeps it. The fee is applied even if the
    // journal append fails: costs are never understated. Returns the append result.
    bool apply_fee(const std::string& symbol, NotionalPaise fee_paise, Product product = Product::Unset,
                   OrderId client_order_id = 0) {
        if (fee_paise <= 0) return true;
        std::lock_guard<std::mutex> lock(mutex_);
        const bool journaled = journal_fee_locked(symbol, fee_paise, product, client_order_id);
        positions_[symbol].realized_pnl -= fee_paise;
        if (is_delivery(product)) delivery_session_realized_ -= fee_paise;
        recompute_rollups_locked();
        update_drawdown_locked(current_total_pnl_locked());
        return journaled;
    }

    void mark(const std::string& symbol, PriceTicks mid) {
        if (mid <= 0) return;
        std::lock_guard<std::mutex> lock(mutex_);
        positions_[symbol].last_price = mid;
        positions_[symbol].marked = true;
        recompute_rollups_locked();
        update_drawdown_locked(current_total_pnl_locked());
    }

    // MFT-152 step 4: the portfolio book's P&L for its equity and drawdown --
    // realized on delivery positions (journal history + this session) plus
    // unrealized on open delivery positions.
    int64_t delivery_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return delivery_history_realized_ + delivery_session_realized_ + delivery_unrealized_locked();
    }

    // MFT-152 step 4: what the INR daily_loss_limit judges. Delivery P&L is
    // governed by the portfolio limits instead; with no delivery position this
    // equals total_pnl() exactly.
    int64_t intraday_total_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return current_total_pnl_locked() - restored_delivery_realized_ - delivery_session_realized_ - delivery_unrealized_locked();
    }

    bool has_delivery_positions() const {
        std::lock_guard<std::mutex> lock(mutex_);
        for (const auto& [_, pos] : positions_) {
            if (pos.net_qty != 0 && is_delivery(pos.product)) return true;
        }
        return false;
    }

    // True once every open delivery position has been marked by a live price
    // this process -- restored positions sit at cost until then, and judging
    // a drawdown on cost prices would read zero.
    bool delivery_positions_marked() const {
        std::lock_guard<std::mutex> lock(mutex_);
        for (const auto& [_, pos] : positions_) {
            if (pos.net_qty != 0 && is_delivery(pos.product) && !pos.marked) return false;
        }
        return true;
    }

    // MFT-152: the product of the open position, Unset when flat or unknown.
    Product position_product(const std::string& symbol) const {
        std::lock_guard<std::mutex> lock(mutex_);
        auto it = positions_.find(symbol);
        return it == positions_.end() || it->second.net_qty == 0 ? Product::Unset : it->second.product;
    }

    // MFT-152: what the session controls (EOD flatten, square-off, overnight
    // guard) act on. A delivery position is meant to survive the close.
    std::vector<std::pair<std::string, Quantity>> open_intraday_positions() const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::vector<std::pair<std::string, Quantity>> out;
        for (const auto& [symbol, pos] : positions_) {
            if (pos.net_qty != 0 && !is_delivery(pos.product)) out.emplace_back(symbol, pos.net_qty);
        }
        return out;
    }

    Quantity net_qty(const std::string& symbol) const {
        std::lock_guard<std::mutex> lock(mutex_);
        auto it = positions_.find(symbol);
        return it == positions_.end() ? 0 : it->second.net_qty;
    }

    int64_t realized_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        int64_t total = 0;
        for (const auto& [_, pos] : positions_) total += pos.realized_pnl;
        return total;
    }

    int64_t unrealized_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return unrealized_pnl_locked();
    }

    int64_t total_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return current_total_pnl_locked();
    }

    int64_t daily_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return daily_pnl_;
    }

    int64_t weekly_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return weekly_pnl_;
    }

    int64_t monthly_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return monthly_pnl_;
    }

    int64_t max_drawdown() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return max_drawdown_;
    }

    NotionalPaise gross_exposure() const {
        std::lock_guard<std::mutex> lock(mutex_);
        NotionalPaise total = 0;
        for (const auto& [_, pos] : positions_) {
            total = std::min(std::numeric_limits<NotionalPaise>::max(),
                             total + safe_notional(pos.last_price, std::llabs(pos.net_qty)));
        }
        return total;
    }

    void reset_daily() {
        std::lock_guard<std::mutex> lock(mutex_);
        daily_baseline_ = current_total_pnl_locked();
        daily_pnl_ = 0;
    }

    void reset_weekly() {
        std::lock_guard<std::mutex> lock(mutex_);
        weekly_baseline_ = current_total_pnl_locked();
        weekly_pnl_ = 0;
    }

    void reset_monthly() {
        std::lock_guard<std::mutex> lock(mutex_);
        monthly_baseline_ = current_total_pnl_locked();
        monthly_pnl_ = 0;
    }

    std::vector<std::pair<std::string, Quantity>> open_positions() const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::vector<std::pair<std::string, Quantity>> out;
        for (const auto& [symbol, pos] : positions_) {
            if (pos.net_qty != 0) out.emplace_back(symbol, pos.net_qty);
        }
        return out;
    }

    struct SymbolPnL {
        std::string symbol;
        Quantity net_qty = 0;
        PriceTicks avg_price = 0;  // FIFO average open price of the remaining lots
        bool avg_known = true;     // false when flat, or a lot was restored from the journal at price 0
        PriceTicks mark = 0;
        int64_t realized_pnl = 0;
        int64_t unrealized_pnl = 0;
        Product product = Product::Unset;  // MFT-162: of the open position; Unset when flat
    };

    // Every symbol with an open position or realized P&L, for the read-only API.
    // Unrealized uses the same formula as unrealized_pnl(), so rows sum to it.
    std::vector<SymbolPnL> symbol_pnl() const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::vector<SymbolPnL> out;
        out.reserve(positions_.size());
        for (const auto& [symbol, pos] : positions_) {
            if (pos.net_qty == 0 && pos.realized_pnl == 0) continue;
            SymbolPnL row;
            row.symbol = symbol;
            row.net_qty = pos.net_qty;
            row.mark = pos.last_price;
            row.realized_pnl = pos.realized_pnl;
            row.product = pos.net_qty == 0 ? Product::Unset : pos.product;
            int64_t open_qty = 0;
            int64_t open_notional = 0;
            for (const auto& lot : pos.lots) {
                const int64_t qty = std::llabs(lot.qty);
                if (lot.price <= 0) row.avg_known = false;
                open_qty += qty;
                open_notional += qty * lot.price;
                row.unrealized_pnl += (pos.last_price - lot.price) * qty * (lot.qty > 0 ? 1 : -1);
            }
            if (open_qty == 0) row.avg_known = false;
            row.avg_price = open_qty > 0 ? open_notional / open_qty : 0;
            out.push_back(std::move(row));
        }
        return out;
    }

    // MFT-065: restore positions from journal replay.
    // Since individual fill prices are not provided in the aggregated journal state,
    // we create a single synthetic lot with price 0 to restore net quantity.
    // MFT-152 step 3a: `states` (from the journal replay) carries each open
    // position's product and average cost. Before this, every restored lot had
    // cost 0, so the first mark() showed the whole position value as unrealized
    // profit -- flattering total_pnl() and hiding a real loss from the daily
    // loss limit after a restart. The open time stays 0 (age 0), as before:
    // the journal's timestamps are steady-clock and mean nothing after a reboot.
    void restore_positions(const std::unordered_map<std::string, Quantity>& recovered_positions,
                           const std::unordered_map<std::string, JournalPositionState>& states = {},
                           int64_t delivery_history_realized = 0,
                           const std::unordered_map<std::string, int64_t>& delivery_realized_by_symbol = {},
                           int64_t delivery_realized_today = 0) {
        std::lock_guard<std::mutex> lock(mutex_);
        positions_.clear();
        delivery_history_realized_ = delivery_history_realized;
        delivery_session_realized_ = 0;
        restored_delivery_realized_ = 0;
        for (const auto& [symbol, qty] : recovered_positions) {
            if (qty == 0) continue;
            Position& pos = positions_[symbol];
            pos.net_qty = qty;
            PriceTicks cost = 0;
            if (const auto it = states.find(symbol); it != states.end()) {
                pos.product = it->second.product;
                cost = it->second.avg_price;
            }
            pos.lots.push_back({qty, cost, 0});
            pos.last_price = cost;
        }
        for (const auto& [symbol, realized] : delivery_realized_by_symbol) {
            positions_[symbol].realized_pnl = realized;  // keep fees on flat symbols visible too
            restored_delivery_realized_ += realized;
        }
        daily_baseline_ = restored_delivery_realized_ - delivery_realized_today;
        weekly_baseline_ = daily_baseline_;
        monthly_baseline_ = daily_baseline_;
        recompute_rollups_locked();
        update_drawdown_locked(current_total_pnl_locked());
    }

    int64_t position_open_ts_ns(const std::string& symbol) const {
        std::lock_guard<std::mutex> lock(mutex_);
        auto it = positions_.find(symbol);
        if (it == positions_.end() || it->second.lots.empty() || it->second.net_qty == 0) return 0;
        return it->second.lots.front().open_ts_ns;
    }

    int64_t position_age_ns(const std::string& symbol, int64_t now_ts_ns = 0) const {
        std::lock_guard<std::mutex> lock(mutex_);
        auto it = positions_.find(symbol);
        if (it == positions_.end() || it->second.lots.empty() || it->second.net_qty == 0) return 0;
        const int64_t open_ts = it->second.lots.front().open_ts_ns;
        if (open_ts <= 0) return 0;
        const int64_t current_ts = now_ts_ns > 0 ? now_ts_ns : now_ns();
        return current_ts > open_ts ? current_ts - open_ts : 0;
    }

    int64_t position_age_sec(const std::string& symbol, int64_t now_ts_ns = 0) const {
        return position_age_ns(symbol, now_ts_ns) / 1'000'000'000LL;
    }

    bool has_holding_time_breach(const std::string& symbol, uint64_t max_holding_time_sec, int64_t now_ts_ns = 0) const {
        if (max_holding_time_sec == 0) return false;
        return position_age_sec(symbol, now_ts_ns) >= static_cast<int64_t>(max_holding_time_sec);
    }

private:
    bool journal_fee_locked(const std::string& symbol, NotionalPaise fee_paise, Product product, OrderId id) {
        if (!journal_) return true;
        return journal_->append(std::string("{\"schema\":\"mft-063-v1\",\"event\":\"pnl_fee\"") +
                                ",\"ts_ns\":" + std::to_string(now_ns()) +
                                ",\"ts_wall_ns\":" + std::to_string(now_wall_ns()) +
                                ",\"client_order_id\":" + std::to_string(id) +
                                ",\"symbol\":\"" + journal_json_escape(symbol) +
                                "\",\"fee_paise\":" + std::to_string(fee_paise) +
                                ",\"product\":\"" + to_string(product) + "\"}");
    }

    struct Lot {
        Quantity qty = 0;
        PriceTicks price = 0;
        int64_t open_ts_ns = 0;
    };

    struct Position {
        Quantity net_qty = 0;
        PriceTicks last_price = 0;
        int64_t realized_pnl = 0;
        std::deque<Lot> lots;
        // MFT-152: set when the position opens from flat, cleared when it is
        // flat again. RiskGate refuses a fill of the other kind while it is
        // open (ProductMismatch), so it cannot change underneath a position.
        Product product = Product::Unset;
        bool marked = false;  // MFT-152 step 4: a live price seen this process
    };

    int64_t delivery_unrealized_locked() const {
        int64_t total = 0;
        for (const auto& [_, pos] : positions_) {
            if (pos.net_qty == 0 || !is_delivery(pos.product)) continue;
            for (const auto& lot : pos.lots) {
                const int64_t direction = lot.qty > 0 ? 1 : -1;
                total += (pos.last_price - lot.price) * std::llabs(lot.qty) * direction;
            }
        }
        return total;
    }

    int64_t unrealized_pnl_locked() const {
        int64_t total = 0;
        for (const auto& [_, pos] : positions_) {
            for (const auto& lot : pos.lots) {
                const int64_t direction = lot.qty > 0 ? 1 : -1;
                total += (pos.last_price - lot.price) * std::llabs(lot.qty) * direction;
            }
        }
        return total;
    }

    int64_t current_total_pnl_locked() const {
        int64_t total = 0;
        for (const auto& [_, pos] : positions_) total += pos.realized_pnl;
        return total + unrealized_pnl_locked();
    }

    void update_drawdown_locked(int64_t equity) {
        if (equity > peak_equity_) peak_equity_ = equity;
        max_drawdown_ = std::max<int64_t>(max_drawdown_, peak_equity_ - equity);
    }

    void recompute_rollups_locked() {
        const int64_t total = current_total_pnl_locked();
        daily_pnl_ = total - daily_baseline_;
        weekly_pnl_ = total - weekly_baseline_;
        monthly_pnl_ = total - monthly_baseline_;
    }

    static void apply_fifo_locked(Position& pos, Quantity signed_qty, PriceTicks price, int64_t fill_ts_ns = 0) {
        Quantity remaining = signed_qty;
        while (remaining != 0 && !pos.lots.empty() &&
               ((remaining > 0) != (pos.lots.front().qty > 0))) {
            Lot& lot = pos.lots.front();
            const Quantity close_qty = std::min(std::llabs(remaining), std::llabs(lot.qty));
            const int64_t direction = lot.qty > 0 ? 1 : -1;
            pos.realized_pnl += (price - lot.price) * close_qty * direction;
            lot.qty += direction > 0 ? -close_qty : close_qty;
            remaining += remaining > 0 ? -close_qty : close_qty;
            if (lot.qty == 0) pos.lots.pop_front();
        }
        if (remaining != 0) pos.lots.push_back({remaining, price, fill_ts_ns > 0 ? fill_ts_ns : now_ns()});
    }

    mutable std::mutex mutex_;
    WriteAheadJournal* journal_ = nullptr;
    std::unordered_map<std::string, Position> positions_;
    std::unordered_set<OrderId> fee_charged_orders_;
    NotionalPaise brokerage_per_executed_order_paise_ = 0;
    int64_t daily_pnl_ = 0;
    int64_t weekly_pnl_ = 0;
    int64_t monthly_pnl_ = 0;
    int64_t daily_baseline_ = 0;
    int64_t weekly_baseline_ = 0;
    int64_t monthly_baseline_ = 0;
    int64_t peak_equity_ = 0;
    int64_t delivery_session_realized_ = 0;  // MFT-152 step 4
    int64_t delivery_history_realized_ = 0;  // from the journal replay
    int64_t restored_delivery_realized_ = 0;  // included in reported P&L, excluded from intraday risk
    int64_t max_drawdown_ = 0;
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_PNL_PNL_ENGINE_H
