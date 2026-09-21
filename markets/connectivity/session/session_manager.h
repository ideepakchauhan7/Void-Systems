// ============================================================================
// File: connectivity/session/session_manager.h
// Purpose: NSE/BSE market-session gates and India-specific trading cutoffs.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_SESSION_SESSION_MANAGER_H
#define EVENT_STREET_CONNECTIVITY_SESSION_SESSION_MANAGER_H

#include "core/config/config.h"

#include <algorithm>
#include <chrono>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace hft::prod {

enum class IndiaMarketPhase : uint8_t {
    Closed,
    PreOpenOrderCollection,
    PreOpenMatch,
    Normal,
    Closing,
    PostClose
};

enum class IndiaMarketSegment : uint8_t {
    Cash,
    FuturesOptions
};

struct SessionStatus {
    IndiaMarketPhase phase = IndiaMarketPhase::Closed;
    int ist_seconds_since_midnight = 0;
    bool can_place_orders = false;
    bool can_cancel_orders = true;
    bool pre_open_strategy_mode = false;
    bool eod_flatten_due = false;
    bool square_off_due = false;
    bool feed_shutdown_due = false;
    bool is_holiday = false;
    bool is_weekend = false;
};

inline const char* to_string(IndiaMarketPhase phase) {
    switch (phase) {
        case IndiaMarketPhase::Closed: return "CLOSED";
        case IndiaMarketPhase::PreOpenOrderCollection: return "PRE_OPEN_ORDER_COLLECTION";
        case IndiaMarketPhase::PreOpenMatch: return "PRE_OPEN_MATCH";
        case IndiaMarketPhase::Normal: return "NORMAL";
        case IndiaMarketPhase::Closing: return "CLOSING";
        case IndiaMarketPhase::PostClose: return "POST_CLOSE";
    }
    return "UNKNOWN";
}

class SessionManager {
public:
    explicit SessionManager(ProdConfig cfg = {}) : cfg_(std::move(cfg)) {}

    void update_config(ProdConfig cfg) { cfg_ = std::move(cfg); }

    SessionStatus status() const { return status_for_config(cfg_); }
    bool can_place_orders() const { return status().can_place_orders; }
    bool should_enter_pre_open_mode() const { return status().pre_open_strategy_mode; }
    bool should_eod_flatten() const { return status().eod_flatten_due; }
    bool should_square_off() const { return status().square_off_due; }
    bool should_shutdown_feed() const { return status().feed_shutdown_due; }

    static constexpr int seconds_from_hms(int hour, int minute, int second = 0) {
        return hour * 3600 + minute * 60 + second;
    }

    static bool should_enforce(const ProdConfig& cfg) {
        return cfg.enforce_india_market_hours || cfg.use_live_feed || cfg.mode == "live";
    }

    // Sakamoto's algorithm: 0 = Sunday, 1 = Monday, ..., 6 = Saturday
    static constexpr int day_of_week(int y, int m, int d) noexcept {
        constexpr int t[] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4};
        if (m < 3) y -= 1;
        return (y + y / 4 - y / 100 + y / 400 + t[m - 1] + d) % 7;
    }

    static bool is_weekend_day(int y, int m, int d) noexcept {
        const int dow = day_of_week(y, m, d);
        return dow == 0 || dow == 6;
    }

    static bool parse_date_ymd(std::string_view s, int& out_y, int& out_m, int& out_d) {
        if (s.size() == 10 && s[4] == '-' && s[7] == '-') {
            out_y = (s[0] - '0') * 1000 + (s[1] - '0') * 100 + (s[2] - '0') * 10 + (s[3] - '0');
            out_m = (s[5] - '0') * 10 + (s[6] - '0');
            out_d = (s[8] - '0') * 10 + (s[9] - '0');
            return true;
        }
        if (s.size() == 8) {
            out_y = (s[0] - '0') * 1000 + (s[1] - '0') * 100 + (s[2] - '0') * 10 + (s[3] - '0');
            out_m = (s[4] - '0') * 10 + (s[5] - '0');
            out_d = (s[6] - '0') * 10 + (s[7] - '0');
            return true;
        }
        return false;
    }

    static std::string normalize_date(std::string_view s) {
        int y = 0, m = 0, d = 0;
        if (parse_date_ymd(s, y, m, d)) {
            char buf[16];
            std::snprintf(buf, sizeof(buf), "%04d-%02d-%02d", y, m, d);
            return std::string(buf);
        }
        return std::string(s);
    }

    static std::string current_ist_date() {
        using clock = std::chrono::system_clock;
        const std::time_t utc = clock::to_time_t(clock::now());
        const std::time_t ist = utc + 5 * 3600 + 30 * 60;
        std::tm tm{};
#if defined(_WIN32)
        gmtime_s(&tm, &ist);
#else
        gmtime_r(&ist, &tm);
#endif
        char buf[32];
        std::snprintf(buf, sizeof(buf), "%04d-%02d-%02d", tm.tm_year + 1900, tm.tm_mon + 1, tm.tm_mday);
        return std::string(buf);
    }

    static const std::unordered_set<std::string>& holiday_cache_for_path(const std::filesystem::path& path) {
        static std::mutex mtx;
        static std::unordered_map<std::string, std::unordered_set<std::string>> cache;
        const std::string key = path.string();

        std::lock_guard<std::mutex> lock(mtx);
        auto it = cache.find(key);
        if (it != cache.end()) {
            return it->second;
        }

        std::unordered_set<std::string> holidays;
        if (!path.empty() && std::filesystem::exists(path)) {
            std::ifstream file(path);
            if (file.is_open()) {
                try {
                    auto j = nlohmann::json::parse(file, nullptr, false);
                    if (!j.is_discarded()) {
                        const auto* arr = j.is_array() ? &j : (j.contains("holidays") && j["holidays"].is_array() ? &j["holidays"] : nullptr);
                        if (arr) {
                            for (const auto& item : *arr) {
                                if (item.is_string()) {
                                    const std::string raw = item.get<std::string>();
                                    holidays.insert(normalize_date(raw));
                                    std::string compact = raw;
                                    compact.erase(std::remove(compact.begin(), compact.end(), '-'), compact.end());
                                    holidays.insert(compact);
                                }
                            }
                        }
                    }
                } catch (...) {
                }
            }
        }
        auto [inserted, _] = cache.emplace(key, std::move(holidays));
        return inserted->second;
    }

    static bool is_holiday(std::string_view date_str, const std::filesystem::path& path = "research/data/universe/nse_holidays.json") {
        if (date_str.empty()) return false;
        const auto& set = holiday_cache_for_path(path);
        const std::string norm = normalize_date(date_str);
        return set.find(norm) != set.end();
    }

    static SessionStatus status_for_ist_seconds(
        int seconds,
        bool enforce,
        IndiaMarketSegment segment = IndiaMarketSegment::Cash,
        bool fno_extended_hours = false) {
        const int day_seconds = 24 * 3600;
        seconds %= day_seconds;
        if (seconds < 0) seconds += day_seconds;

        const bool extended = segment == IndiaMarketSegment::FuturesOptions && fno_extended_hours;
        const int normal_end = extended ? seconds_from_hms(15, 40) : seconds_from_hms(15, 30);
        const int flatten_start = extended ? seconds_from_hms(15, 30) : seconds_from_hms(15, 20);
        const int square_off_start = extended ? seconds_from_hms(15, 35) : seconds_from_hms(15, 25);
        const int shutdown_start = extended ? seconds_from_hms(15, 55) : seconds_from_hms(15, 45);

        SessionStatus status;
        status.ist_seconds_since_midnight = seconds;
        status.phase = phase_for_ist_seconds(seconds, segment, fno_extended_hours);
        status.pre_open_strategy_mode =
            status.phase == IndiaMarketPhase::PreOpenOrderCollection ||
            status.phase == IndiaMarketPhase::PreOpenMatch;
        status.eod_flatten_due =
            seconds >= flatten_start && seconds < normal_end;
        status.square_off_due =
            seconds >= square_off_start && seconds < normal_end;
        status.feed_shutdown_due = seconds >= shutdown_start;
        status.can_place_orders = !enforce || status.phase == IndiaMarketPhase::Normal;
        status.can_cancel_orders = !enforce || status.phase != IndiaMarketPhase::PreOpenOrderCollection;
        return status;
    }

    static SessionStatus status_for_date_and_seconds(
        const std::string& date_str,
        int seconds,
        bool enforce,
        const std::filesystem::path& calendar_path = "research/data/universe/nse_holidays.json",
        IndiaMarketSegment segment = IndiaMarketSegment::Cash)
    {
        int y = 0, m = 0, d = 0;
        const bool parsed = parse_date_ymd(date_str, y, m, d);
        const bool weekend = parsed && is_weekend_day(y, m, d);
        const bool holiday = is_holiday(date_str, calendar_path);

        if (enforce && (weekend || holiday)) {
            SessionStatus status;
            status.ist_seconds_since_midnight = seconds;
            status.phase = IndiaMarketPhase::Closed;
            status.can_place_orders = false;
            status.can_cancel_orders = true;
            status.is_weekend = weekend;
            status.is_holiday = holiday;
            return status;
        }

        const bool fno_extended_hours = segment == IndiaMarketSegment::FuturesOptions &&
            normalize_date(date_str) >= "2026-08-03";
        SessionStatus status = status_for_ist_seconds(seconds, enforce, segment, fno_extended_hours);
        status.is_weekend = weekend;
        status.is_holiday = holiday;
        return status;
    }

    static SessionStatus status_for_config(const ProdConfig& cfg) {
        if (!should_enforce(cfg)) {
            SessionStatus relaxed;
            relaxed.phase = IndiaMarketPhase::Normal;
            relaxed.ist_seconds_since_midnight = configured_or_current_ist_seconds(cfg);
            relaxed.can_place_orders = true;
            relaxed.can_cancel_orders = true;
            return relaxed;
        }
        const std::string date_str = cfg.session_date_override.empty() ? current_ist_date() : cfg.session_date_override;
        return status_for_date_and_seconds(
            date_str,
            configured_or_current_ist_seconds(cfg),
            true,
            cfg.holiday_calendar_path,
            segment_for_config(cfg));
    }

    static IndiaMarketPhase phase_for_ist_seconds(
        int seconds,
        IndiaMarketSegment segment = IndiaMarketSegment::Cash,
        bool fno_extended_hours = false) {
        const bool extended = segment == IndiaMarketSegment::FuturesOptions && fno_extended_hours;
        const int normal_end = extended ? seconds_from_hms(15, 40) : seconds_from_hms(15, 30);
        const int closing_end = extended ? seconds_from_hms(15, 50) : seconds_from_hms(15, 40);
        if (seconds >= seconds_from_hms(9, 0) && seconds < seconds_from_hms(9, 8)) {
            return IndiaMarketPhase::PreOpenOrderCollection;
        }
        if (seconds >= seconds_from_hms(9, 8) && seconds < seconds_from_hms(9, 15)) {
            return IndiaMarketPhase::PreOpenMatch;
        }
        if (seconds >= seconds_from_hms(9, 15) && seconds < normal_end) {
            return IndiaMarketPhase::Normal;
        }
        if (seconds >= normal_end && seconds < closing_end) {
            return IndiaMarketPhase::Closing;
        }
        if (seconds >= closing_end && seconds < seconds_from_hms(16, 0)) {
            return IndiaMarketPhase::PostClose;
        }
        return IndiaMarketPhase::Closed;
    }

    static int current_ist_seconds_since_midnight() {
        using clock = std::chrono::system_clock;
        const std::time_t utc = clock::to_time_t(clock::now());
        return ist_seconds_from_utc_epoch(utc);
    }

    static int ist_seconds_from_utc_epoch(std::time_t utc_epoch_seconds) {
        const std::time_t ist_epoch_seconds = utc_epoch_seconds + 5 * 3600 + 30 * 60;
        std::tm tm{};
#if defined(_WIN32)
        gmtime_s(&tm, &ist_epoch_seconds);
#else
        gmtime_r(&ist_epoch_seconds, &tm);
#endif
        return seconds_from_hms(tm.tm_hour, tm.tm_min, tm.tm_sec);
    }

    static bool is_fo_symbol(const std::string& symbol) {
        return symbol.find("NSE_FO|") == 0 || symbol.find("NFO|") == 0 ||
               symbol.find("_FO|") != std::string::npos;
    }

    static IndiaMarketSegment segment_for_symbol(const std::string& symbol) {
        return is_fo_symbol(symbol) ? IndiaMarketSegment::FuturesOptions : IndiaMarketSegment::Cash;
    }

    static IndiaMarketSegment segment_for_config(const ProdConfig& cfg) {
        if (!cfg.symbol.empty()) {
            return segment_for_symbol(cfg.symbol);
        }
        for (const auto& instrument_key : cfg.instrument_keys) {
            if (segment_for_symbol(instrument_key) == IndiaMarketSegment::FuturesOptions) {
                return IndiaMarketSegment::FuturesOptions;
            }
        }
        return IndiaMarketSegment::Cash;
    }

    static bool is_index_symbol(const std::string& symbol) {
        return symbol.find("NSE_INDEX|") == 0 || symbol.find("BSE_INDEX|") == 0 ||
               symbol.find("NIFTY") != std::string::npos || symbol.find("BANKNIFTY") != std::string::npos ||
               symbol.find("FINNIFTY") != std::string::npos || symbol.find("SENSEX") != std::string::npos;
    }

    static int circuit_limit_bps(const std::string& symbol, const ProdConfig& cfg) {
        return is_index_symbol(symbol) ? cfg.index_circuit_limit_bps : cfg.equity_circuit_limit_bps;
    }

private:
    static int configured_or_current_ist_seconds(const ProdConfig& cfg) {
        if (cfg.session_time_override_seconds >= 0) return cfg.session_time_override_seconds;
        return current_ist_seconds_since_midnight();
    }

    ProdConfig cfg_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_SESSION_SESSION_MANAGER_H
