// ============================================================================
// File: simulation/backtester/csv_tick_replay_source.h
// Purpose: CSV and binary tick replay sources for backtesting through live-path interfaces.
// ============================================================================

#ifndef EVENT_STREET_SIMULATION_BACKTESTER_CSV_TICK_REPLAY_SOURCE_H
#define EVENT_STREET_SIMULATION_BACKTESTER_CSV_TICK_REPLAY_SOURCE_H

#include "markets/connectivity/feeds/market_data_source.h"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

namespace hft::prod {

class CsvTickReplaySource final : public IMarketDataSource {
public:
    explicit CsvTickReplaySource(std::filesystem::path path) : path_(std::move(path)), input_(path_) {
        std::string header;
        if (std::getline(input_, header)) headers_ = split(header);
    }

    bool is_open() const { return input_.is_open(); }
    size_t malformed_lines() const { return malformed_lines_; }

    bool next(NormalizedMessage& out) override {
        std::string line;
        while (std::getline(input_, line)) {
            ++line_no_;
            if (line.empty() || line[0] == '#') continue;
            if (parse_line(line, out)) return true;
            ++malformed_lines_;
            out = NormalizedMessage(NormalizedMessage::Type::Malformed, {});
            out.seq = line_no_;
            return true;
        }
        return false;
    }

private:
    static std::vector<std::string> split(const std::string& line) {
        std::vector<std::string> out;
        std::string field;
        std::stringstream ss(line);
        while (std::getline(ss, field, ',')) out.push_back(field);
        return out;
    }

    std::string field(const std::vector<std::string>& row, const std::string& name) const {
        for (size_t i = 0; i < headers_.size() && i < row.size(); ++i) {
            if (headers_[i] == name) return row[i];
        }
        return {};
    }

    bool parse_line(const std::string& line, NormalizedMessage& out) {
        const auto row = split(line);
        const std::string symbol = field(row, "symbol");
        if (symbol.empty()) return false;
        const double bid = to_double(field(row, "bid"));
        const double ask = to_double(field(row, "ask"));
        const Quantity bid_qty = to_qty(field(row, "bid_qty"), 1);
        const Quantity ask_qty = to_qty(field(row, "ask_qty"), 1);
        if (bid <= 0.0 || ask <= bid || bid_qty <= 0 || ask_qty <= 0) return false;

        NormalizedMessage msg(NormalizedMessage::Type::Snapshot, symbol);
        msg.ts_ns = to_i64(field(row, "ts_ns"), now_ns());
        msg.seq = ++sequence_by_symbol_[symbol];
        msg.ltp = rupees_to_paise(to_double(field(row, "ltp"), (bid + ask) * 0.5));
        const PriceTicks bid_paise = rupees_to_paise(bid);
        const PriceTicks ask_paise = rupees_to_paise(ask);
        for (size_t i = 0; i < kBookDepth; ++i) {
            msg.bids[i] = {bid_paise - static_cast<PriceTicks>(i) * kDefaultTickPaise,
                           std::max<Quantity>(1, bid_qty - static_cast<Quantity>(i))};
            msg.asks[i] = {ask_paise + static_cast<PriceTicks>(i) * kDefaultTickPaise,
                           std::max<Quantity>(1, ask_qty - static_cast<Quantity>(i))};
        }
        L2OrderBook checksum(symbol);
        if (!checksum.apply_snapshot(msg.seq, msg.bids, msg.asks, 0, msg.ltp)) return false;
        msg.checksum = checksum.compute_checksum();
        out = msg;
        return true;
    }

    static double to_double(const std::string& value, double fallback = 0.0) {
        try {
            return value.empty() ? fallback : std::stod(value);
        } catch (...) {
            return fallback;
        }
    }

    static int64_t to_i64(const std::string& value, int64_t fallback) {
        try {
            return value.empty() ? fallback : std::stoll(value);
        } catch (...) {
            return fallback;
        }
    }

    static Quantity to_qty(const std::string& value, Quantity fallback) {
        try {
            return value.empty() ? fallback : static_cast<Quantity>(std::stoll(value));
        } catch (...) {
            return fallback;
        }
    }

    std::filesystem::path path_;
    std::ifstream input_;
    std::vector<std::string> headers_;
    std::unordered_map<std::string, uint64_t> sequence_by_symbol_;
    size_t line_no_ = 0;
    size_t malformed_lines_ = 0;
};

struct BinaryTickRecord {
    int64_t ts_ns = 0;
    char symbol[kSymbolStorage]{};
    double bid = 0.0;
    double ask = 0.0;
    uint64_t bid_qty = 0;
    uint64_t ask_qty = 0;
    double ltp = 0.0;
};

class BinaryTickReplaySource final : public IMarketDataSource {
public:
    explicit BinaryTickReplaySource(std::filesystem::path path) : input_(std::move(path), std::ios::binary) {}
    bool is_open() const { return input_.is_open(); }

    bool next(NormalizedMessage& out) override {
        BinaryTickRecord rec;
        if (!input_.read(reinterpret_cast<char*>(&rec), sizeof(rec))) return false;
        const std::string symbol(rec.symbol);
        if (symbol.empty() || rec.bid <= 0.0 || rec.ask <= rec.bid) {
            out = NormalizedMessage(NormalizedMessage::Type::Malformed, symbol);
            return true;
        }
        NormalizedMessage msg(NormalizedMessage::Type::Snapshot, symbol);
        msg.ts_ns = rec.ts_ns > 0 ? rec.ts_ns : now_ns();
        msg.seq = ++sequence_by_symbol_[symbol];
        msg.ltp = rupees_to_paise(rec.ltp > 0.0 ? rec.ltp : (rec.bid + rec.ask) * 0.5);
        const PriceTicks bid = rupees_to_paise(rec.bid);
        const PriceTicks ask = rupees_to_paise(rec.ask);
        for (size_t i = 0; i < kBookDepth; ++i) {
            msg.bids[i] = {bid - static_cast<PriceTicks>(i) * kDefaultTickPaise,
                           std::max<Quantity>(1, static_cast<Quantity>(rec.bid_qty) - static_cast<Quantity>(i))};
            msg.asks[i] = {ask + static_cast<PriceTicks>(i) * kDefaultTickPaise,
                           std::max<Quantity>(1, static_cast<Quantity>(rec.ask_qty) - static_cast<Quantity>(i))};
        }
        L2OrderBook checksum(symbol);
        if (!checksum.apply_snapshot(msg.seq, msg.bids, msg.asks, 0, msg.ltp)) return false;
        msg.checksum = checksum.compute_checksum();
        out = msg;
        return true;
    }

private:
    std::ifstream input_;
    std::unordered_map<std::string, uint64_t> sequence_by_symbol_;
};

} // namespace hft::prod

#endif // EVENT_STREET_SIMULATION_BACKTESTER_CSV_TICK_REPLAY_SOURCE_H
