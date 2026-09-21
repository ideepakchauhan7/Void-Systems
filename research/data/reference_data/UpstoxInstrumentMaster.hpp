// ============================================================================
// File: data/reference_data/UpstoxInstrumentMaster.hpp
// Purpose: Upstox instrument master downloader, parser, and validation lookup.
// ============================================================================

#ifndef EVENT_STREET_DATA_REFERENCE_DATA_UPSTOX_INSTRUMENT_MASTER_HPP
#define EVENT_STREET_DATA_REFERENCE_DATA_UPSTOX_INSTRUMENT_MASTER_HPP

#include "apps/trading-core/engine/types.h"

#include <nlohmann/json.hpp>

#include <chrono>
#include <filesystem>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

namespace hft::prod {

struct UpstoxInstrumentInfo {
    std::string instrument_key;
    std::string exchange;
    std::string symbol;
    Quantity lot_size = 1;
    PriceTicks tick_size = kDefaultTickPaise;
    std::string expiry;
    double strike = 0.0;
    std::string type;
};

class UpstoxInstrumentMaster {
public:
    bool load_csv(const std::filesystem::path& path);
    bool load_json(const std::filesystem::path& path);
    bool load_directory(const std::filesystem::path& directory);
    bool download_and_load(const std::filesystem::path& directory);
    bool load_or_download(const std::filesystem::path& directory,
                          std::chrono::hours max_age = std::chrono::hours(24));

    const UpstoxInstrumentInfo* find(const std::string& instrument_key) const;
    bool validate_quantity(const std::string& instrument_key, Quantity qty) const;
    PriceTicks round_price_to_tick(const std::string& instrument_key, PriceTicks price) const;
    size_t size() const { return instruments_.size(); }

    static std::vector<std::string> default_urls();
    static std::string filename_for_url(const std::string& url);
    static std::optional<UpstoxInstrumentInfo> parse_csv_row(
        const std::vector<std::string>& headers,
        const std::vector<std::string>& row);
    static std::optional<UpstoxInstrumentInfo> parse_json_object(const nlohmann::json& row);

private:
    void insert(UpstoxInstrumentInfo info);
    static bool stale_or_missing(const std::filesystem::path& path, std::chrono::hours max_age);

    std::unordered_map<std::string, UpstoxInstrumentInfo> instruments_;
};

} // namespace hft::prod

#endif // EVENT_STREET_DATA_REFERENCE_DATA_UPSTOX_INSTRUMENT_MASTER_HPP
