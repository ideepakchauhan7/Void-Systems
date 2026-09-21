// ============================================================================
// File: data/reference_data/UpstoxInstrumentMaster.cpp
// Purpose: Upstox instrument master downloader, parser, and validation lookup.
// ============================================================================

#include "research/data/reference_data/UpstoxInstrumentMaster.hpp"

#include "markets/connectivity/upstox/UpstoxHttpClient.hpp"

#include <zlib.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <fstream>
#include <sstream>
#include <system_error>

namespace hft::prod {
namespace {

std::string lower(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
    });
    return value;
}

std::string trim(std::string value) {
    while (!value.empty() && (value.back() == '\r' || value.back() == '\n' || value.back() == ' ' || value.back() == '\t')) value.pop_back();
    size_t start = 0;
    while (start < value.size() && (value[start] == ' ' || value[start] == '\t')) ++start;
    if (start > 0) value.erase(0, start);
    return value;
}

std::vector<std::string> parse_csv_line(const std::string& line) {
    std::vector<std::string> fields;
    std::string field;
    bool quoted = false;
    for (size_t i = 0; i < line.size(); ++i) {
        const char c = line[i];
        if (quoted) {
            if (c == '"' && i + 1 < line.size() && line[i + 1] == '"') {
                field.push_back('"');
                ++i;
            } else if (c == '"') {
                quoted = false;
            } else {
                field.push_back(c);
            }
        } else if (c == '"') {
            quoted = true;
        } else if (c == ',') {
            fields.push_back(trim(field));
            field.clear();
        } else {
            field.push_back(c);
        }
    }
    fields.push_back(trim(field));
    return fields;
}

std::string get_field(const std::vector<std::string>& headers,
                      const std::vector<std::string>& row,
                      std::initializer_list<const char*> names) {
    for (const char* name : names) {
        const std::string target = lower(name);
        for (size_t i = 0; i < headers.size() && i < row.size(); ++i) {
            if (lower(headers[i]) == target) return row[i];
        }
    }
    return {};
}

Quantity parse_qty(const std::string& value, Quantity fallback) {
    try {
        if (value.empty()) return fallback;
        return static_cast<Quantity>(std::stoll(value));
    } catch (...) {
        return fallback;
    }
}

double parse_double(const std::string& value, double fallback) {
    try {
        if (value.empty()) return fallback;
        return std::stod(value);
    } catch (...) {
        return fallback;
    }
}

bool ends_with(const std::string& value, const std::string& suffix) {
    return value.size() >= suffix.size() &&
           value.compare(value.size() - suffix.size(), suffix.size(), suffix) == 0;
}

std::string read_binary_file(const std::filesystem::path& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in.is_open()) return {};
    std::ostringstream out;
    out << in.rdbuf();
    return out.str();
}

std::optional<std::string> inflate_gzip(const std::string& input) {
    if (input.empty()) return std::nullopt;
    z_stream stream{};
    stream.next_in = reinterpret_cast<Bytef*>(const_cast<char*>(input.data()));
    stream.avail_in = static_cast<uInt>(input.size());
    if (inflateInit2(&stream, MAX_WBITS + 16) != Z_OK) return std::nullopt;

    std::string output;
    std::array<char, 32768> buffer{};
    int rc = Z_OK;
    while (rc == Z_OK) {
        stream.next_out = reinterpret_cast<Bytef*>(buffer.data());
        stream.avail_out = static_cast<uInt>(buffer.size());
        rc = inflate(&stream, Z_NO_FLUSH);
        if (rc != Z_OK && rc != Z_STREAM_END) {
            inflateEnd(&stream);
            return std::nullopt;
        }
        output.append(buffer.data(), buffer.size() - stream.avail_out);
    }
    inflateEnd(&stream);
    return output;
}

bool load_file_by_extension(UpstoxInstrumentMaster& master, const std::filesystem::path& path) {
    const std::string name = path.filename().string();
    if (ends_with(name, ".json") || ends_with(name, ".json.gz")) return master.load_json(path);
    return master.load_csv(path);
}

std::string json_string(const nlohmann::json& row, std::initializer_list<const char*> names) {
    for (const char* name : names) {
        if (!row.contains(name)) continue;
        try {
            if (row[name].is_string()) return row[name].get<std::string>();
            if (row[name].is_number_integer()) return std::to_string(row[name].get<int64_t>());
            if (row[name].is_number()) return std::to_string(row[name].get<double>());
        } catch (...) {
        }
    }
    return {};
}

Quantity json_quantity(const nlohmann::json& row, std::initializer_list<const char*> names, Quantity fallback) {
    for (const char* name : names) {
        if (!row.contains(name)) continue;
        try {
            if (row[name].is_number()) return static_cast<Quantity>(std::llround(row[name].get<double>()));
            if (row[name].is_string()) return static_cast<Quantity>(std::stoll(row[name].get<std::string>()));
        } catch (...) {
        }
    }
    return fallback;
}

PriceTicks json_tick_size_paise(const nlohmann::json& row) {
    if (!row.contains("tick_size")) return kDefaultTickPaise;
    try {
        if (row["tick_size"].is_number()) {
            return static_cast<PriceTicks>(std::max<int64_t>(1, std::llround(row["tick_size"].get<double>())));
        }
        if (row["tick_size"].is_string()) {
            return static_cast<PriceTicks>(std::max<int64_t>(1, std::llround(std::stod(row["tick_size"].get<std::string>()))));
        }
    } catch (...) {
    }
    return kDefaultTickPaise;
}

} // namespace

bool UpstoxInstrumentMaster::load_csv(const std::filesystem::path& path) {
    std::ifstream in(path);
    if (!in.is_open()) return false;
    std::string line;
    if (!std::getline(in, line)) return false;
    auto headers = parse_csv_line(line);
    size_t loaded = 0;
    while (std::getline(in, line)) {
        if (line.empty()) continue;
        auto row = parse_csv_line(line);
        auto info = parse_csv_row(headers, row);
        if (!info) continue;
        insert(std::move(*info));
        ++loaded;
    }
    return loaded > 0;
}

bool UpstoxInstrumentMaster::load_json(const std::filesystem::path& path) {
    std::string payload = read_binary_file(path);
    if (payload.empty()) return false;
    if (ends_with(path.filename().string(), ".gz")) {
        auto inflated = inflate_gzip(payload);
        if (!inflated) return false;
        payload = std::move(*inflated);
    }

    nlohmann::json root;
    try {
        root = nlohmann::json::parse(payload);
    } catch (...) {
        return false;
    }
    if (!root.is_array()) return false;

    size_t loaded = 0;
    for (const auto& row : root) {
        auto info = parse_json_object(row);
        if (!info) continue;
        insert(std::move(*info));
        ++loaded;
    }
    return loaded > 0;
}

bool UpstoxInstrumentMaster::load_directory(const std::filesystem::path& directory) {
    bool loaded = false;
    for (const auto& url : default_urls()) {
        loaded = load_file_by_extension(*this, directory / filename_for_url(url)) || loaded;
    }
    if (!loaded) {
        std::error_code ec;
        for (const auto& entry : std::filesystem::directory_iterator(directory, ec)) {
            if (ec || !entry.is_regular_file()) continue;
            const std::string name = entry.path().filename().string();
            if (ends_with(name, ".csv") || ends_with(name, ".json") || ends_with(name, ".json.gz")) {
                loaded = load_file_by_extension(*this, entry.path()) || loaded;
            }
        }
    }
    return loaded;
}

bool UpstoxInstrumentMaster::download_and_load(const std::filesystem::path& directory) {
    std::error_code ec;
    std::filesystem::create_directories(directory, ec);
    UpstoxHttpClient client("https://assets.upstox.com");
    bool loaded = false;
    for (const auto& url : default_urls()) {
        const auto response = client.get(url);
        if (!response.ok() || response.body.empty()) continue;
        const auto path = directory / filename_for_url(url);
        std::ofstream out(path, std::ios::binary | std::ios::trunc);
        if (!out.is_open()) continue;
        out << response.body;
        out.close();
        loaded = load_file_by_extension(*this, path) || loaded;
    }
    return loaded;
}

bool UpstoxInstrumentMaster::load_or_download(const std::filesystem::path& directory,
                                              std::chrono::hours max_age) {
    bool all_fresh = true;
    for (const auto& url : default_urls()) {
        if (stale_or_missing(directory / filename_for_url(url), max_age)) {
            all_fresh = false;
            break;
        }
    }
    if (all_fresh && load_directory(directory)) return true;
    return download_and_load(directory);
}

const UpstoxInstrumentInfo* UpstoxInstrumentMaster::find(const std::string& instrument_key) const {
    auto it = instruments_.find(instrument_key);
    return it == instruments_.end() ? nullptr : &it->second;
}

bool UpstoxInstrumentMaster::validate_quantity(const std::string& instrument_key, Quantity qty) const {
    if (qty <= 0) return false;
    const auto* info = find(instrument_key);
    if (!info) return true;
    const Quantity lot = std::max<Quantity>(1, info->lot_size);
    return qty % lot == 0;
}

PriceTicks UpstoxInstrumentMaster::round_price_to_tick(const std::string& instrument_key, PriceTicks price) const {
    if (price <= 0) return price;
    const auto* info = find(instrument_key);
    const PriceTicks tick = info ? std::max<PriceTicks>(1, info->tick_size) : kDefaultTickPaise;
    const PriceTicks half = tick / 2;
    return ((price + half) / tick) * tick;
}

std::vector<std::string> UpstoxInstrumentMaster::default_urls() {
    return {
        "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz",
        "https://assets.upstox.com/market-quote/instruments/exchange/BSE.json.gz",
        "https://assets.upstox.com/market-quote/instruments/exchange/complete.json.gz"
    };
}

std::string UpstoxInstrumentMaster::filename_for_url(const std::string& url) {
    const auto pos = url.find_last_of('/');
    return pos == std::string::npos ? url : url.substr(pos + 1);
}

std::optional<UpstoxInstrumentInfo> UpstoxInstrumentMaster::parse_csv_row(
    const std::vector<std::string>& headers,
    const std::vector<std::string>& row) {
    UpstoxInstrumentInfo info;
    info.instrument_key = get_field(headers, row, {"instrument_key", "instrument_key_v2", "instrument_token"});
    if (info.instrument_key.empty()) return std::nullopt;
    info.exchange = get_field(headers, row, {"exchange", "segment", "exchange_segment"});
    info.symbol = get_field(headers, row, {"tradingsymbol", "trading_symbol", "symbol", "name"});
    info.lot_size = parse_qty(get_field(headers, row, {"lot_size", "lotSize"}), 1);
    info.tick_size = rupees_to_paise(parse_double(get_field(headers, row, {"tick_size", "tickSize"}), 0.05));
    info.expiry = get_field(headers, row, {"expiry", "expiry_date"});
    info.strike = parse_double(get_field(headers, row, {"strike", "strike_price"}), 0.0);
    info.type = get_field(headers, row, {"instrument_type", "type", "option_type"});
    if (info.tick_size <= 0) info.tick_size = kDefaultTickPaise;
    if (info.lot_size <= 0) info.lot_size = 1;
    return info;
}

std::optional<UpstoxInstrumentInfo> UpstoxInstrumentMaster::parse_json_object(const nlohmann::json& row) {
    if (!row.is_object()) return std::nullopt;
    UpstoxInstrumentInfo info;
    info.instrument_key = json_string(row, {"instrument_key", "instrument_token"});
    if (info.instrument_key.empty()) return std::nullopt;
    info.exchange = json_string(row, {"segment", "exchange"});
    info.symbol = json_string(row, {"trading_symbol", "tradingsymbol", "symbol", "name"});
    info.lot_size = json_quantity(row, {"minimum_lot", "lot_size", "lotSize"}, 1);
    info.tick_size = json_tick_size_paise(row);
    info.expiry = json_string(row, {"expiry", "expiry_date"});
    if (row.contains("strike_price")) {
        try {
            if (row["strike_price"].is_number()) info.strike = row["strike_price"].get<double>();
            if (row["strike_price"].is_string()) info.strike = std::stod(row["strike_price"].get<std::string>());
        } catch (...) {
            info.strike = 0.0;
        }
    }
    info.type = json_string(row, {"instrument_type", "type", "option_type"});
    if (info.tick_size <= 0) info.tick_size = kDefaultTickPaise;
    if (info.lot_size <= 0) info.lot_size = 1;
    return info;
}

void UpstoxInstrumentMaster::insert(UpstoxInstrumentInfo info) {
    instruments_[info.instrument_key] = std::move(info);
}

bool UpstoxInstrumentMaster::stale_or_missing(const std::filesystem::path& path, std::chrono::hours max_age) {
    std::error_code ec;
    const auto stamp = std::filesystem::last_write_time(path, ec);
    if (ec) return true;
    const auto now = std::filesystem::file_time_type::clock::now();
    return now - stamp > max_age;
}

} // namespace hft::prod
