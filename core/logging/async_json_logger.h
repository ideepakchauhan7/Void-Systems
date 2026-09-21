// ============================================================================
// File: infrastructure/logging/async_json_logger.h
// Purpose: Async structured JSON logger with SPSC hot-path enqueue and worker-thread file draining.
// ============================================================================

#ifndef EVENT_STREET_INFRASTRUCTURE_LOGGING_ASYNC_JSON_LOGGER_H
#define EVENT_STREET_INFRASTRUCTURE_LOGGING_ASYNC_JSON_LOGGER_H

#include "apps/trading-core/engine/types.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <nlohmann/json.hpp>
#include <string>
#include <string_view>
#include <system_error>
#include <thread>
#include <utility>
#include <zlib.h>

namespace hft::prod {

class AsyncJsonLogger {
public:
    explicit AsyncJsonLogger(std::filesystem::path dir) : dir_(std::move(dir)) {}

    bool start() {
        std::error_code ec;
        std::filesystem::create_directories(dir_, ec);
        if (ec) {
            fprintf(stderr, "[DEBUG] logger start: create_directories failed: %s\n", ec.message().c_str());
            return false;
        }

        rotate_if_needed(dir_ / "system.log");
        rotate_if_needed(dir_ / "trades.log");
        rotate_if_needed(dir_ / "risk.log");
        rotate_if_needed(dir_ / "errors.log");
        rotate_if_needed(dir_ / "latency.log");
        system_.open(dir_ / "system.log", std::ios::app);
        trades_.open(dir_ / "trades.log", std::ios::app);
        risk_.open(dir_ / "risk.log", std::ios::app);
        errors_.open(dir_ / "errors.log", std::ios::app);
        latency_.open(dir_ / "latency.log", std::ios::app);
        running_.store(system_.is_open() && trades_.is_open() && risk_.is_open() &&
                           errors_.is_open() && latency_.is_open(),
                       std::memory_order_release);
        if (!running_.load(std::memory_order_acquire)) {
            fprintf(stderr, "[DEBUG] logger start: failed to open log files in %s\n", dir_.string().c_str());
            return false;
        }

        worker_ = std::thread([this] { drain_loop(); });
        return true;
    }

    void stop() {
        running_.store(false, std::memory_order_release);
        cv_.notify_all();
        if (worker_.joinable()) worker_.join();
    }

    ~AsyncJsonLogger() { stop(); }

    void log_fast(std::string_view channel, std::string_view level,
                  std::string_view event, std::string_view fields = {}) {
        if (!running_.load(std::memory_order_acquire)) return;

        LogEvent item{};
        copy_to(item.channel, channel);
        const int prefix = std::snprintf(
            item.payload.data(), item.payload.size(),
            "{\"ts_ns\":%lld,\"ts_wall_ns\":%lld,\"level\":\"%.*s\",\"event\":\"%.*s\"",
            static_cast<long long>(now_ns()),
            static_cast<long long>(now_wall_ns()),
            static_cast<int>(level.size()), level.data(),
            static_cast<int>(event.size()), event.data());
        if (prefix < 0) return;
        size_t offset = static_cast<size_t>(std::min<int>(prefix, item.payload.size() - 1));
        if (!fields.empty() && offset + 1 < item.payload.size()) {
            item.payload[offset++] = ',';
            const size_t n = std::min(fields.size(), item.payload.size() - offset - 2);
            std::memcpy(item.payload.data() + offset, fields.data(), n);
            offset += n;
        }
        if (offset + 2 < item.payload.size()) {
            item.payload[offset++] = '}';
            item.payload[offset] = '\0';
        }
        if (!queue_.push(item)) {
            dropped_.fetch_add(1, std::memory_order_relaxed);
        } else {
            cv_.notify_one();
        }
    }

    void log(std::string channel, std::string level, std::string event, nlohmann::json fields = {}) {
        fields["ts_ns"] = now_ns();
        fields["ts_wall_ns"] = now_wall_ns();  // MFT-049: system_clock for reconciliation
        fields["level"] = std::move(level);
        fields["event"] = std::move(event);
        if (!running_.load(std::memory_order_acquire)) return;

        LogEvent item{};
        copy_to(item.channel, channel);
        const std::string payload = fields.dump();
        copy_to(item.payload, payload);
        if (!queue_.push(item)) {
            dropped_.fetch_add(1, std::memory_order_relaxed);
        } else {
            cv_.notify_one();
        }
    }

    uint64_t dropped() const { return dropped_.load(std::memory_order_relaxed); }

private:
    struct LogEvent {
        std::array<char, 16> channel{};
        std::array<char, 512> payload{};
    };

    template<size_t N>
    static void copy_to(std::array<char, N>& dst, std::string_view src) {
        dst.fill('\0');
        const size_t n = std::min(src.size(), dst.size() - 1);
        std::memcpy(dst.data(), src.data(), n);
    }

    void drain_loop() {
        fprintf(stderr, "[DEBUG] logger drain_loop started\n");
        LogEvent item{};
        while (running_.load(std::memory_order_acquire) || !queue_.empty()) {
            std::unique_lock<std::mutex> lock(cv_mutex_);
            cv_.wait_for(lock, std::chrono::milliseconds(25), [this] {
                return !running_.load(std::memory_order_acquire) || !queue_.empty();
            });
            lock.unlock();

            bool wrote = false;
            while (queue_.pop(item)) {
                auto& out = stream_for(item.channel.data());
                if (out.is_open()) {
                    out << item.payload.data() << '\n';
                    wrote = true;
                } else {
                    fprintf(stderr, "[DEBUG] logger drain_loop: stream not open for channel %s\n", item.channel.data());
                }
            }
            if (wrote) {
                system_.flush();
                trades_.flush();
                risk_.flush();
                errors_.flush();
                latency_.flush();
            }
        }
        if (dropped_.load(std::memory_order_relaxed) > 0 && system_.is_open()) {
            system_ << "{\"ts_ns\":" << now_ns()
                    << ",\"ts_wall_ns\":" << now_wall_ns()
                    << ",\"level\":\"WARN\",\"event\":\"log_queue_overflow\",\"dropped\":"
                    << dropped_.load(std::memory_order_relaxed) << "}\n";
        }
        system_.flush();
        trades_.flush();
        risk_.flush();
        errors_.flush();
        latency_.flush();
    }

    std::ofstream& stream_for(std::string_view channel) {
        if (channel == "orders" || channel == "trades" || channel == "pnl") return trades_;
        if (channel == "risk") return risk_;
        if (channel == "errors") return errors_;
        if (channel == "latency") return latency_;
        return system_;
    }

    static void rotate_if_needed(const std::filesystem::path& path) {
        std::error_code ec;
        if (!std::filesystem::exists(path, ec)) return;
        if (std::filesystem::file_size(path, ec) < 16 * 1024 * 1024 || ec) return;
        const std::filesystem::path rotated = path.string() + "." + std::to_string(now_ns()) + ".gz";
        if (compress_file(path, rotated)) {
            std::filesystem::remove(path, ec);
            return;
        }
        const auto fallback = path.string() + ".1";
        std::filesystem::rename(path, fallback, ec);
    }

    static bool compress_file(const std::filesystem::path& source, const std::filesystem::path& target) {
        std::ifstream in(source, std::ios::binary);
        if (!in.is_open()) return false;
        gzFile out = gzopen(target.string().c_str(), "wb6");
        if (out == nullptr) return false;

        std::array<char, 64 * 1024> buffer{};
        bool ok = true;
        while (in.good()) {
            in.read(buffer.data(), static_cast<std::streamsize>(buffer.size()));
            const auto n = in.gcount();
            if (n <= 0) break;
            if (gzwrite(out, buffer.data(), static_cast<unsigned int>(n)) != n) {
                ok = false;
                break;
            }
        }
        if (gzclose(out) != Z_OK) ok = false;
        if (!ok) {
            std::error_code ec;
            std::filesystem::remove(target, ec);
        }
        return ok;
    }

    std::filesystem::path dir_;
    std::ofstream system_;
    std::ofstream trades_;
    std::ofstream risk_;
    std::ofstream errors_;
    std::ofstream latency_;
    SpscQueue<LogEvent, 8192> queue_;
    std::condition_variable cv_;
    std::mutex cv_mutex_;
    std::atomic<bool> running_{false};
    std::atomic<uint64_t> dropped_{0};
    std::thread worker_;
};

} // namespace hft::prod

#endif // EVENT_STREET_INFRASTRUCTURE_LOGGING_ASYNC_JSON_LOGGER_H
