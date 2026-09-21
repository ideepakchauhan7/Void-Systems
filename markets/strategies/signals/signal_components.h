// ============================================================================
// File: strategies/signals/signal_components.h
// Purpose: Incremental O(1) signal components for alpha research and strategy code.
// ============================================================================

#ifndef EVENT_STREET_STRATEGIES_SIGNALS_SIGNAL_COMPONENTS_H
#define EVENT_STREET_STRATEGIES_SIGNALS_SIGNAL_COMPONENTS_H

#include "apps/trading-core/orderbook/l2_book.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <numbers>
#include <vector>

namespace hft::prod::signals {

class RollingSum {
public:
    explicit RollingSum(size_t capacity = 64) : buffer_(std::max<size_t>(1, capacity), 0.0) {}

    void update(double value) {
        if (count_ < buffer_.size()) {
            buffer_[head_] = value;
            sum_ += value;
            sum_sq_ += value * value;
            head_ = (head_ + 1) % buffer_.size();
            ++count_;
            return;
        }
        const double old = buffer_[head_];
        sum_ += value - old;
        sum_sq_ += value * value - old * old;
        buffer_[head_] = value;
        head_ = (head_ + 1) % buffer_.size();
    }

    double sum() const { return sum_; }
    double mean() const { return count_ == 0 ? 0.0 : sum_ / static_cast<double>(count_); }
    double variance() const {
        if (count_ < 2) return 0.0;
        const double mean_value = mean();
        return std::max(0.0, sum_sq_ / static_cast<double>(count_) - mean_value * mean_value);
    }
    double stdev() const { return std::sqrt(variance()); }
    size_t count() const { return count_; }
    size_t capacity() const { return buffer_.size(); }

private:
    std::vector<double> buffer_;
    size_t head_ = 0;
    size_t count_ = 0;
    double sum_ = 0.0;
    double sum_sq_ = 0.0;
};

class RollingVWAP {
public:
    explicit RollingVWAP(size_t period = 512)
        : notional_(std::max<size_t>(1, period)),
          volume_(std::max<size_t>(1, period)) {}

    double update(double price, double volume) {
        const double clean_volume = std::max(0.0, volume);
        notional_.update(price * clean_volume);
        volume_.update(clean_volume);
        return value();
    }

    double value() const {
        const double vol = volume_.sum();
        return vol <= 0.0 ? 0.0 : notional_.sum() / vol;
    }

private:
    RollingSum notional_;
    RollingSum volume_;
};

class EMA {
public:
    explicit EMA(size_t period = 20)
        : alpha_(2.0 / (static_cast<double>(std::max<size_t>(1, period)) + 1.0)) {}

    double update(double value) {
        if (!ready_) {
            ema_ = value;
            ready_ = true;
        } else {
            ema_ += alpha_ * (value - ema_);
        }
        return ema_;
    }

    double value() const { return ready_ ? ema_ : 0.0; }
    bool ready() const { return ready_; }

private:
    double alpha_;
    double ema_ = 0.0;
    bool ready_ = false;
};

class RSI {
public:
    explicit RSI(size_t period = 14)
        : alpha_(1.0 / static_cast<double>(std::max<size_t>(1, period))) {}

    double update(double price) {
        if (!has_last_) {
            last_price_ = price;
            has_last_ = true;
            return value();
        }
        const double change = price - last_price_;
        last_price_ = price;
        const double gain = std::max(0.0, change);
        const double loss = std::max(0.0, -change);
        if (!ready_) {
            avg_gain_ = gain;
            avg_loss_ = loss;
            ready_ = true;
        } else {
            avg_gain_ += alpha_ * (gain - avg_gain_);
            avg_loss_ += alpha_ * (loss - avg_loss_);
        }
        return value();
    }

    double value() const {
        if (!ready_) return 50.0;
        if (avg_loss_ <= 0.0) return 100.0;
        const double rs = avg_gain_ / avg_loss_;
        return 100.0 - 100.0 / (1.0 + rs);
    }

private:
    double alpha_;
    double last_price_ = 0.0;
    double avg_gain_ = 0.0;
    double avg_loss_ = 0.0;
    bool has_last_ = false;
    bool ready_ = false;
};

class OrderFlowImbalance {
public:
    explicit OrderFlowImbalance(size_t period = 256)
        : buy_(std::max<size_t>(1, period)),
          sell_(std::max<size_t>(1, period)) {}

    double update(double price, double volume) {
        double buy_volume = 0.0;
        double sell_volume = 0.0;
        if (!has_last_ || price >= last_price_) buy_volume = std::max(0.0, volume);
        if (has_last_ && price < last_price_) sell_volume = std::max(0.0, volume);
        last_price_ = price;
        has_last_ = true;
        buy_.update(buy_volume);
        sell_.update(sell_volume);
        return value();
    }

    double value() const {
        const double total = buy_.sum() + sell_.sum();
        return total <= 0.0 ? 0.0 : (buy_.sum() - sell_.sum()) / total;
    }

private:
    RollingSum buy_;
    RollingSum sell_;
    double last_price_ = 0.0;
    bool has_last_ = false;
};

class BidAskSkew {
public:
    static double compute(const L2OrderBook& book) {
        const double bid = static_cast<double>(book.best_bid().qty);
        const double ask = static_cast<double>(book.best_ask().qty);
        return bid + ask <= 0.0 ? 0.0 : (bid - ask) / (bid + ask);
    }
};

class PriceImpact {
public:
    static double estimate_bps(const L2OrderBook& book, Side side, Quantity qty) {
        if (qty <= 0 || book.mid() <= 0) return 0.0;
        const auto levels = side == Side::Buy ? book_asks(book) : book_bids(book);
        Quantity remaining = qty;
        int64_t notional = 0;
        Quantity filled = 0;
        for (const auto& level : levels) {
            if (level.price <= 0 || level.qty <= 0 || remaining <= 0) continue;
            const Quantity take = std::min(remaining, level.qty);
            notional += level.price * take;
            filled += take;
            remaining -= take;
        }
        if (filled <= 0) return 0.0;
        const double avg = static_cast<double>(notional) / static_cast<double>(filled);
        const double mid = static_cast<double>(book.mid());
        const double signed_impact = side == Side::Buy ? avg - mid : mid - avg;
        return signed_impact * 10000.0 / mid;
    }

private:
    static std::array<Level, kBookDepth> book_bids(const L2OrderBook& book) {
        std::array<Level, kBookDepth> levels{};
        PriceTicks price = book.best_bid().price;
        for (size_t i = 0; i < kBookDepth; ++i) {
            levels[i] = {price - static_cast<PriceTicks>(i) * kDefaultTickPaise,
                         book.aggregated_qty(Side::Buy, price - static_cast<PriceTicks>(i) * kDefaultTickPaise)};
        }
        levels[0] = book.best_bid();
        return levels;
    }

    static std::array<Level, kBookDepth> book_asks(const L2OrderBook& book) {
        std::array<Level, kBookDepth> levels{};
        PriceTicks price = book.best_ask().price;
        for (size_t i = 0; i < kBookDepth; ++i) {
            levels[i] = {price + static_cast<PriceTicks>(i) * kDefaultTickPaise,
                         book.aggregated_qty(Side::Sell, price + static_cast<PriceTicks>(i) * kDefaultTickPaise)};
        }
        levels[0] = book.best_ask();
        return levels;
    }
};

class RealizedVolatility {
public:
    explicit RealizedVolatility(size_t period = 256) : returns_(std::max<size_t>(2, period)) {}

    double update(double price) {
        if (price <= 0.0) return value();
        if (last_price_ > 0.0) returns_.update(std::log(price / last_price_));
        last_price_ = price;
        return value();
    }

    double value() const {
        return returns_.count() < 2 ? 0.0 : returns_.stdev() * std::sqrt(static_cast<double>(returns_.count()));
    }

private:
    RollingSum returns_;
    double last_price_ = 0.0;
};

struct Greeks {
    double delta = 0.0;
    double gamma = 0.0;
    double theta = 0.0;
    double vega = 0.0;
};

class BlackScholesGreeks {
public:
    static Greeks compute(bool call, double spot, double strike, double rate, double vol, double years) {
        if (spot <= 0.0 || strike <= 0.0 || vol <= 0.0 || years <= 0.0) return {};
        const double sqrt_t = std::sqrt(years);
        const double d1 = (std::log(spot / strike) + (rate + 0.5 * vol * vol) * years) / (vol * sqrt_t);
        const double d2 = d1 - vol * sqrt_t;
        const double pdf = normal_pdf(d1);
        Greeks g;
        g.delta = call ? normal_cdf(d1) : normal_cdf(d1) - 1.0;
        g.gamma = pdf / (spot * vol * sqrt_t);
        g.vega = spot * pdf * sqrt_t / 100.0;
        const double first = -(spot * pdf * vol) / (2.0 * sqrt_t);
        const double second = rate * strike * std::exp(-rate * years) * (call ? normal_cdf(d2) : normal_cdf(-d2));
        g.theta = (call ? first - second : first + second) / 365.0;
        return g;
    }

private:
    static double normal_pdf(double x) {
        return std::exp(-0.5 * x * x) / std::sqrt(2.0 * std::numbers::pi);
    }

    static double normal_cdf(double x) {
        return 0.5 * std::erfc(-x / std::sqrt(2.0));
    }
};

} // namespace hft::prod::signals

#endif // EVENT_STREET_STRATEGIES_SIGNALS_SIGNAL_COMPONENTS_H
