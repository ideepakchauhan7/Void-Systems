// ============================================================================
// File: core/orderbook/FastOrderBook.hpp
// Purpose: Cache-friendly fixed-window L2 book for latency benchmarks and fast strategies.
// ============================================================================

#ifndef EVENT_STREET_CORE_ORDERBOOK_FASTORDERBOOK_HPP
#define EVENT_STREET_CORE_ORDERBOOK_FASTORDERBOOK_HPP

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>

#if defined(__AVX2__)
#include <immintrin.h>
#endif

namespace hft::prod {

class FastOrderBook {
public:
    static constexpr std::size_t MAX_LEVELS = 1000;
    static constexpr double TICK_SIZE = 0.05;

    explicit FastOrderBook(double base_price = 100.0) noexcept
        : base_price_(base_price),
          best_bid_idx_(-1),
          best_ask_idx_(-1) {
        bid_qty_.fill(0.0);
        ask_qty_.fill(0.0);
        bid_price_.fill(0.0);
        ask_price_.fill(0.0);
    }

    void reset(double base_price) noexcept {
        base_price_ = base_price;
        best_bid_idx_ = -1;
        best_ask_idx_ = -1;
        bid_qty_.fill(0.0);
        ask_qty_.fill(0.0);
        bid_price_.fill(0.0);
        ask_price_.fill(0.0);
    }

    void update_bid(double price, double qty) noexcept {
        const int idx = price_to_index(price);
        if (idx < 0 || idx >= static_cast<int>(MAX_LEVELS)) return;
        bid_price_[idx] = price;
        bid_qty_[idx] = std::max(0.0, qty);
        if (qty > 0.0) {
            if (best_bid_idx_ < 0 || price > bid_price_[best_bid_idx_]) best_bid_idx_ = idx;
        } else if (idx == best_bid_idx_) {
            best_bid_idx_ = find_best_bid_idx();
        }
    }

    void update_ask(double price, double qty) noexcept {
        const int idx = price_to_index(price);
        if (idx < 0 || idx >= static_cast<int>(MAX_LEVELS)) return;
        ask_price_[idx] = price;
        ask_qty_[idx] = std::max(0.0, qty);
        if (qty > 0.0) {
            if (best_ask_idx_ < 0 || price < ask_price_[best_ask_idx_]) best_ask_idx_ = idx;
        } else if (idx == best_ask_idx_) {
            best_ask_idx_ = find_best_ask_idx();
        }
    }

    double best_bid() const noexcept {
        return best_bid_idx_ >= 0 ? bid_price_[best_bid_idx_] : 0.0;
    }

    double best_ask() const noexcept {
        return best_ask_idx_ >= 0 ? ask_price_[best_ask_idx_] : 0.0;
    }

    double mid() const noexcept {
        const double bid = best_bid();
        const double ask = best_ask();
        return bid > 0.0 && ask > 0.0 ? (bid + ask) * 0.5 : 0.0;
    }

    double spread() const noexcept {
        const double bid = best_bid();
        const double ask = best_ask();
        return bid > 0.0 && ask > 0.0 ? ask - bid : 0.0;
    }

    void get_top_bids(double* prices, double* qtys, int n) const noexcept {
        if (!prices || !qtys || n <= 0) return;
        int out = 0;
        for (int i = static_cast<int>(MAX_LEVELS) - 1; i >= 0 && out < n; --i) {
            if (bid_qty_[i] <= 0.0) continue;
            prices[out] = bid_price_[i];
            qtys[out] = bid_qty_[i];
            ++out;
        }
        for (; out < n; ++out) {
            prices[out] = 0.0;
            qtys[out] = 0.0;
        }
    }

    void get_top_asks(double* prices, double* qtys, int n) const noexcept {
        if (!prices || !qtys || n <= 0) return;
        int out = 0;
        for (std::size_t i = 0; i < MAX_LEVELS && out < n; ++i) {
            if (ask_qty_[i] <= 0.0) continue;
            prices[out] = ask_price_[i];
            qtys[out] = ask_qty_[i];
            ++out;
        }
        for (; out < n; ++out) {
            prices[out] = 0.0;
            qtys[out] = 0.0;
        }
    }

    double order_flow_imbalance_simd() const noexcept {
        const double bid = sum_simd(bid_qty_.data(), MAX_LEVELS);
        const double ask = sum_simd(ask_qty_.data(), MAX_LEVELS);
        const double total = bid + ask;
        return total > 0.0 ? (bid - ask) / total : 0.0;
    }

    static double find_best_bid_simd(const double* bids, std::size_t count) noexcept {
        if (!bids || count == 0) return 0.0;
#if defined(__AVX2__)
        std::size_t i = 0;
        __m256d max_vec = _mm256_set1_pd(-1.0);
        for (; i + 4 <= count; i += 4) {
            const __m256d v = _mm256_loadu_pd(&bids[i]);
            max_vec = _mm256_max_pd(max_vec, v);
        }
        alignas(32) double tmp[4];
        _mm256_store_pd(tmp, max_vec);
        double best = std::max(std::max(tmp[0], tmp[1]), std::max(tmp[2], tmp[3]));
        for (; i < count; ++i) best = std::max(best, bids[i]);
        return best;
#else
        double best = 0.0;
        for (std::size_t i = 0; i < count; ++i) best = std::max(best, bids[i]);
        return best;
#endif
    }

private:
    int price_to_index(double price) const noexcept {
        return static_cast<int>(std::llround((price - base_price_) / TICK_SIZE)) + static_cast<int>(MAX_LEVELS / 2);
    }

    int find_best_bid_idx() const noexcept {
        int best = -1;
        double best_price = -std::numeric_limits<double>::infinity();
        for (std::size_t i = 0; i < MAX_LEVELS; ++i) {
            if (bid_qty_[i] > 0.0 && bid_price_[i] > best_price) {
                best_price = bid_price_[i];
                best = static_cast<int>(i);
            }
        }
        return best;
    }

    int find_best_ask_idx() const noexcept {
        int best = -1;
        double best_price = std::numeric_limits<double>::infinity();
        for (std::size_t i = 0; i < MAX_LEVELS; ++i) {
            if (ask_qty_[i] > 0.0 && ask_price_[i] < best_price) {
                best_price = ask_price_[i];
                best = static_cast<int>(i);
            }
        }
        return best;
    }

    static double sum_simd(const double* values, std::size_t count) noexcept {
#if defined(__AVX2__)
        std::size_t i = 0;
        __m256d sum = _mm256_setzero_pd();
        for (; i + 4 <= count; i += 4) {
            sum = _mm256_add_pd(sum, _mm256_loadu_pd(&values[i]));
        }
        alignas(32) double tmp[4];
        _mm256_store_pd(tmp, sum);
        double total = tmp[0] + tmp[1] + tmp[2] + tmp[3];
        for (; i < count; ++i) total += values[i];
        return total;
#else
        double total = 0.0;
        for (std::size_t i = 0; i < count; ++i) total += values[i];
        return total;
#endif
    }

    alignas(64) std::array<double, MAX_LEVELS> bid_qty_{};
    alignas(64) std::array<double, MAX_LEVELS> ask_qty_{};
    alignas(64) std::array<double, MAX_LEVELS> bid_price_{};
    alignas(64) std::array<double, MAX_LEVELS> ask_price_{};
    double base_price_ = 0.0;
    int best_bid_idx_ = -1;
    int best_ask_idx_ = -1;
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ORDERBOOK_FASTORDERBOOK_HPP
