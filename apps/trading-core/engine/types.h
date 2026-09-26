// ============================================================================
// File: core/engine/types.h
// Purpose: Shared fixed-point primitives, order enums, and SPSC queue used by the production-paper platform.
// ============================================================================

#ifndef EVENT_STREET_CORE_ENGINE_TYPES_H
#define EVENT_STREET_CORE_ENGINE_TYPES_H

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <string>
#include <string_view>
#include <utility>

namespace hft::prod {

using PriceTicks = int64_t;
using Quantity = int64_t;
using NotionalPaise = int64_t;
using OrderId = uint64_t;

constexpr PriceTicks kPaisePerRupee = 100;
constexpr PriceTicks kDefaultTickPaise = 5;
constexpr size_t kBookDepth = 5;
constexpr size_t kMaxOrders = 4096;
constexpr size_t kQueueCapacity = 4096;
constexpr size_t kSymbolStorage = 64;

inline int64_t now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}

// MFT-049: system_clock companion for reconciliation-grade wall time.
// now_ns() (steady_clock) is retained for all latency measurements.
// now_wall_ns() is used only where a Unix-epoch timestamp is required
// (audit events, log lines) so that records can be reconciled against
// broker/exchange timestamps without knowing the process start epoch.
inline int64_t now_wall_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
}

inline PriceTicks rupees_to_paise(double rupees) {
    return static_cast<PriceTicks>(std::llround(rupees * static_cast<double>(kPaisePerRupee)));
}

inline double paise_to_rupees(PriceTicks paise) {
    return static_cast<double>(paise) / static_cast<double>(kPaisePerRupee);
}

inline NotionalPaise safe_notional(PriceTicks price, Quantity qty) {
    if (price <= 0 || qty <= 0) return 0;
    if (price > std::numeric_limits<NotionalPaise>::max() / qty) {
        return std::numeric_limits<NotionalPaise>::max();
    }
    return price * qty;
}

struct FixedSymbol {
    std::array<char, kSymbolStorage> value{};

    FixedSymbol() = default;
    explicit FixedSymbol(std::string_view symbol) { assign(symbol); }

    void assign(std::string_view symbol) {
        value.fill('\0');
        const size_t n = std::min(symbol.size(), value.size() - 1);
        std::memcpy(value.data(), symbol.data(), n);
    }

    const char* c_str() const { return value.data(); }
    std::string str() const { return std::string(value.data()); }
};

struct Level {
    PriceTicks price = 0;
    Quantity qty = 0;
};

enum class Side : int8_t { Buy = 1, Sell = -1 };
enum class OrderType : uint8_t { Limit = 0, Market = 1, StopLossLimit = 2, StopLossMarket = 3 };
enum class TimeInForce : uint8_t { DAY = 0, IOC = 1, FOK = 2, GTD = 3 };
enum class OrderClass : uint8_t { Single = 0, Bracket = 1 };
enum class OrderStatus : uint8_t {
    New,
    PendingAck,
    Live,
    PartiallyFilled,
    Filled,
    CancelPending,
    Cancelled,
    Rejected
};
// MFT-152 (ADR 0002): the broker product an order and the position it builds
// belong to. Unset means "the configured default" (`upstox_product`, "I"
// today), which keeps every existing path's behaviour exactly; only a strategy
// whose execution profile is "portfolio" gets Delivery, and it gets it from the
// engine, never from strategy code. Intraday and Unset are treated alike by the
// session controls; Delivery positions survive the close.
enum class Product : uint8_t {
    Unset,
    Intraday,
    Delivery
};

inline const char* to_string(Product product) {
    switch (product) {
        case Product::Unset: return "UNSET";
        case Product::Intraday: return "INTRADAY";
        case Product::Delivery: return "DELIVERY";
    }
    return "UNKNOWN";
}

inline bool is_delivery(Product product) { return product == Product::Delivery; }

enum class PromotionState : uint8_t {
    STARTUP,
    RECONCILING,
    STANDBY,
    ACTIVE
};

inline const char* to_string(PromotionState state) {
    switch (state) {
        case PromotionState::STARTUP: return "STARTUP";
        case PromotionState::RECONCILING: return "RECONCILING";
        case PromotionState::STANDBY: return "STANDBY";
        case PromotionState::ACTIVE: return "ACTIVE";
    }
    return "UNKNOWN";
}

enum class RejectReason : uint8_t {
    None,
    KillSwitch,
    OvernightPositionGuard,
    BadQuantity,
    BadPrice,
    MaxOrderSize,
    MaxOpenOrders,
    PositionLimit,
    PriceSanity,
    FatFinger,
    GrossExposure,
    DailyLoss,
    FillRateAnomaly,
    QueueOverflow,
    BookInvalid,
    OrderThrottle,
    Expired,
    MarketClosed,
    CircuitBreaker,
    // MFT-026: broker-order-placement outcomes that were previously all
    // reported as KillSwitch, corrupting the audit trail -- a real kill
    // switch trip needs an operator to look at why it fired, a transport
    // failure is a networking/retry question, and a broker rejection is
    // about that one order's parameters or account state. See
    // docs/mft_readiness/core_edit_authorizations/mft-026.md.
    TransportFailure,   // the HTTP call to Upstox itself failed (network error, timeout, non-2xx)
    BrokerRejection,    // the broker was reached but rejected the order, or its response gave no usable order id
    // MFT-030: kMaxOrders slot capacity exhausted in OrderManager.
    OrderSlotsExhausted,
    NotPromoted,          // MFT-071: system is in STARTUP, RECONCILING, or STANDBY state
    // MFT-152: the intent's product (delivery or not) disagrees with the open
    // position's. At the broker it would open a second, differently margined
    // position in the same name. Appended last so counter indices do not move.
    ProductMismatch,
    // MFT-152 step 4: a Delivery intent while the portfolio book is locked
    // (drawdown or day-loss limit reached, or limits not configured).
    PortfolioRiskLimit
};

inline const char* to_string(Side side) {
    return side == Side::Buy ? "BUY" : "SELL";
}

inline const char* to_string(OrderStatus status) {
    switch (status) {
        case OrderStatus::New: return "NEW";
        case OrderStatus::PendingAck: return "PENDING_ACK";
        case OrderStatus::Live: return "LIVE";
        case OrderStatus::PartiallyFilled: return "PARTIALLY_FILLED";
        case OrderStatus::Filled: return "FILLED";
        case OrderStatus::CancelPending: return "CANCEL_PENDING";
        case OrderStatus::Cancelled: return "CANCELLED";
        case OrderStatus::Rejected: return "REJECTED";
    }
    return "UNKNOWN";
}

inline bool is_market_type(OrderType type) {
    return type == OrderType::Market || type == OrderType::StopLossMarket;
}

inline bool is_limit_type(OrderType type) {
    return type == OrderType::Limit || type == OrderType::StopLossLimit;
}

inline bool is_stop_type(OrderType type) {
    return type == OrderType::StopLossLimit || type == OrderType::StopLossMarket;
}

inline const char* to_string(OrderType type) {
    switch (type) {
        case OrderType::Limit: return "LIMIT";
        case OrderType::Market: return "MARKET";
        case OrderType::StopLossLimit: return "SL";
        case OrderType::StopLossMarket: return "SL-M";
    }
    return "UNKNOWN";
}

inline const char* to_string(RejectReason reason) {
    switch (reason) {
        case RejectReason::None: return "NONE";
        case RejectReason::KillSwitch: return "KILL_SWITCH";
        case RejectReason::OvernightPositionGuard: return "OVERNIGHT_POSITION_GUARD";
        case RejectReason::BadQuantity: return "BAD_QUANTITY";
        case RejectReason::BadPrice: return "BAD_PRICE";
        case RejectReason::MaxOrderSize: return "MAX_ORDER_SIZE";
        case RejectReason::MaxOpenOrders: return "MAX_OPEN_ORDERS";
        case RejectReason::PositionLimit: return "POSITION_LIMIT";
        case RejectReason::PriceSanity: return "PRICE_SANITY";
        case RejectReason::FatFinger: return "FAT_FINGER";
        case RejectReason::GrossExposure: return "GROSS_EXPOSURE";
        case RejectReason::DailyLoss: return "DAILY_LOSS";
        case RejectReason::FillRateAnomaly: return "FILL_RATE_ANOMALY";
        case RejectReason::QueueOverflow: return "QUEUE_OVERFLOW";
        case RejectReason::BookInvalid: return "BOOK_INVALID";
        case RejectReason::OrderThrottle: return "ORDER_THROTTLE";
        case RejectReason::Expired: return "EXPIRED";
        case RejectReason::MarketClosed: return "MARKET_CLOSED";
        case RejectReason::CircuitBreaker: return "CIRCUIT_BREAKER";
        case RejectReason::TransportFailure: return "TRANSPORT_FAILURE";
        case RejectReason::BrokerRejection: return "BROKER_REJECTION";
        case RejectReason::OrderSlotsExhausted: return "ORDER_SLOTS_EXHAUSTED";
        case RejectReason::NotPromoted: return "NOT_PROMOTED";
        case RejectReason::ProductMismatch: return "PRODUCT_MISMATCH";
        case RejectReason::PortfolioRiskLimit: return "PORTFOLIO_RISK_LIMIT";
    }
    return "UNKNOWN";
}

template<typename T, size_t Capacity = kQueueCapacity>
class SpscQueue {
public:
    static_assert((Capacity & (Capacity - 1)) == 0, "Capacity must be power of two");

    bool push(const T& item) noexcept {
        const size_t head = head_.load(std::memory_order_relaxed);
        const size_t next = (head + 1) & (Capacity - 1);
        if (next == tail_.load(std::memory_order_acquire)) {
            return false;
        }
        buffer_[head] = item;
        head_.store(next, std::memory_order_release);
        return true;
    }

    bool push(T&& item) noexcept {
        const size_t head = head_.load(std::memory_order_relaxed);
        const size_t next = (head + 1) & (Capacity - 1);
        if (next == tail_.load(std::memory_order_acquire)) {
            return false;
        }
        buffer_[head] = std::move(item);
        head_.store(next, std::memory_order_release);
        return true;
    }

    bool pop(T& out) noexcept {
        const size_t tail = tail_.load(std::memory_order_relaxed);
        if (tail == head_.load(std::memory_order_acquire)) {
            return false;
        }
        out = std::move(buffer_[tail]);
        tail_.store((tail + 1) & (Capacity - 1), std::memory_order_release);
        return true;
    }

    bool empty() const noexcept {
        return tail_.load(std::memory_order_acquire) == head_.load(std::memory_order_acquire);
    }

    // Occupancy from the two atomic indices, so any thread may call it. It is a
    // sample: producer and consumer keep moving while it is read.
    size_t size_approx() const noexcept {
        const size_t head = head_.load(std::memory_order_acquire);
        const size_t tail = tail_.load(std::memory_order_acquire);
        return (head - tail) & (Capacity - 1);
    }

    // One slot stays empty to tell full from empty.
    static constexpr size_t capacity() noexcept { return Capacity - 1; }

private:
    alignas(64) std::array<T, Capacity> buffer_{};
    alignas(64) std::atomic<size_t> head_{0};
    alignas(64) std::atomic<size_t> tail_{0};
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ENGINE_TYPES_H
