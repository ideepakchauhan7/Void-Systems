// ============================================================================
// File: core/engine/main.cpp
// Purpose: Production-hardened paper-trading entrypoint for VOID SYSTEMS.
//          Live exchange calls stay disabled unless explicit credentials and
//          risk controls are configured.
// ============================================================================

#include "apps/trading-core/engine/trading_system.h"
#include "apps/trading-core/startup/StartupValidator.hpp"
#include "research/backtesting/backtester/jsonl_replay_source.h"
#include "research/backtesting/paper_trading/upstox_paper_validation.h"
#include "markets/connectivity/feeds/upstox_live_feed.h"
#include "markets/connectivity/upstox/UpstoxAuth.hpp"

#include <cstdlib>
#include <exception>
#include <iostream>
#include <memory>
#include <string_view>

namespace {

struct CliOptions {
    std::filesystem::path config_path = "config.yaml";
    std::string mode;
    std::filesystem::path replay_path;
    size_t duration_sec = 0;
    int health_port = 0;
    std::string upstox_auth_code;
    std::filesystem::path upstox_validation_manifest;
    bool pre_live_check_only = false;
};

CliOptions parse_cli(int argc, char** argv) {
    CliOptions opts;
    for (int i = 1; i < argc; ++i) {
        const std::string_view arg(argv[i]);
        auto consume_value = [&](std::string_view flag) -> std::string_view {
            if (arg.size() > flag.size() + 1 && arg.substr(0, flag.size()) == flag && arg[flag.size()] == '=') {
                return arg.substr(flag.size() + 1);
            }
            if (arg == flag && i + 1 < argc) {
                return argv[++i];
            }
            return {};
        };

        if (auto value = consume_value("--config"); !value.empty()) {
            opts.config_path = std::string(value);
        } else if (auto value = consume_value("--mode"); !value.empty()) {
            opts.mode = std::string(value);
        } else if (auto value = consume_value("--replay"); !value.empty()) {
            opts.replay_path = std::string(value);
        } else if (auto value = consume_value("--duration-sec"); !value.empty()) {
            opts.duration_sec = static_cast<size_t>(std::stoull(std::string(value)));
        } else if (auto value = consume_value("--health-port"); !value.empty()) {
            opts.health_port = std::stoi(std::string(value));
        } else if (auto value = consume_value("--upstox-auth-code"); !value.empty()) {
            opts.upstox_auth_code = std::string(value);
        } else if (auto value = consume_value("--validate-upstox-paper-manifest"); !value.empty()) {
            opts.upstox_validation_manifest = std::string(value);
        } else if (arg == "--pre-live-check") {
            opts.pre_live_check_only = true;
        } else if (i == 1 && arg.size() > 0 && arg[0] != '-') {
            opts.config_path = std::string(arg);
        }
    }
    return opts;
}

} // namespace

bool is_valid_mode(std::string_view mode) {
    return mode == "dev" || mode == "paper" || mode == "live";
}

int main(int argc, char** argv) {
    try {
        const auto opts = parse_cli(argc, argv);

        const bool cli_mode_set = !opts.mode.empty();
        const char* event_mode_env = std::getenv("VOID_SYSTEMS_MODE");
        const bool event_mode_set = event_mode_env != nullptr && std::string_view(event_mode_env).size() > 0;
        const char* paper_env = std::getenv("PAPER_TRADE");

        hft::prod::ConfigReloader reloader(opts.config_path);
        auto cfg = reloader.current();
        hft::prod::apply_environment_overrides(cfg);
        cfg.config_path = opts.config_path;
        cfg.duration_sec = opts.duration_sec == 0 ? cfg.duration_sec : opts.duration_sec;
        cfg.health_port = opts.health_port == 0 ? cfg.health_port : opts.health_port;
        if (!opts.replay_path.empty()) cfg.replay_path = opts.replay_path;
        if (cli_mode_set) cfg.mode = opts.mode;

        if (!is_valid_mode(cfg.mode)) {
            std::cerr << "Invalid mode '" << cfg.mode << "'. Expected dev, paper, or live.\n";
            return 9;
        }

        if (cli_mode_set || event_mode_set) {
            cfg.paper_trade = cfg.mode != "live";
        } else if (paper_env != nullptr) {
            cfg.paper_trade = std::string_view(paper_env) != "false" && std::string_view(paper_env) != "0";
            cfg.mode = cfg.paper_trade ? "paper" : "live";
        } else {
            cfg.paper_trade = cfg.mode != "live";
        }
        if (const char* replay_env = std::getenv("REPLAY_PATH");
            replay_env != nullptr && std::string_view(replay_env).size() > 0) {
            cfg.replay_path = replay_env;
        }

        if (!opts.upstox_auth_code.empty()) {
            auto credentials = hft::prod::UpstoxAuth::credentials_from_environment();
            hft::prod::UpstoxAuth auth(credentials, cfg.upstox_token_file);
            auto token = auth.exchange_auth_code(opts.upstox_auth_code);
            std::cout << "Upstox token stored: expires_at_ms=" << token.expires_at_ms
                      << " file=" << cfg.upstox_token_file.string() << "\n";
            return 0;
        }

        if (!opts.upstox_validation_manifest.empty()) {
            hft::prod::UpstoxPaperValidationConfig validation_cfg;
            validation_cfg.required_sessions = cfg.paper_validation_required_sessions;
            validation_cfg.min_session_seconds = cfg.paper_validation_min_session_seconds;
            validation_cfg.max_feed_to_signal_us = cfg.paper_validation_feed_to_signal_us;
            validation_cfg.max_signal_to_order_us = cfg.paper_validation_signal_to_order_us;
            validation_cfg.max_kill_switch_us = cfg.paper_validation_kill_switch_us;
            validation_cfg.max_broker_ack_us = cfg.paper_validation_broker_ack_us;
            const auto sessions = hft::prod::load_upstox_paper_session_manifest(opts.upstox_validation_manifest);
            const auto report = hft::prod::validate_upstox_paper_sessions(sessions, validation_cfg);
            for (const auto& warning : report.warnings) std::cerr << "warning: " << warning << "\n";
            if (!report.passed) {
                std::cerr << "Upstox paper validation failed\n";
                for (const auto& failure : report.failures) std::cerr << "- " << failure << "\n";
                return 12;
            }
            std::cout << "Upstox paper validation passed sessions=" << sessions.size() << "\n";
            return 0;
        }

        if (!cfg.paper_trade || opts.pre_live_check_only) {
            if (!cfg.enable_live_execution || !cfg.execution_reports_enabled) {
                std::cerr << "Live execution is locked: enable_live_execution and execution_reports_enabled must both be true.\n";
                return 5;
            }
            hft::prod::StartupValidator validator(cfg);
            const auto report = validator.validate();
            if (!report.passed) {
                std::cerr << "Pre-live startup validation failed\n";
                for (const auto& failure : report.failures) std::cerr << "- " << failure << "\n";
                return 13;
            }
            if (opts.pre_live_check_only) {
                std::cout << "Pre-live startup validation passed\n";
                return 0;
            }
        }

        // TradingSystem holds several large-by-value subsystems (order books,
        // async logger, market data recorder), pushing sizeof() past 10MB.
        // Heap-allocate to avoid overflowing the default thread stack.
        auto system = std::make_unique<hft::prod::TradingSystem>(cfg);

        // MFT-071: Warm Standby boot sequence.
        // Transition: STARTUP -> RECONCILING -> STANDBY.
        // The engine starts in STARTUP (default). We transition through RECONCILING
        // to signal that startup validation and journal recovery are underway,
        // and land in STANDBY to block trading until promoted by the orchestrator.
        system->set_promotion_state(hft::prod::PromotionState::RECONCILING);
        system->set_promotion_state(hft::prod::PromotionState::STANDBY);

        hft::prod::Metrics metrics;
        if (!cfg.replay_path.empty()) {
            hft::prod::JsonlReplayMarketDataSource replay(cfg.replay_path);
            if (!replay.is_open()) {
                std::cerr << "Replay path could not be opened: " << cfg.replay_path.string() << "\n";
                return 7;
            }
            metrics = system->run_stream(replay);
            if (replay.malformed_lines() > 0) {
                std::cerr << "Replay contained malformed lines: " << replay.malformed_lines() << "\n";
                return 8;
            }
        } else if (cfg.use_live_feed) {
            if (hft::prod::resolve_upstox_access_token(cfg.config_path).empty()) {
                std::cerr << "use_live_feed=true but no Upstox access token is available to this process.\n";
                std::cerr << "Set UPSTOX_ACCESS_TOKEN in the process environment or local .env file.\n";
                return 3;
            }
            size_t delivered = 0;
            metrics = system->run_callback_stream(
                [&](const hft::prod::MarketDataSink& sink) {
                    const uint64_t max_runtime_ms = cfg.duration_sec == 0 ? 0 : cfg.duration_sec * 1000ULL;
                    // 25 ms idle poll: a kill or a stalled feed is acted on within ~25 ms
                    // even when no tick arrives (MFT-135).
                    // MFT-161: the engine's logger, so feed errors reach system.log, not only stderr.
                    delivered = hft::prod::run_upstox_feed(cfg, sink, system->feed_logger(), cfg.live_max_messages,
                                                           max_runtime_ms, 25);
                    return delivered;
                });
            if (delivered == 0) {
                std::cerr << "use_live_feed=true but no live L2 messages were streamed; refusing to fall back silently.\n";
                return 4;
            }
        } else {
            metrics = system->run_mock_session();
        }

        std::cout << "VOID SYSTEMS paper session complete\n";
        std::cout << "messages=" << metrics.messages
                  << " orders=" << metrics.orders
                  << " fills=" << metrics.fills
                  << " metrics=" << cfg.metrics_path.string();
        if (!cfg.replay_path.empty()) {
            std::cout << " replay=" << cfg.replay_path.string();
        }
        std::cout << "\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "trading_engine fatal: " << e.what() << "\n";
        return 1;
    }
}
