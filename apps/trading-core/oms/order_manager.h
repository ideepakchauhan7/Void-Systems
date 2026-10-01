// ============================================================================
// File: core/oms/order_manager.h
// Purpose: Fixed-storage order management state machine and immutable audit trail.
// ============================================================================

#ifndef EVENT_STREET_CORE_OMS_ORDER_MANAGER_H
#define EVENT_STREET_CORE_OMS_ORDER_MANAGER_H

#include "apps/trading-core/engine/types.h"
#include "core/logging/async_json_logger.h"
#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <mutex>
#include <nlohmann/json.hpp>
#include <optional>
#include <fcntl.h>
#include <string>
#include <string_view>
#include <unistd.h>
#include <unordered_map>
#include <utility>
#include <vector>

namespace hft::prod {

struct OrderIntent {
    std::string symbol;
    Side side = Side::Buy;
    OrderType type = OrderType::Limit;
    TimeInForce time_in_force = TimeInForce::DAY;
    OrderClass order_class = OrderClass::Single;
    Quantity qty = 0;
    PriceTicks price = 0;
    int64_t expire_time_ns = 0;
    PriceTicks take_profit_price = 0;
    PriceTicks stop_loss_price = 0;
    PriceTicks trigger_price = 0;
    OrderId parent_order_id = 0;
    std::string tag;
    OrderId client_order_id = 0;
    FixedSymbol fixed_symbol;
    // MFT-152: stamped by the engine from the active strategy's execution
    // profile just before submission; strategy code does not choose it.
    Product product = Product::Unset;

    OrderIntent() = default;

    OrderIntent(std::string symbol_value, Side side_value, OrderType type_value,
                Quantity qty_value, PriceTicks price_value, std::string tag_value,
                OrderId client_id_value = 0)
        : symbol(std::move(symbol_value)),
          side(side_value),
          type(type_value),
          time_in_force(TimeInForce::DAY),
          order_class(OrderClass::Single),
          qty(qty_value),
          price(price_value),
          tag(std::move(tag_value)),
          client_order_id(client_id_value) {
        fixed_symbol.assign(symbol);
    }
};

struct OrderRecord {
    OrderId client_order_id = 0;
    std::string exchange_order_id;
    std::string symbol;
    Side side = Side::Buy;
    OrderType type = OrderType::Limit;
    TimeInForce time_in_force = TimeInForce::DAY;
    OrderClass order_class = OrderClass::Single;
    Quantity qty = 0;
    Quantity filled_qty = 0;
    PriceTicks price = 0;
    int64_t expire_time_ns = 0;
    PriceTicks take_profit_price = 0;
    PriceTicks stop_loss_price = 0;
    PriceTicks trigger_price = 0;
    OrderId parent_order_id = 0;
    PriceTicks avg_fill_price = 0;
    std::string tag;
    OrderStatus status = OrderStatus::New;
    int64_t create_time_ns = 0;
    int64_t last_update_ns = 0;
    RejectReason reject_reason = RejectReason::None;
    FixedSymbol fixed_symbol;
    Product product = Product::Unset;  // MFT-152, copied from the intent

    // MFT-024: independent of client_order_id -- see OrderManager::
    // enable_persisted_order_sequence() for why this is a second,
    // separate counter rather than client_order_id itself becoming
    // persisted. 0 for any OrderManager that never enabled persistence
    // (tests, backtester, paper-only bookkeeping paths that never
    // reached this via the live broker gateway).
    uint64_t persisted_sequence = 0;

    Quantity leaves_qty() const { return std::max<Quantity>(0, qty - filled_qty); }
};

struct Fill {
    OrderId client_order_id = 0;
    std::string symbol;
    Side side = Side::Buy;
    Quantity qty = 0;
    PriceTicks price = 0;
    int64_t ts_ns = 0;
    int64_t ts_wall_ns = 0;  // system_clock — Unix epoch, for reconciliation (MFT-049)
    Quantity leaves_qty = 0;
    FixedSymbol fixed_symbol;
    Product product = Product::Unset;  // MFT-152, from the order record

    Fill() = default;

    Fill(OrderId client_id_value, std::string symbol_value, Side side_value,
         Quantity qty_value, PriceTicks price_value, int64_t ts_value,
         Quantity leaves_value = 0)
        : client_order_id(client_id_value),
          symbol(std::move(symbol_value)),
          side(side_value),
          qty(qty_value),
          price(price_value),
          ts_ns(ts_value),
          leaves_qty(leaves_value) {
        fixed_symbol.assign(symbol);
    }
};

enum class AuditEventType : uint8_t { Submit, Ack, Amend, CancelRequest, Cancelled, Rejected, PartialFill, Fill };

struct AuditEvent {
    AuditEventType type = AuditEventType::Submit;
    OrderId client_order_id = 0;
    OrderStatus status = OrderStatus::New;
    Quantity qty = 0;
    PriceTicks price = 0;
    RejectReason reject_reason = RejectReason::None;
    int64_t ts_ns = 0;       // steady_clock — process-relative, for latency measurement
    int64_t ts_wall_ns = 0;  // system_clock — Unix epoch, for reconciliation (MFT-049)
};

// MFT-050: used by append_audit_locked to serialise the event type into the
// append-only audit trail JSONL file. Must cover every AuditEventType enumerator.
inline const char* to_string(AuditEventType t) {
    switch (t) {
        case AuditEventType::Submit:        return "Submit";
        case AuditEventType::Ack:           return "Ack";
        case AuditEventType::Amend:         return "Amend";
        case AuditEventType::CancelRequest: return "CancelRequest";
        case AuditEventType::Cancelled:     return "Cancelled";
        case AuditEventType::Rejected:      return "Rejected";
        case AuditEventType::PartialFill:   return "PartialFill";
        case AuditEventType::Fill:          return "Fill";
    }
    return "Unknown";
}

inline std::string journal_json_escape(std::string_view value) {
    std::string out;
    out.reserve(value.size());
    for (const char ch : value) {
        switch (ch) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default: out += ch; break;
        }
    }
    return out;
}

// MFT-063: one append-only writer is shared by OMS and P&L so their records
// cannot interleave. fsync makes each successful append durable across an
// ordinary process crash and gives callers a clear failure result before they
// publish the corresponding in-memory state. It is not a claim of hard
// power-loss durability on every filesystem/device combination.
class WriteAheadJournal {
public:
    ~WriteAheadJournal() { close(); }

    bool open(const std::filesystem::path& path) {
        std::lock_guard<std::mutex> lock(mutex_);
        close_locked();
        if (path.empty()) return true;
        std::error_code ec;
        std::filesystem::create_directories(path.parent_path(), ec);
        path_ = path;
        configured_ = true;
        fd_ = ::open(path.c_str(), O_WRONLY | O_CREAT | O_APPEND, 0600);
        return fd_ >= 0;
    }

    void close() {
        std::lock_guard<std::mutex> lock(mutex_);
        close_locked();
    }

    bool append(std::string_view record) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!configured_) return true;
        if (fail_next_append_for_test_) {
            fail_next_append_for_test_ = false;
            return false;
        }
        if (fd_ < 0) return false;

        std::string line(record);
        if (line.empty() || line.back() != '\n') line.push_back('\n');
        size_t written = 0;
        while (written < line.size()) {
            const ssize_t n = ::write(fd_, line.data() + written, line.size() - written);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) return false;
            written += static_cast<size_t>(n);
        }
        return ::fsync(fd_) == 0;
    }

    void fail_next_append_for_test() {
        std::lock_guard<std::mutex> lock(mutex_);
        fail_next_append_for_test_ = true;
    }

private:
    void close_locked() {
        if (fd_ >= 0) {
            ::close(fd_);
            fd_ = -1;
        }
        configured_ = false;
        path_.clear();
        fail_next_append_for_test_ = false;
    }

    mutable std::mutex mutex_;
    std::filesystem::path path_;
    int fd_ = -1;
    bool configured_ = false;
    bool fail_next_append_for_test_ = false;
};

struct JournalOrderProjection {
    OrderId client_order_id = 0;
    uint64_t persisted_sequence = 0;
    std::string exchange_order_id;
    std::string symbol;
    std::string side;
    std::string status;
    Quantity qty = 0;
    Quantity filled_qty = 0;
    PriceTicks price = 0;
    Product product = Product::Unset;  // MFT-152; absent on pre-step-1 lines
};

// MFT-152 step 3a: what an open position looked like at the end of the
// journal -- its product and the moving-average cost of the open quantity.
struct JournalPositionState {
    Product product = Product::Unset;
    PriceTicks avg_price = 0;
};

inline Product product_from_journal(const std::string& text) {
    if (text == "DELIVERY") return Product::Delivery;
    if (text == "INTRADAY") return Product::Intraday;
    return Product::Unset;
}

struct JournalReplayState {
    bool file_exists = false;
    bool valid = true;
    size_t record_count = 0;
    std::string error;
    std::unordered_map<OrderId, JournalOrderProjection> orders;
    std::unordered_map<std::string, Quantity> positions;
    // MFT-152 step 3a: only for symbols whose net position is non-zero.
    std::unordered_map<std::string, JournalPositionState> position_states;
    // MFT-152 step 4: realized P&L (paise) on delivery positions over the whole
    // journal, so portfolio equity is the same before and after a restart.
    int64_t delivery_realized_paise = 0;
    std::unordered_map<std::string, int64_t> delivery_realized_by_symbol;
    int64_t delivery_realized_today_paise = 0;

    bool empty() const { return record_count == 0; }
};

inline JournalReplayState replay_write_ahead_journal(const std::filesystem::path& path) {
    JournalReplayState state;
    std::ifstream in(path);
    if (!in.is_open()) return state;
    state.file_exists = true;
    constexpr int64_t day_ns = 86'400'000'000'000LL;
    constexpr int64_t ist_offset_ns = 19'800'000'000'000LL;
    const int64_t today_ist = (now_wall_ns() + ist_offset_ns) / day_ns;

    std::string line;
    size_t line_number = 0;
    while (std::getline(in, line)) {
        ++line_number;
        if (line.empty()) continue;
        nlohmann::json record;
        try {
            record = nlohmann::json::parse(line);
        } catch (const std::exception& e) {
            state.valid = false;
            state.error = "invalid JSON at line " + std::to_string(line_number) + ": " + e.what();
            return state;
        }
        if (!record.is_object() || record.value("schema", std::string{}) != "mft-063-v1") {
            state.valid = false;
            state.error = "unexpected journal schema at line " + std::to_string(line_number);
            return state;
        }
        const std::string event = record.value("event", std::string{});
        if (event == "pnl_fill") {
            ++state.record_count;
            continue;
        }
        // MFT-159: a delivery fee stays with the delivery book across a restart.
        if (event == "pnl_fee") {
            ++state.record_count;
            if (is_delivery(product_from_journal(record.value("product", std::string{})))) {
                const int64_t fee = record.value("fee_paise", int64_t{0});
                const std::string symbol = record.value("symbol", std::string{});
                if (fee <= 0 || symbol.empty()) {
                    state.valid = false;
                    state.error = "invalid delivery fee at line " + std::to_string(line_number);
                    return state;
                }
                state.delivery_realized_paise -= fee;
                state.delivery_realized_by_symbol[symbol] -= fee;
                const int64_t stamp = record.value("ts_wall_ns", int64_t{0});
                if (stamp > 0 && (stamp + ist_offset_ns) / day_ns == today_ist)
                    state.delivery_realized_today_paise -= fee;
            }
            continue;
        }
        if (!record.contains("client_order_id") || !record.contains("symbol") ||
            !record.contains("status") || !record.contains("qty")) {
            state.valid = false;
            state.error = "incomplete order record at line " + std::to_string(line_number);
            return state;
        }

        const OrderId id = record.value("client_order_id", OrderId{0});
        if (id == 0 || event.empty()) {
            state.valid = false;
            state.error = "invalid order identity at line " + std::to_string(line_number);
            return state;
        }
        JournalOrderProjection& order = state.orders[id];
        order.client_order_id = id;
        order.persisted_sequence = record.value("persisted_sequence", uint64_t{0});
        order.exchange_order_id = record.value("exchange_order_id", std::string{});
        order.symbol = record.value("symbol", std::string{});
        order.side = record.value("side", std::string{});
        order.status = record.value("status", std::string{});
        order.qty = record.value("qty", Quantity{0});
        order.filled_qty = record.value("filled_qty", Quantity{0});
        order.price = record.value("price", PriceTicks{0});
        order.product = product_from_journal(record.value("product", std::string{}));

        if (event == "fill") {
            const Quantity fill_qty = record.value("fill_qty", Quantity{0});
            if (fill_qty <= 0 || order.symbol.empty() || order.side.empty()) {
                state.valid = false;
                state.error = "invalid fill record at line " + std::to_string(line_number);
                return state;
            }
            const Quantity signed_qty = order.side == "BUY" ? fill_qty : -fill_qty;
            Quantity& net = state.positions[order.symbol];
            const Quantity before = net;
            net += signed_qty;
            // MFT-152 step 3a: product and average cost of the open quantity,
            // following PositionPnL -- product set on open from flat, a fill
            // on the same side re-averages, a reducing fill keeps the cost, and
            // a fill that crosses zero opens the remainder at its own price.
            const PriceTicks fill_price = record.value("fill_price", PriceTicks{0});
            if (before != 0 && (before > 0) != (signed_qty > 0)) {
                const auto prior = state.position_states.find(order.symbol);
                if (prior != state.position_states.end() && is_delivery(prior->second.product)) {
                    const Quantity closed = std::min(std::llabs(signed_qty), std::llabs(before));
                    const int64_t realized =
                        (fill_price - prior->second.avg_price) * closed * (before > 0 ? 1 : -1);
                    state.delivery_realized_paise += realized;
                    state.delivery_realized_by_symbol[order.symbol] += realized;
                    const int64_t stamp = record.value("ts_wall_ns", int64_t{0});
                    if (stamp > 0 && (stamp + ist_offset_ns) / day_ns == today_ist)
                        state.delivery_realized_today_paise += realized;
                }
            }
            if (net == 0) {
                state.position_states.erase(order.symbol);
            } else {
                JournalPositionState& pos = state.position_states[order.symbol];
                const bool opened = before == 0;
                const bool crossed = !opened && ((before > 0) != (net > 0));
                if (opened || crossed) {
                    pos.product = order.product;
                    pos.avg_price = fill_price;
                } else if ((before > 0) == (signed_qty > 0)) {
                    const __int128 cost = static_cast<__int128>(pos.avg_price) * std::llabs(before) +
                                          static_cast<__int128>(fill_price) * std::llabs(signed_qty);
                    pos.avg_price = static_cast<PriceTicks>(cost / std::llabs(net));
                }
            }
        }
        ++state.record_count;
    }
    return state;
}


class OrderManager {
public:
    // MFT-024: opt-in, called once at startup by whoever needs a
    // broker-facing sequence number that survives a restart (see
    // docs/mft_readiness/core_edit_authorizations/mft-024.md for why
    // this is a second counter, deliberately independent of next_id_ and
    // the fixed kMaxOrders-slot array it indexes). Most OrderManager
    // instances (tests, the backtester, StartupValidator's kill-switch
    // dry run) never call this and get an in-memory-only counter that
    // resets harmlessly each run, since nothing outside this process
    // ever observes persisted_sequence unless a live broker order is
    // actually placed.
    //
    // Loads the existing next-value from `path` if present and
    // parseable; starts at 1 otherwise (first-ever run, or a corrupt/
    // unreadable file -- there is no prior valid record to recover, so
    // starting over is the only sane default, same defensive posture
    // this codebase already takes elsewhere for unreadable state).
    // Immediately re-persists that starting value, so the file exists
    // and is valid from the first call rather than only after the first
    // order. Returns false (logged by the caller, not fatal here) if the
    // write itself fails -- e.g. runtime/ is not writable -- matching
    // how internal_api_server_.start()'s own failure is handled: a
    // logged warning, not a startup-blocking condition.
    bool enable_persisted_order_sequence(const std::filesystem::path& path) {
        std::lock_guard<std::mutex> lock(mutex_);
        persisted_sequence_path_ = path;
        std::error_code ec;
        std::filesystem::create_directories(path.parent_path(), ec);
        std::ifstream in(path);
        uint64_t loaded = 0;
        if (in.is_open() && (in >> loaded) && loaded > 0) {
            persisted_sequence_next_ = loaded;
        } else {
            persisted_sequence_next_ = 1;
        }
        return write_persisted_sequence_locked(persisted_sequence_next_);
    }

    void set_logger(AsyncJsonLogger* logger) {
        std::lock_guard<std::mutex> lock(mutex_);
        logger_ = logger;
    }

    void set_journal(WriteAheadJournal* journal) {
        std::lock_guard<std::mutex> lock(mutex_);
        journal_ = journal;
    }

    void set_promotion_state(std::atomic<PromotionState>* state) {
        std::lock_guard<std::mutex> lock(mutex_);
        promotion_state_ = state;
    }

    // MFT-050: opt-in audit trail persistence, mirroring
    // enable_persisted_order_sequence(). Opens the file in append mode so
    // multiple process restarts accumulate into the same file. Returns false
    // (logged by caller, not fatal) if the file cannot be opened — matching
    // the non-blocking startup posture used elsewhere.
    bool enable_audit_trail(const std::filesystem::path& path) {
        std::lock_guard<std::mutex> lock(mutex_);
        std::error_code ec;
        std::filesystem::create_directories(path.parent_path(), ec);
        audit_trail_stream_.open(path, std::ios::app);
        if (!audit_trail_stream_.is_open()) return false;
        audit_trail_path_ = path;
        return true;
    }

    // Returns the number of audit events that overflowed the in-memory array
    // and were written only to the file (not to audit_[]). Zero when the array
    // has not been exhausted.
    size_t audit_overflow_count() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return audit_overflowed_;
    }

    bool is_exhausted() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return order_count_ >= kMaxOrders || next_id_ > kMaxOrders;
    }

    bool slot_warning_emitted() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return warned_75_;
    }

    size_t available_slots() const {
        std::lock_guard<std::mutex> lock(mutex_);
        if (order_count_ >= kMaxOrders || next_id_ > kMaxOrders) return 0;
        return kMaxOrders - (next_id_ - 1);
    }

    size_t used_slots() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return next_id_ > 0 ? static_cast<size_t>(next_id_ - 1) : 0;
    }

    RejectReason last_reject_reason() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return last_reject_reason_;
    }

    OrderId submit(const OrderIntent& intent) {
        std::lock_guard<std::mutex> lock(mutex_);

        if (promotion_state_ && promotion_state_->load(std::memory_order_acquire) != PromotionState::ACTIVE) {
            last_reject_reason_ = RejectReason::NotPromoted;
            return 0;
        }

        if (intent.qty <= 0) {
            last_reject_reason_ = RejectReason::BadQuantity;
            return 0;
        }
        if (order_count_ >= kMaxOrders || next_id_ > kMaxOrders) {
            last_reject_reason_ = RejectReason::OrderSlotsExhausted;
            if (!warned_exhausted_) {
                warned_exhausted_ = true;
                if (logger_) {
                    logger_->log_fast("oms", "CRITICAL", "order_slots_exhausted",
                                      std::string("\"used\":") + std::to_string(next_id_ - 1) +
                                      ",\"capacity\":" + std::to_string(kMaxOrders));
                }
                std::cerr << "[OMS CRITICAL] Order slot capacity exhausted ("
                          << kMaxOrders << "/" << kMaxOrders << ")\n";
            }
            return 0;
        }

        const OrderId id = next_id_;
        const size_t idx = static_cast<size_t>(id - 1);

        // MFT-024: only allocated when persistence was actually enabled --
        // an OrderManager that never called enable_persisted_order_sequence()
        // (tests, the backtester, StartupValidator's kill-switch dry run)
        // leaves persisted_sequence at its documented default of 0, rather
        // than quietly handing out an in-memory-only number that LOOKS
        // like a durable sequence but is not one; nothing should ever read
        // it as meaningful in that case, and populating it anyway would
        // only invite a future caller to trust a number that resets on
        // every restart. Write-ahead when it IS enabled: the NEXT value is
        // persisted to disk before the CURRENT one is ever handed to a
        // caller. A crash after this write completes starts the next
        // process one past whatever was just allocated here, whether or
        // not that order actually reached the broker; a crash before it
        // completes leaves the on-disk value exactly as it was (temp-file
        // + atomic rename in write_persisted_sequence_locked never leaves
        // a torn/partial value), so the worst case is this one value's own
        // persistence not having happened yet -- it is never reissued once
        // the write does complete.
        uint64_t persisted_seq = 0;
        if (!persisted_sequence_path_.empty()) {
            persisted_seq = persisted_sequence_next_;
            if (!write_persisted_sequence_locked(persisted_seq + 1)) {
                return journal_failure_locked();
            }
        }

        OrderRecord order;
        order.client_order_id = id;
        order.symbol = intent.symbol;
        order.side = intent.side;
        order.type = intent.type;
        order.time_in_force = intent.time_in_force;
        order.order_class = intent.order_class;
        order.qty = intent.qty;
        order.price = intent.price;
        order.expire_time_ns = intent.expire_time_ns;
        order.take_profit_price = intent.take_profit_price;
        order.stop_loss_price = intent.stop_loss_price;
        order.trigger_price = intent.trigger_price;
        order.parent_order_id = intent.parent_order_id;
        order.tag = intent.tag;
        order.product = intent.product;
        order.status = OrderStatus::PendingAck;
        order.create_time_ns = now_ns();
        order.last_update_ns = order.create_time_ns;
        order.fixed_symbol.assign(intent.symbol);
        order.persisted_sequence = persisted_seq;

        if (!append_order_journal_locked("submit", order)) return 0;

        next_id_++;
        if (!persisted_sequence_path_.empty()) persisted_sequence_next_ = persisted_seq + 1;
        // MFT-030: loud warning when slot capacity reaches 75% (3,072 / 4,096)
        if (!warned_75_ && (next_id_ - 1) >= (kMaxOrders * 3 / 4)) {
            warned_75_ = true;
            if (logger_) {
                logger_->log_fast("oms", "WARN", "order_slots_warning",
                                  std::string("\"used\":") + std::to_string(next_id_ - 1) +
                                  ",\"capacity\":" + std::to_string(kMaxOrders) +
                                  ",\"pct\":75");
            }
            std::cerr << "[OMS WARN] Order slots reached 75% capacity ("
                      << (next_id_ - 1) << "/" << kMaxOrders << ")\n";
        }
        orders_[idx] = std::move(order);
        occupied_[idx] = true;
        order_count_++;
        open_count_++;
        append_audit_locked(AuditEventType::Submit, orders_[idx]);
        return id;
    }

    bool acknowledge(OrderId id, std::string exchange_id) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* order = find_locked(id);
        if (!order || is_terminal(order->status)) return false;
        OrderRecord next = *order;
        next.exchange_order_id = std::move(exchange_id);
        next.status = OrderStatus::Live;
        next.last_update_ns = now_ns();
        if (!append_order_journal_locked("ack", next)) return false;
        *order = std::move(next);
        append_audit_locked(AuditEventType::Ack, *order);
        return true;
    }

    bool reject(OrderId id, RejectReason reason = RejectReason::None) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* order = find_locked(id);
        if (!order) return false;
        OrderRecord next = *order;
        next.reject_reason = reason;
        close_order_values(next, OrderStatus::Rejected);
        if (!append_order_journal_locked("reject", next)) return false;
        const bool was_open = !is_terminal(order->status);
        *order = std::move(next);
        if (was_open && open_count_ > 0) open_count_--;
        append_audit_locked(AuditEventType::Rejected, *order);
        return true;
    }

    bool cancel(OrderId id) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* order = find_locked(id);
        if (!order || is_terminal(order->status)) return false;
        OrderRecord next = *order;
        next.status = OrderStatus::CancelPending;
        next.last_update_ns = now_ns();
        if (!append_order_journal_locked("cancel_request", next)) return false;
        *order = std::move(next);
        append_audit_locked(AuditEventType::CancelRequest, *order);
        return true;
    }

    bool cancelled(OrderId id) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* order = find_locked(id);
        if (!order || is_terminal(order->status)) return false;
        OrderRecord next = *order;
        close_order_values(next, OrderStatus::Cancelled);
        if (!append_order_journal_locked("cancelled", next)) return false;
        if (open_count_ > 0) open_count_--;
        *order = std::move(next);
        append_audit_locked(AuditEventType::Cancelled, *order);
        return true;
    }

    bool amend(OrderId id, Quantity qty, PriceTicks price) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* order = find_locked(id);
        if (!order || is_terminal(order->status) || qty <= 0 || qty < order->filled_qty) return false;
        if (is_limit_type(order->type) && price <= 0) return false;
        OrderRecord next = *order;
        next.qty = qty;
        next.price = price;
        next.last_update_ns = now_ns();
        if (!append_order_journal_locked("amend", next)) return false;
        *order = std::move(next);
        append_audit_locked(AuditEventType::Amend, *order);
        return true;
    }

    std::optional<Fill> on_fill(OrderId id, Quantity qty, PriceTicks price) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* order = find_locked(id);
        if (!order || is_terminal(order->status) || qty <= 0 || price <= 0 ||
            order->filled_qty + qty > order->qty) {
            return std::nullopt;
        }
        const Quantity old_filled = order->filled_qty;
        OrderRecord next = *order;
        next.filled_qty += qty;
        next.avg_fill_price = old_filled == 0
            ? price
            : ((order->avg_fill_price * old_filled) + (price * qty)) / next.filled_qty;
        next.status = next.filled_qty == next.qty ? OrderStatus::Filled : OrderStatus::PartiallyFilled;
        next.last_update_ns = now_ns();
        const std::string extra = std::string("\"fill_qty\":") + std::to_string(qty) +
            ",\"fill_price\":" + std::to_string(price) +
            ",\"fill_ts_ns\":" + std::to_string(next.last_update_ns);
        if (!append_order_journal_locked("fill", next, extra)) return std::nullopt;
        if (next.status == OrderStatus::Filled && open_count_ > 0) open_count_--;
        *order = std::move(next);
        append_audit_locked(order->status == OrderStatus::Filled ? AuditEventType::Fill : AuditEventType::PartialFill, *order);

        Fill fill;
        fill.client_order_id = id;
        fill.symbol = order->symbol;
        fill.side = order->side;
        fill.qty = qty;
        fill.price = price;
        fill.ts_ns = order->last_update_ns;
        fill.leaves_qty = order->leaves_qty();
        fill.fixed_symbol.assign(order->symbol);
        fill.product = order->product;
        return fill;
    }

    size_t open_order_count() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return open_count_;
    }

    size_t open_order_count(const std::string& symbol) const {
        std::lock_guard<std::mutex> lock(mutex_);
        size_t count = 0;
        for (size_t i = 0; i < kMaxOrders; ++i) {
            if (!occupied_[i]) continue;
            const auto& order = orders_[i];
            if (order.symbol == symbol && !is_terminal(order.status)) count++;
        }
        return count;
    }

    size_t open_order_count(const std::string& symbol, Side side) const {
        std::lock_guard<std::mutex> lock(mutex_);
        size_t count = 0;
        for (size_t i = 0; i < kMaxOrders; ++i) {
            if (!occupied_[i]) continue;
            const auto& order = orders_[i];
            if (order.symbol == symbol && order.side == side && !is_terminal(order.status)) count++;
        }
        return count;
    }

    std::optional<OrderRecord> find_open_order(const std::string& symbol,
                                               Side side,
                                               std::string_view tag,
                                               OrderType type) const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::optional<OrderRecord> newest;
        for (size_t i = 0; i < kMaxOrders; ++i) {
            if (!occupied_[i]) continue;
            const auto& order = orders_[i];
            if (order.symbol != symbol || order.side != side || order.type != type ||
                order.tag != tag || is_terminal(order.status)) {
                continue;
            }
            if (!newest || order.last_update_ns >= newest->last_update_ns) newest = order;
        }
        return newest;
    }

    Quantity open_leaves_for_symbol(const std::string& symbol) const {
        std::lock_guard<std::mutex> lock(mutex_);
        Quantity total = 0;
        for (size_t i = 0; i < kMaxOrders; ++i) {
            if (!occupied_[i]) continue;
            const auto& order = orders_[i];
            if (order.symbol != symbol || is_terminal(order.status)) continue;
            total += order.side == Side::Buy ? order.leaves_qty() : -order.leaves_qty();
        }
        return total;
    }

    NotionalPaise open_notional_paise() const {
        std::lock_guard<std::mutex> lock(mutex_);
        NotionalPaise total = 0;
        for (size_t i = 0; i < kMaxOrders; ++i) {
            if (!occupied_[i]) continue;
            const auto& order = orders_[i];
            if (is_terminal(order.status)) continue;
            const NotionalPaise n = safe_notional(order.price, order.leaves_qty());
            if (std::numeric_limits<NotionalPaise>::max() - total < n) {
                return std::numeric_limits<NotionalPaise>::max();
            }
            total += n;
        }
        return total;
    }

    std::optional<OrderRecord> get(OrderId id) const {
        std::lock_guard<std::mutex> lock(mutex_);
        if (id == 0 || id > kMaxOrders || !occupied_[static_cast<size_t>(id - 1)]) return std::nullopt;
        return orders_[static_cast<size_t>(id - 1)];
    }

    std::vector<OrderRecord> open_orders() const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::vector<OrderRecord> out;
        out.reserve(open_count_);
        for (size_t i = 0; i < kMaxOrders; ++i) {
            if (!occupied_[i]) continue;
            const auto& order = orders_[i];
            if (!is_terminal(order.status)) out.push_back(order);
        }
        return out;
    }

    std::vector<OrderId> expire_gtd(int64_t current_time_ns) {
        std::lock_guard<std::mutex> lock(mutex_);
        std::vector<OrderId> expired;
        for (size_t i = 0; i < kMaxOrders; ++i) {
            if (!occupied_[i]) continue;
            auto& order = orders_[i];
            if (is_terminal(order.status) || order.time_in_force != TimeInForce::GTD ||
                order.expire_time_ns <= 0 || order.expire_time_ns > current_time_ns) {
                continue;
            }
            OrderRecord next = order;
            next.reject_reason = RejectReason::Expired;
            close_order_values(next, OrderStatus::Cancelled);
            if (!append_order_journal_locked("expired", next)) continue;
            if (open_count_ > 0) open_count_--;
            order = std::move(next);
            append_audit_locked(AuditEventType::Cancelled, order);
            expired.push_back(order.client_order_id);
        }
        return expired;
    }

    std::vector<AuditEvent> audit_events() const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::vector<AuditEvent> out;
        out.reserve(audit_count_);
        for (size_t i = 0; i < audit_count_; ++i) out.push_back(audit_[i]);
        return out;
    }

    // MFT-065: restore internal state from a journal replay.
    // Updates occupied_, orders_, and next_id_ to match recovered records.
    void restore_state(const std::unordered_map<OrderId, JournalOrderProjection>& recovered_orders) {
        std::lock_guard<std::mutex> lock(mutex_);
        next_id_ = 1;
        order_count_ = 0;
        open_count_ = 0;
        occupied_.fill(false);

        for (const auto& [id, proj] : recovered_orders) {
            if (id == 0 || id > kMaxOrders) continue;
            const size_t idx = static_cast<size_t>(id - 1);

            OrderRecord order;
            order.client_order_id = id;
            order.exchange_order_id = proj.exchange_order_id;
            order.symbol = proj.symbol;
            order.side = (proj.side == "BUY") ? Side::Buy : Side::Sell;
            order.type = OrderType::Limit; // Simplified: journal only stores a few types
            order.time_in_force = TimeInForce::DAY;
            order.order_class = OrderClass::Single;
            order.qty = proj.qty;
            order.filled_qty = proj.filled_qty;
            order.price = proj.price;
            order.fixed_symbol.assign(order.symbol);
            order.persisted_sequence = proj.persisted_sequence;

            // Map status string back to enum
            std::string_view s = proj.status;
            if (s == "NEW") order.status = OrderStatus::New;
            else if (s == "PENDING_ACK") order.status = OrderStatus::PendingAck;
            else if (s == "LIVE") order.status = OrderStatus::Live;
            else if (s == "PARTIALLY_FILLED") order.status = OrderStatus::PartiallyFilled;
            else if (s == "FILLED") order.status = OrderStatus::Filled;
            else if (s == "CANCEL_PENDING") order.status = OrderStatus::CancelPending;
            else if (s == "CANCELLED") order.status = OrderStatus::Cancelled;
            else if (s == "REJECTED") order.status = OrderStatus::Rejected;
            else order.status = OrderStatus::New;

            orders_[idx] = std::move(order);
            occupied_[idx] = true;
            order_count_++;
            if (!is_terminal(orders_[idx].status)) open_count_++;
            if (id >= next_id_) next_id_ = id + 1;
        }
    }


    static bool is_terminal(OrderStatus status) {
        return status == OrderStatus::Filled ||
               status == OrderStatus::Cancelled ||
               status == OrderStatus::Rejected;
    }

private:
    OrderRecord* find_locked(OrderId id) {
        if (id == 0 || id > kMaxOrders) return nullptr;
        const size_t idx = static_cast<size_t>(id - 1);
        return occupied_[idx] ? &orders_[idx] : nullptr;
    }

    static void close_order_values(OrderRecord& order, OrderStatus status) {
        order.status = status;
        order.last_update_ns = now_ns();
    }

    OrderId journal_failure_locked() {
        last_reject_reason_ = RejectReason::TransportFailure;
        if (logger_) logger_->log_fast("oms", "CRITICAL", "write_ahead_journal_failed");
        return 0;
    }

    bool append_order_journal_locked(std::string_view event,
                                     const OrderRecord& order,
                                     std::string_view extra = {}) {
        if (!journal_) return true;
        std::string line = std::string("{\"schema\":\"mft-063-v1\",\"event\":\"") +
            journal_json_escape(event) + "\",\"ts_ns\":" + std::to_string(now_ns()) +
            ",\"ts_wall_ns\":" + std::to_string(now_wall_ns()) +
            ",\"client_order_id\":" + std::to_string(order.client_order_id) +
            ",\"persisted_sequence\":" + std::to_string(order.persisted_sequence) +
            ",\"symbol\":\"" + journal_json_escape(order.symbol) +
            "\",\"side\":\"" + to_string(order.side) +
            "\",\"order_type\":\"" + to_string(order.type) +
            "\",\"status\":\"" + to_string(order.status) +
            "\",\"qty\":" + std::to_string(order.qty) +
            ",\"filled_qty\":" + std::to_string(order.filled_qty) +
            ",\"leaves_qty\":" + std::to_string(order.leaves_qty()) +
            ",\"price\":" + std::to_string(order.price) +
            ",\"avg_fill_price\":" + std::to_string(order.avg_fill_price) +
            ",\"exchange_order_id\":\"" + journal_json_escape(order.exchange_order_id) +
            "\",\"tag\":\"" + journal_json_escape(order.tag) +
            "\",\"reject_reason\":\"" + to_string(order.reject_reason) +
            "\",\"product\":\"" + to_string(order.product) + "\"";
        if (!extra.empty()) line += "," + std::string(extra);
        line += "}";
        if (journal_->append(line)) return true;
        last_reject_reason_ = RejectReason::TransportFailure;
        if (logger_) logger_->log_fast("oms", "CRITICAL", "write_ahead_journal_failed");
        return false;
    }

    void append_audit_locked(AuditEventType type, const OrderRecord& order) {
        const int64_t steady = now_ns();
        const int64_t wall   = now_wall_ns();

        // MFT-050: write to the durable append-only file whenever persistence
        // is enabled. This happens whether or not the in-memory array has
        // space, so the file is always the complete record and no event is
        // silently lost when persistence is enabled.
        if (audit_trail_stream_.is_open()) {
            // Stack-allocated buffer — no heap allocation on the hot path.
            char line[256];
            const int n = std::snprintf(
                line, sizeof(line),
                "{\"ts_ns\":%lld,\"ts_wall_ns\":%lld,\"type\":\"%s\","
                "\"order_id\":%llu,\"status\":\"%s\","
                "\"qty\":%lld,\"price\":%lld,\"reject\":\"%s\"}\n",
                static_cast<long long>(steady),
                static_cast<long long>(wall),
                to_string(type),
                static_cast<unsigned long long>(order.client_order_id),
                to_string(order.status),
                static_cast<long long>(order.qty),
                static_cast<long long>(order.price),
                to_string(order.reject_reason));
            if (n > 0 && static_cast<size_t>(n) < sizeof(line)) {
                audit_trail_stream_.write(line, n);
                audit_trail_stream_.flush();
            }
        }

        // MFT-050: overflow is now a loud error rather than a silent drop.
        // The event has already been written to the file above (if enabled),
        // so no evidence is lost when persistence is active.
        if (audit_count_ >= audit_.size()) {
            ++audit_overflowed_;
            if (logger_) {
                char ctx[128];
                std::snprintf(ctx, sizeof(ctx),
                    "\"order_id\":%llu,\"type\":\"%s\",\"total_overflowed\":%zu",
                    static_cast<unsigned long long>(order.client_order_id),
                    to_string(type),
                    audit_overflowed_);
                logger_->log_fast("oms", "CRITICAL", "audit_trail_overflow", ctx);
            }
            return;
        }

        audit_[audit_count_++] = AuditEvent{
            type, order.client_order_id, order.status,
            order.qty, order.price, order.reject_reason,
            steady, wall
        };
    }

    // MFT-024: write-to-temp-then-rename, the standard crash-safe update
    // pattern -- std::filesystem::rename is atomic on the POSIX
    // filesystems this desk deploys to, so a reader (the next process's
    // own enable_persisted_order_sequence() call) can only ever observe
    // the complete old value or the complete new one, never a torn
    // partial write. No-op (returns true) when persistence was never
    // enabled, so callers do not need to branch on that themselves.
    // Bounded to what a portable std::ofstream::flush() can promise --
    // protects against an ordinary process crash/restart, not against an
    // OS buffer surviving a hard power-loss event; see this item's own
    // authorization record for why a raw fsync() is out of proportion
    // for what this task asks for.
    bool write_persisted_sequence_locked(uint64_t next_value) const {
        if (persisted_sequence_path_.empty()) return true;
        const std::filesystem::path tmp = persisted_sequence_path_.string() + ".tmp";
        {
            std::ofstream out(tmp, std::ios::trunc);
            if (!out.is_open()) return false;
            out << next_value;
            out.flush();
            if (!out.good()) return false;
        }
        std::error_code ec;
        std::filesystem::rename(tmp, persisted_sequence_path_, ec);
        return !ec;
    }

    mutable std::mutex mutex_;
    std::array<OrderRecord, kMaxOrders> orders_{};
    std::array<bool, kMaxOrders> occupied_{};
    std::array<AuditEvent, kMaxOrders * 4> audit_{};
    OrderId next_id_ = 1;
    size_t order_count_ = 0;
    size_t open_count_ = 0;
    size_t audit_count_ = 0;
    // MFT-024: independent of next_id_ above -- see
    // enable_persisted_order_sequence(). Empty path = persistence never
    // enabled; persisted_sequence_next_ then simply counts up in memory
    // for the life of this process and is discarded on destruction.
    std::filesystem::path persisted_sequence_path_;
    uint64_t persisted_sequence_next_ = 1;
    WriteAheadJournal* journal_ = nullptr;
    // MFT-030: logger and slot capacity warning/exhaustion state
    AsyncJsonLogger* logger_ = nullptr;
    bool warned_75_ = false;
    bool warned_exhausted_ = false;
    RejectReason last_reject_reason_ = RejectReason::None;
    // MFT-050: append-only audit trail file and overflow counter.
    // Empty path / closed stream = persistence never enabled.
    std::ofstream audit_trail_stream_;
    std::filesystem::path audit_trail_path_;
    size_t audit_overflowed_ = 0;
    std::atomic<PromotionState>* promotion_state_ = nullptr;
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_OMS_ORDER_MANAGER_H
