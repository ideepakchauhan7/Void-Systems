// ============================================================================
// File: core/startup/StartupValidator.cpp
// Purpose: Live-mode startup validation for connectivity, risk, capital, and host state.
// ============================================================================

#include "apps/trading-core/startup/StartupValidator.hpp"

#include "markets/connectivity/feeds/upstox_live_feed.h"
#include "markets/connectivity/gateway/UpstoxOrderGateway.hpp"
#include "markets/connectivity/upstox/UpstoxAuth.hpp"
#include "markets/connectivity/upstox/UpstoxHttpClient.hpp"
#include "apps/trading-core/orderbook/l2_book.h"
#include "research/data/reference_data/UpstoxInstrumentMaster.hpp"
#include "core/scheduler/threading.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <string_view>
#include <unordered_map>
#include <utility>

namespace hft::prod {
namespace {

constexpr uint64_t kDefaultMinDiskFreeBytes = 10ULL * 1024ULL * 1024ULL * 1024ULL;

// MFT-003: same +5:30 IST shift connectivity/session/session_manager.h's
// own ist_seconds_from_utc_epoch() already uses -- shifting a UTC epoch
// by this many seconds and then treating the result as if it were UTC
// itself gives IST wall-clock components with no timezone-database
// dependency.
constexpr int64_t kIstOffsetSeconds = 5 * 3600 + 30 * 60;

enum class InstrumentExpiryStatus { Valid, Absent, Expired };

// Mirrors ops/scripts/pre_market_readiness.py::_instrument_status()
// exactly: absent (missing from the master), expired (a non-empty expiry
// epoch-ms strictly before "today"), or valid (no expiry field at all --
// equities/indices never carry one -- or an unparsable one, treated as a
// data-quality issue elsewhere rather than a false failure here). "Today"
// there is datetime.now(IST).date(); the expiry is read as
// datetime.fromtimestamp(ms/1000, tz=utc).date(). Both reduce to an
// integer day-since-epoch here (floor(seconds/86400) on a positive
// epoch value IS floor division, no special-casing needed), which makes
// the comparison exactly equivalent to Python's date-object comparison
// without needing a real calendar/timezone library on this side.
InstrumentExpiryStatus instrument_expiry_status(const std::string& key,
                                                 const UpstoxInstrumentMaster& master,
                                                 int64_t today_ist_day) {
    const UpstoxInstrumentInfo* info = master.find(key);
    if (!info) return InstrumentExpiryStatus::Absent;
    if (info->expiry.empty()) return InstrumentExpiryStatus::Valid;
    try {
        const int64_t expiry_ms = std::stoll(info->expiry);
        const int64_t expiry_day_utc = (expiry_ms / 1000) / 86400;
        return expiry_day_utc < today_ist_day ? InstrumentExpiryStatus::Expired : InstrumentExpiryStatus::Valid;
    } catch (...) {
        return InstrumentExpiryStatus::Valid;
    }
}

std::array<Level, kBookDepth> validation_bids() {
    return {{{rupees_to_paise(100.00), 100},
             {rupees_to_paise(99.95), 90},
             {rupees_to_paise(99.90), 80},
             {rupees_to_paise(99.85), 70},
             {rupees_to_paise(99.80), 60}}};
}

std::array<Level, kBookDepth> validation_asks() {
    return {{{rupees_to_paise(100.10), 100},
             {rupees_to_paise(100.15), 90},
             {rupees_to_paise(100.20), 80},
             {rupees_to_paise(100.25), 70},
             {rupees_to_paise(100.30), 60}}};
}

bool parse_bool_text(std::string_view value) {
    return value == "1" || value == "true" || value == "TRUE" ||
           value == "yes" || value == "YES";
}

bool ntp_synchronized_by_host() {
    if (const char* override_value = std::getenv("VOID_SYSTEMS_NTP_SYNCED");
        override_value != nullptr && std::string_view(override_value).size() > 0) {
        return parse_bool_text(override_value);
    }
    std::ifstream in("/run/systemd/timesync/synchronized");
    if (!in.is_open()) return false;
    std::string value;
    in >> value;
    return value == "yes" || value == "1" || value == "true";
}

bool writable_file(const std::filesystem::path& path) {
    std::error_code ec;
    std::filesystem::create_directories(path.parent_path(), ec);
    std::ofstream out(path, std::ios::app);
    if (!out.is_open()) return false;
    out << "";
    return true;
}

bool contains_open_position_json(const nlohmann::json& value) {
    if (value.is_array()) {
        for (const auto& item : value) {
            if (contains_open_position_json(item)) return true;
        }
        return false;
    }
    if (!value.is_object()) return false;
    for (const char* key : {"quantity", "net_quantity", "net_qty", "day_buy_quantity", "day_sell_quantity"}) {
        if (!value.contains(key)) continue;
        try {
            if (value[key].is_number() && std::llround(value[key].get<double>()) != 0) return true;
            if (value[key].is_string() && std::stoll(value[key].get<std::string>()) != 0) return true;
        } catch (...) {
        }
    }
    for (const auto& [_, child] : value.items()) {
        if (contains_open_position_json(child)) return true;
    }
    return false;
}

std::vector<nlohmann::json> snapshot_rows(const nlohmann::json& snapshot, const char* label,
                                          StartupValidationReport& report) {
    if (snapshot.is_array()) return {snapshot.begin(), snapshot.end()};
    if (snapshot.is_object() && snapshot.contains("data") && snapshot["data"].is_array()) {
        return {snapshot["data"].begin(), snapshot["data"].end()};
    }
    report.fail(std::string("broker ") + label + " snapshot has no array data");
    return {};
}

std::string json_text(const nlohmann::json& object, std::initializer_list<const char*> keys) {
    for (const char* key : keys) {
        if (!object.contains(key)) continue;
        if (object[key].is_string()) return object[key].get<std::string>();
        if (object[key].is_number_integer()) return std::to_string(object[key].get<int64_t>());
    }
    return {};
}

Quantity json_quantity(const nlohmann::json& object, std::initializer_list<const char*> keys) {
    for (const char* key : keys) {
        if (!object.contains(key)) continue;
        try {
            if (object[key].is_number()) return object[key].get<Quantity>();
            if (object[key].is_string()) return std::stoll(object[key].get<std::string>());
        } catch (...) {
        }
    }
    return 0;
}

std::string upper(std::string value) {
    for (char& ch : value) ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
    return value;
}

bool broker_order_terminal(std::string status) {
    status = upper(std::move(status));
    return status == "COMPLETE" || status == "FILLED" || status == "CANCELLED" ||
           status == "REJECTED" || status == "CANCELED";
}

std::string sequence_from_tag(const std::string& tag) {
    const size_t separator = tag.rfind('_');
    if (separator == std::string::npos || separator + 1 >= tag.size()) return {};
    const std::string suffix = tag.substr(separator + 1);
    if (!std::all_of(suffix.begin(), suffix.end(), [](char ch) { return std::isdigit(static_cast<unsigned char>(ch)); })) {
        return {};
    }
    return "seq:" + suffix;
}

struct BrokerOrderProjection {
    std::string symbol;
    std::string side;
    Quantity qty = 0;
    Quantity filled_qty = 0;
};

std::unordered_map<std::string, BrokerOrderProjection> broker_open_orders(
    const std::vector<nlohmann::json>& rows, StartupValidationReport& report) {
    std::unordered_map<std::string, BrokerOrderProjection> result;
    for (const auto& row : rows) {
        if (!row.is_object()) {
            report.fail("broker open-order snapshot contains a non-object row");
            continue;
        }
        if (broker_order_terminal(json_text(row, {"status", "order_status"}))) continue;
        std::string key;
        const std::string client_id = json_text(row, {"client_order_id", "client_orderid"});
        if (!client_id.empty()) key = "client:" + client_id;
        if (key.empty()) key = sequence_from_tag(json_text(row, {"tag"}));
        if (key.empty()) {
            report.fail("broker open order has no client_order_id or journal sequence tag");
            continue;
        }
        BrokerOrderProjection projection;
        projection.symbol = json_text(row, {"instrument_token", "symbol", "trading_symbol"});
        projection.side = upper(json_text(row, {"transaction_type", "side"}));
        projection.qty = json_quantity(row, {"quantity", "qty", "order_quantity"});
        projection.filled_qty = json_quantity(row, {"filled_quantity", "filled_qty", "filled"});
        result[key] = std::move(projection);
    }
    return result;
}

std::unordered_map<std::string, Quantity> broker_positions(
    const std::vector<nlohmann::json>& rows, StartupValidationReport& report) {
    std::unordered_map<std::string, Quantity> result;
    for (const auto& row : rows) {
        if (!row.is_object()) {
            report.fail("broker position snapshot contains a non-object row");
            continue;
        }
        const std::string symbol = json_text(row, {"instrument_token", "symbol", "trading_symbol"});
        if (symbol.empty()) {
            report.fail("broker position snapshot contains a row without an instrument identity");
            continue;
        }
        Quantity qty = json_quantity(row, {"quantity", "net_quantity", "net_qty"});
        if (qty == 0 && (row.contains("day_buy_quantity") || row.contains("day_sell_quantity"))) {
            qty = json_quantity(row, {"day_buy_quantity"}) - json_quantity(row, {"day_sell_quantity"});
        }
        if (qty != 0) result[symbol] += qty;
    }
    return result;
}

bool kill_switch_dry_run(const ProdConfig& original_cfg) {
    ProdConfig cfg = original_cfg;
    cfg.mode = "paper";
    cfg.paper_trade = true;
    cfg.use_live_feed = false;
    cfg.enforce_india_market_hours = false;
    cfg.max_single_order_qty = std::max<Quantity>(cfg.max_single_order_qty, 1000);
    cfg.max_position_qty = std::max<Quantity>(cfg.max_position_qty, 1000);
    cfg.max_open_orders = std::max<size_t>(cfg.max_open_orders, 32);
    cfg.max_order_value_paise = std::max<NotionalPaise>(cfg.max_order_value_paise, rupees_to_paise(100000.0));
    cfg.max_gross_exposure_paise = std::max<NotionalPaise>(cfg.max_gross_exposure_paise, rupees_to_paise(1000000.0));

    auto oms = std::make_unique<OrderManager>();
    auto pnl = std::make_unique<PositionPnL>();
    auto risk = std::make_unique<RiskGate>(cfg);
    auto gateway = std::make_unique<PaperExecutionGateway>(*oms, *pnl, *risk, nullptr, 1.0, 1000, 1000);
    auto books = std::make_unique<FixedL2BookStore>();

    NormalizedMessage snapshot;
    snapshot.type = NormalizedMessage::Type::Snapshot;
    snapshot.symbol = cfg.symbol.empty() ? "NSE_EQ|VALIDATION" : cfg.symbol;
    snapshot.fixed_symbol.assign(snapshot.symbol);
    snapshot.seq = 1;
    snapshot.bids = validation_bids();
    snapshot.asks = validation_asks();
    L2OrderBook checksum(snapshot.symbol);
    if (!checksum.apply_snapshot(snapshot.seq, snapshot.bids, snapshot.asks, 0)) return false;
    snapshot.checksum = checksum.compute_checksum();
    if (!books->apply(snapshot)) return false;
    const auto* book = books->find(snapshot.symbol);
    if (!book) return false;

    OrderIntent resting(snapshot.symbol, Side::Buy, OrderType::Limit, 10, book->best_bid().price, "startup_dry_run");
    const OrderId id = oms->submit(resting);
    if (id == 0 || !oms->acknowledge(id, "DRY-RUN")) return false;
    pnl->apply_fill({1, snapshot.symbol, Side::Buy, 10, rupees_to_paise(100.00), now_ns()});

    const int64_t start = now_ns();
    risk->trigger_kill_switch("startup validator dry run");
    gateway->cancel_all();
    gateway->flatten_all(*books);
    const uint64_t elapsed_us = static_cast<uint64_t>((now_ns() - start) / 1000);
    return elapsed_us <= cfg.paper_validation_kill_switch_us &&
           oms->open_order_count() == 0 &&
           pnl->net_qty(snapshot.symbol) == 0;
}

} // namespace

StartupValidator::StartupValidator(ProdConfig cfg) : cfg_(std::move(cfg)) {}

void StartupValidator::validate_instrument_expiry(StartupValidationReport& report,
                                                   const std::vector<std::string>& instrument_keys,
                                                   const UpstoxInstrumentMaster& master) {
    const int64_t today_ist_day = (static_cast<int64_t>(std::time(nullptr)) + kIstOffsetSeconds) / 86400;
    std::vector<std::string> absent_keys;
    std::vector<std::string> expired_keys;
    for (const auto& key : instrument_keys) {
        switch (instrument_expiry_status(key, master, today_ist_day)) {
            case InstrumentExpiryStatus::Absent: absent_keys.push_back(key); break;
            case InstrumentExpiryStatus::Expired: expired_keys.push_back(key); break;
            case InstrumentExpiryStatus::Valid: break;
        }
    }
    if (absent_keys.empty() && expired_keys.empty()) return;
    std::ostringstream detail;
    detail << "instrument_keys contains " << absent_keys.size() << " absent and " << expired_keys.size()
           << " expired key(s) against the loaded instrument master";
    report.fail(detail.str());
}

void StartupValidator::reconcile_journal_with_broker(StartupValidationReport& report,
                                                       const std::filesystem::path& journal_path,
                                                       const nlohmann::json& broker_positions_snapshot,
                                                       const nlohmann::json& broker_orders_snapshot) {
    const JournalReplayState journal = replay_write_ahead_journal(journal_path);
    if (!journal.valid) {
        report.fail("MFT-063 journal replay failed: " + journal.error);
        return;
    }

    const auto position_rows = snapshot_rows(broker_positions_snapshot, "position", report);
    const auto order_rows = snapshot_rows(broker_orders_snapshot, "open-order", report);
    const auto broker_position_state = broker_positions(position_rows, report);
    const auto broker_order_state = broker_open_orders(order_rows, report);

    std::unordered_map<std::string, Quantity> journal_position_state;
    for (const auto& [symbol, qty] : journal.positions) {
        if (qty != 0) journal_position_state[symbol] = qty;
    }

    if (journal_position_state != broker_position_state) {
        report.fail("MFT-064 position mismatch between journal replay and broker snapshot");
    }

    std::unordered_map<std::string, JournalOrderProjection> journal_order_state;
    for (const auto& [id, order] : journal.orders) {
        const std::string status = upper(order.status);
        if (status == "FILLED" || status == "CANCELLED" || status == "REJECTED") continue;
        const std::string key = order.persisted_sequence > 0
            ? "seq:" + std::to_string(order.persisted_sequence)
            : "client:" + std::to_string(id);
        journal_order_state[key] = order;
    }

    if (journal_order_state.size() != broker_order_state.size()) {
        report.fail("MFT-064 open-order count mismatch between journal replay and broker snapshot");
    }
    for (const auto& [key, broker_order] : broker_order_state) {
        const JournalOrderProjection* journal_order = nullptr;
        if (const auto it = journal_order_state.find(key); it != journal_order_state.end()) {
            journal_order = &it->second;
        } else if (key.rfind("client:", 0) == 0) {
            try {
                const OrderId id = static_cast<OrderId>(std::stoull(key.substr(7)));
                if (const auto it = journal.orders.find(id); it != journal.orders.end()) {
                    journal_order = &it->second;
                }
            } catch (...) {
            }
        }
        if (!journal_order) {
            report.fail("MFT-064 broker open order has no matching journal order: " + key);
            continue;
        }
        if (journal_order->symbol != broker_order.symbol ||
            upper(journal_order->side) != broker_order.side ||
            journal_order->qty != broker_order.qty ||
            journal_order->filled_qty != broker_order.filled_qty) {
            report.fail("MFT-064 open-order field mismatch for " + key);
        }
    }

    if (journal.empty() && (!broker_position_state.empty() || !broker_order_state.empty())) {
        report.fail("MFT-064 empty journal cannot verify non-empty broker state");
    }
}

StartupValidationReport StartupValidator::validate(const StartupValidationOptions& options) const {
    StartupValidationReport report;
    std::string access_token;
    validate_connectivity(report, options, access_token);
    validate_risk(report);
    validate_capital(report, options, access_token);
    validate_system(report, options);
    report.passed = report.failures.empty();
    return report;
}

void StartupValidator::validate_connectivity(StartupValidationReport& report,
                                             const StartupValidationOptions& options,
                                             std::string& access_token) const {
    if (!options.run_connectivity_checks && !options.run_capital_checks) return;
    auto credentials = UpstoxAuth::credentials_from_environment();
    UpstoxAuth auth(credentials, cfg_.upstox_token_file);
    UpstoxToken token;
    std::string token_error;
    bool token_ok = false;
    try {
        token_ok = auth.ensure_valid_token(token, token_error);
    } catch (const std::exception& e) {
        token_error = e.what();
    }
    if (!token_ok) {
        report.fail("Upstox OAuth token invalid or expiring within 30 minutes: " + token_error);
        return;
    }
    access_token = token.access_token;
    if (!options.run_connectivity_checks) return;

    if (access_token.empty()) {
        report.fail("Upstox access token resolved empty after auth validation");
        return;
    }

    if (cfg_.startup_require_profile_ping) {
        UpstoxHttpClient account(cfg_.upstox_account_base_url);
        const auto response = account.get("/v2/user/profile", access_token);
        if (!response.ok()) {
            report.fail("Upstox REST profile ping failed: HTTP " + std::to_string(response.status));
        }
    }

    UpstoxInstrumentMaster master;
    if (!master.load_or_download(cfg_.upstox_instrument_cache_dir, std::chrono::hours(24))) {
        report.fail("Upstox instrument master missing or stale");
    } else {
        // MFT-003: the load succeeding only proves the master itself is
        // present and fresh -- it says nothing about whether the specific
        // keys this session is configured to trade are actually IN it, or
        // have since expired. See docs/mft_readiness/
        // core_edit_authorizations/mft-003.md.
        validate_instrument_expiry(report, cfg_.instrument_keys, master);
    }

    if (cfg_.startup_require_websocket_tick) {
        ProdConfig feed_cfg = cfg_;
        feed_cfg.use_live_feed = true;
        feed_cfg.live_max_messages = 1;
        size_t delivered = 0;
        try {
            delivered = run_upstox_feed(feed_cfg, [](const NormalizedMessage&) { return true; }, nullptr, 1);
        } catch (const std::exception& e) {
            report.fail(std::string("Upstox WebSocket tick check failed: ") + e.what());
        }
        if (delivered == 0) report.fail("Upstox WebSocket tick check delivered zero messages");
    }
}

void StartupValidator::validate_risk(StartupValidationReport& report) const {
    if (cfg_.max_single_order_qty <= 0) report.fail("max_single_order_qty is not loaded");
    if (cfg_.max_position_qty <= 0) report.fail("max_position_qty is not loaded");
    if (cfg_.max_single_order_qty > cfg_.max_position_qty) {
        report.fail("max_single_order_qty exceeds max_position_qty");
    }
    if (cfg_.max_order_value_paise <= 0) report.fail("max_order_value is not loaded");
    if (cfg_.max_gross_exposure_paise <= 0) report.fail("max_gross_exposure is not loaded");
    if (cfg_.daily_loss_limit_paise <= 0) report.fail("daily_loss_limit is not loaded");
    if (cfg_.price_sanity_bps <= 0) report.fail("price_sanity_bps is not active");
    if (!cfg_.previous_day_pnl_reconciled) report.fail("previous day PnL reconciliation flag is not set");
    if (!kill_switch_dry_run(cfg_)) report.fail("kill switch dry run failed or exceeded latency threshold");
}

void StartupValidator::validate_capital(StartupValidationReport& report,
                                        const StartupValidationOptions& options,
                                        const std::string& access_token) const {
    if (!options.run_capital_checks) return;
    if (access_token.empty()) {
        report.fail("capital checks skipped because Upstox token is unavailable");
        return;
    }

    auto oms = std::make_unique<OrderManager>();
    auto pnl = std::make_unique<PositionPnL>();
    auto risk = std::make_unique<RiskGate>(cfg_);
    UpstoxOrderGatewayOptions gateway_options;
    gateway_options.access_token = access_token;
    gateway_options.order_base_url = cfg_.upstox_order_base_url;
    gateway_options.account_base_url = cfg_.upstox_account_base_url;
    gateway_options.sandbox = cfg_.upstox_sandbox;
    gateway_options.product = cfg_.upstox_product;
    gateway_options.is_amo = cfg_.upstox_is_amo;
    gateway_options.required_margin_multiplier = cfg_.upstox_required_margin_multiplier;
    gateway_options.minimum_available_margin_paise = cfg_.upstox_min_available_margin_paise;
    gateway_options.pre_resolve_dns = cfg_.pre_resolve_dns;
    gateway_options.dns_cache_timeout_sec = cfg_.dns_cache_ttl_sec;
    UpstoxOrderGateway gateway(*oms, *pnl, *risk, nullptr, std::move(gateway_options), nullptr);

    try {
        const NotionalPaise available = gateway.fetch_available_margin_paise();
        if (available <= 0) report.fail("available margin could not be fetched");
        if (available < cfg_.upstox_min_available_margin_paise) {
            report.fail("available margin below configured minimum threshold");
        }
    } catch (const std::exception& e) {
        report.fail(std::string("available margin check failed: ") + e.what());
    }

    nlohmann::json positions;
    nlohmann::json open_orders;
    if (!gateway.sync_positions_checked(positions)) {
        report.fail("position reconciliation check failed: broker position snapshot unavailable");
    } else if (!gateway.sync_open_orders_checked(open_orders)) {
        report.fail("open-order reconciliation check failed: broker open-order snapshot unavailable");
    } else {
        reconcile_journal_with_broker(report, cfg_.order_fill_journal_path, positions, open_orders);
        std::string reason;
        if (!live_start_positions_allowed(cfg_.allow_live_start_with_open_positions, positions,
                                          cfg_.order_fill_journal_path, &reason)) {
            report.fail(reason);
        }
    }
}

bool StartupValidator::live_start_positions_allowed(bool allow_live_start_with_open_positions,
                                                     const nlohmann::json& broker_positions,
                                                     const std::filesystem::path& journal_path,
                                                     std::string* reason) {
    if (!contains_open_position_json(broker_positions) || allow_live_start_with_open_positions) return true;
    const JournalReplayState journal = replay_write_ahead_journal(journal_path);
    bool any_open = false;
    bool all_delivery = journal.valid;
    for (const auto& [symbol, qty] : journal.positions) {
        if (qty == 0) continue;
        any_open = true;
        const auto it = journal.position_states.find(symbol);
        if (it == journal.position_states.end() || !is_delivery(it->second.product)) all_delivery = false;
    }
    if (any_open && all_delivery) return true;
    if (reason) {
        *reason = any_open
            ? "broker reports open positions, the journal holds a non-delivery position, and "
              "allow_live_start_with_open_positions=false"
            : "broker reports open positions and allow_live_start_with_open_positions=false";
    }
    return false;
}

void StartupValidator::validate_system(StartupValidationReport& report,
                                       const StartupValidationOptions& options) const {
    if (!options.run_system_checks) return;

    const std::array<std::filesystem::path, 5> logs = {
        cfg_.log_dir / "system.log",
        cfg_.log_dir / "trades.log",
        cfg_.log_dir / "risk.log",
        cfg_.log_dir / "errors.log",
        cfg_.log_dir / "latency.log"
    };
    for (const auto& path : logs) {
        if (!writable_file(path)) report.fail("log file is not writable: " + path.string());
    }

    std::error_code ec;
    const auto space = std::filesystem::space(cfg_.log_dir.empty() ? "." : cfg_.log_dir, ec);
    const uint64_t required = cfg_.startup_min_disk_free_bytes == 0
        ? kDefaultMinDiskFreeBytes
        : cfg_.startup_min_disk_free_bytes;
    if (ec || space.available < required) report.fail("disk space below live minimum threshold");

    if (cfg_.startup_require_ntp_sync && !ntp_synchronized_by_host()) {
        report.fail("system clock is not confirmed NTP synchronized");
    }

    if (cfg_.startup_require_cpu_pinning) {
        if (cfg_.cpu_core < 0) {
            report.fail("cpu_core must be configured for live startup");
        } else if (options.mutate_cpu_affinity && !pin_current_thread(cfg_.cpu_core)) {
            report.fail("CPU pinning failed for configured trading core");
        }
    }
}

} // namespace hft::prod
