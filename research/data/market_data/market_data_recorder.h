// ============================================================================
// File: data/market_data/market_data_recorder.h
// Purpose: Async recorder that persists NormalizedMessage events to
//          day-partitioned, replay-compatible JSONL
//          (<dir>/YYYYMMDD/ticks.jsonl), consumable by
//          JsonlReplayMarketDataSource. Hot-path enqueue, worker-thread
//          file I/O, mirroring the AsyncJsonLogger pattern.
// ============================================================================

#ifndef EVENT_STREET_DATA_MARKET_DATA_RECORDER_H
#define EVENT_STREET_DATA_MARKET_DATA_RECORDER_H

#include "apps/trading-core/engine/types.h"
#include "apps/trading-core/orderbook/l2_book.h"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <nlohmann/json.hpp>
#include <string>
#include <thread>

namespace hft::prod {

class MarketDataRecorder {
public:
    MarketDataRecorder() = default;
    ~MarketDataRecorder() { stop(); }

    bool start(const std::filesystem::path& base_dir, bool enabled) {
        stop();
        enabled_.store(enabled, std::memory_order_release);
        if (!enabled) return true;

        base_dir_ = base_dir;
        current_date_.clear();
        if (!open_for_today()) {
            enabled_.store(false, std::memory_order_release);
            return false;
        }

        running_.store(true, std::memory_order_release);
        worker_ = std::thread([this] { drain_loop(); });
        return true;
    }

    void stop() {
        if (!running_.exchange(false, std::memory_order_acq_rel) && !worker_.joinable()) {
            return;
        }
        cv_.notify_all();
        if (worker_.joinable()) worker_.join();
        if (out_.is_open()) out_.close();
        enabled_.store(false, std::memory_order_release);
    }

    void record(const NormalizedMessage& msg, int64_t capture_ns) {
        if (!enabled_.load(std::memory_order_acquire)) return;
        if (!queue_.push(QueueItem{msg, capture_ns})) {
            dropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        cv_.notify_one();
    }

    bool enabled() const { return enabled_.load(std::memory_order_acquire); }
    uint64_t dropped() const { return dropped_.load(std::memory_order_relaxed); }

private:
    struct QueueItem {
        NormalizedMessage msg;
        int64_t capture_ns = 0;
    };

    // Directory partitioning needs real wall-clock time; now_ns() is a
    // steady_clock value (unspecified epoch, unrelated to calendar dates),
    // so this deliberately uses system_clock instead.
    static std::string ist_date_string_now() {
        const std::time_t utc = std::chrono::system_clock::to_time_t(std::chrono::system_clock::now());
        const std::time_t ist = utc + 5 * 3600 + 30 * 60;
        std::tm tm{};
#if defined(_WIN32)
        gmtime_s(&tm, &ist);
#else
        gmtime_r(&ist, &tm);
#endif
        char buf[32];
        std::snprintf(buf, sizeof(buf), "%04d%02d%02d", tm.tm_year + 1900, tm.tm_mon + 1, tm.tm_mday);
        return std::string(buf);
    }

    // Only ever called from the worker thread (during drain_loop or the
    // synchronous start() call before the worker is spawned).
    bool open_for_today() {
        const std::string date = ist_date_string_now();
        if (date == current_date_ && out_.is_open()) return true;

        std::error_code ec;
        const std::filesystem::path dir = base_dir_ / date;
        std::filesystem::create_directories(dir, ec);
        if (ec) return false;

        if (out_.is_open()) out_.close();
        out_.open(dir / "ticks.jsonl", std::ios::app);
        if (!out_.is_open()) return false;
        current_date_ = date;
        return true;
    }

    void drain_loop() {
        QueueItem item;
        while (running_.load(std::memory_order_acquire) || !queue_.empty()) {
            std::unique_lock<std::mutex> lock(cv_mutex_);
            cv_.wait_for(lock, std::chrono::milliseconds(50), [this] {
                return !running_.load(std::memory_order_acquire) || !queue_.empty();
            });
            lock.unlock();

            bool wrote = false;
            while (queue_.pop(item)) {
                if (!open_for_today()) {
                    dropped_.fetch_add(1, std::memory_order_relaxed);
                    continue;
                }
                write_line(item.msg, item.capture_ns);
                wrote = true;
            }
            if (wrote && out_.is_open()) out_.flush();
        }
    }

    void write_line(const NormalizedMessage& msg, int64_t capture_ns) {
        nlohmann::json j;
        j["seq"] = msg.seq;
        j["ts_ns"] = capture_ns;
        j["symbol"] = msg.symbol;

        switch (msg.type) {
            case NormalizedMessage::Type::Heartbeat:
                j["type"] = "heartbeat";
                break;
            case NormalizedMessage::Type::Idle:
                j["type"] = "idle";
                break;
            case NormalizedMessage::Type::Disconnect:
                j["type"] = "disconnect";
                break;
            case NormalizedMessage::Type::Malformed:
                j["type"] = "malformed";
                break;
            case NormalizedMessage::Type::FeedDrop:
                j["type"] = "feed_drop";
                j["observed_depth"] = msg.observed_depth;
                j["required_depth"] = msg.required_depth;
                break;
            case NormalizedMessage::Type::Snapshot: {
                j["type"] = "snapshot";
                j["ltp_paise"] = msg.ltp;
                j["checksum"] = msg.checksum;
                auto& bids = j["bids"] = nlohmann::json::array();
                for (const auto& level : msg.bids) {
                    bids.push_back({paise_to_rupees(level.price), level.qty});
                }
                auto& asks = j["asks"] = nlohmann::json::array();
                for (const auto& level : msg.asks) {
                    asks.push_back({paise_to_rupees(level.price), level.qty});
                }
                break;
            }
            case NormalizedMessage::Type::Update:
                j["type"] = "update";
                j["side"] = msg.side == Side::Buy ? "buy" : "sell";
                j["price"] = paise_to_rupees(msg.price);
                j["qty"] = msg.qty;
                j["checksum"] = msg.checksum;
                break;
        }

        out_ << j.dump() << '\n';
    }

    std::filesystem::path base_dir_;
    std::string current_date_;
    std::ofstream out_;
    SpscQueue<QueueItem, 8192> queue_;
    std::condition_variable cv_;
    std::mutex cv_mutex_;
    std::atomic<bool> running_{false};
    std::atomic<bool> enabled_{false};
    std::atomic<uint64_t> dropped_{0};
    std::thread worker_;
};

} // namespace hft::prod

#endif // EVENT_STREET_DATA_MARKET_DATA_RECORDER_H
