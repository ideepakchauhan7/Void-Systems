// ============================================================================
// File: simulation/backtester/jsonl_replay_source.h
// Purpose: Deterministic JSONL replay source for production-paper validation.
// ============================================================================

#ifndef HFT_PROD_REPLAY_H
#define HFT_PROD_REPLAY_H

#include "markets/connectivity/feeds/market_data_source.h"
#include "apps/trading-core/orderbook/l2_book.h"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <nlohmann/json.hpp>
#include <sstream>
#include <string>
#include <utility>

namespace hft::prod {

class JsonlReplayMarketDataSource final : public IMarketDataSource {
public:
    explicit JsonlReplayMarketDataSource(std::filesystem::path path)
        : path_(std::move(path)), input_(path_) {}

    bool is_open() const { return input_.is_open(); }
    const std::filesystem::path& path() const { return path_; }
    size_t malformed_lines() const { return malformed_lines_; }

    bool next(NormalizedMessage& out) override {
        std::string line;
        while (std::getline(input_, line)) {
            line_no_++;
            if (line.empty() || line[0] == '#') continue;
            if (parse_line(line, out)) return true;

            malformed_lines_++;
            out = NormalizedMessage(NormalizedMessage::Type::Malformed, {});
            out.seq = line_no_;
            return true;
        }
        return false;
    }

private:
    static bool parse_side(const nlohmann::json& value, Side& side) {
        if (!value.is_string()) return false;
        const std::string text = value.get<std::string>();
        if (text == "buy" || text == "BUY" || text == "bid" || text == "BID") {
            side = Side::Buy;
            return true;
        }
        if (text == "sell" || text == "SELL" || text == "ask" || text == "ASK") {
            side = Side::Sell;
            return true;
        }
        return false;
    }

    static bool parse_levels(const nlohmann::json& value, std::array<Level, kBookDepth>& out,
                             bool allow_single, size_t& depth) {
        if (!value.is_array() || value.empty() ||
            (value.size() < kBookDepth && !(allow_single && value.size() == 1))) return false;
        out = {};
        depth = std::min<size_t>(kBookDepth, value.size());
        for (size_t i = 0; i < depth; ++i) {
            const auto& row = value.at(i);
            if (!row.is_array() || row.size() != 2 || !row.at(0).is_number() || !row.at(1).is_number_integer()) {
                return false;
            }
            out[i] = {rupees_to_paise(row.at(0).get<double>()), row.at(1).get<Quantity>()};
        }
        return true;
    }

    bool parse_line(const std::string& line, NormalizedMessage& out) const {
        nlohmann::json j;
        try {
            j = nlohmann::json::parse(line);
        } catch (...) {
            return false;
        }
        if (!j.is_object() || !j.contains("type") || !j["type"].is_string()) return false;

        const std::string type = j["type"].get<std::string>();
        const std::string symbol = j.value("symbol", "");
        const bool has_recorded_timestamp = j.contains("ts_ns") && j["ts_ns"].is_number_integer();

        if (type == "heartbeat") {
            out = NormalizedMessage(NormalizedMessage::Type::Heartbeat, symbol);
            out.seq = j.value("seq", uint64_t{0});
            out.ts_ns = j.value("ts_ns", now_ns());
            return true;
        }
        if (type == "disconnect") {
            out = NormalizedMessage(NormalizedMessage::Type::Disconnect, symbol);
            out.seq = j.value("seq", uint64_t{0});
            out.ts_ns = j.value("ts_ns", now_ns());
            return true;
        }
        if (type == "malformed") {
            out = NormalizedMessage(NormalizedMessage::Type::Malformed, symbol);
            out.seq = j.value("seq", uint64_t{0});
            out.ts_ns = j.value("ts_ns", now_ns());
            return true;
        }
        if (symbol.empty() || !j.contains("seq")) return false;

        if (type == "snapshot") {
            NormalizedMessage msg(NormalizedMessage::Type::Snapshot, symbol);
            msg.seq = j.at("seq").get<uint64_t>();
            msg.ts_ns = j.value("ts_ns", now_ns());
            if (has_recorded_timestamp) msg.source_ts_ns = msg.ts_ns;
            size_t bid_depth = 0;
            size_t ask_depth = 0;
            const bool allow_single = is_index_instrument_key(symbol);
            if (!parse_levels(j.at("bids"), msg.bids, allow_single, bid_depth) ||
                !parse_levels(j.at("asks"), msg.asks, allow_single, ask_depth) ||
                bid_depth != ask_depth) return false;
            msg.book_depth = bid_depth;
            if (j.contains("ltp_paise") && j["ltp_paise"].is_number_integer()) {
                msg.ltp = j["ltp_paise"].get<PriceTicks>();
            } else if (j.contains("ltp") && j["ltp"].is_number()) {
                msg.ltp = rupees_to_paise(j["ltp"].get<double>());
            }
            if (j.contains("checksum")) {
                msg.checksum = j.at("checksum").get<uint32_t>();
            } else {
                L2OrderBook checksum_book(symbol);
                if (!checksum_book.apply_snapshot(msg.seq, msg.bids, msg.asks, 0, msg.ltp, msg.book_depth)) return false;
                msg.checksum = checksum_book.compute_checksum();
            }
            out = msg;
            return true;
        }

        if (type == "update") {
            NormalizedMessage msg(NormalizedMessage::Type::Update, symbol);
            msg.seq = j.at("seq").get<uint64_t>();
            msg.ts_ns = j.value("ts_ns", now_ns());
            if (has_recorded_timestamp) msg.source_ts_ns = msg.ts_ns;
            if (!parse_side(j.at("side"), msg.side)) return false;
            if (!j.contains("price") || !j.contains("qty")) return false;
            msg.price = rupees_to_paise(j.at("price").get<double>());
            msg.qty = j.at("qty").get<Quantity>();
            msg.checksum = j.value("checksum", uint32_t{0});
            out = msg;
            return true;
        }

        return false;
    }

    std::filesystem::path path_;
    std::ifstream input_;
    size_t line_no_ = 0;
    size_t malformed_lines_ = 0;
};

} // namespace hft::prod

#endif // HFT_PROD_REPLAY_H
