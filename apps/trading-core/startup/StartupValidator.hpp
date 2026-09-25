// ============================================================================
// File: core/startup/StartupValidator.hpp
// Purpose: Hard pre-live startup validation for VOID SYSTEMS.
// ============================================================================

#ifndef EVENT_STREET_CORE_STARTUP_STARTUP_VALIDATOR_HPP
#define EVENT_STREET_CORE_STARTUP_STARTUP_VALIDATOR_HPP

#include "core/config/config.h"

#include <filesystem>
#include <nlohmann/json.hpp>
#include <string>
#include <utility>
#include <vector>

namespace hft::prod {

// Forward-declared rather than #included: only a const reference is
// needed here, and the full definition (data/reference_data/
// UpstoxInstrumentMaster.hpp) is only actually used in the .cpp.
class UpstoxInstrumentMaster;

struct StartupValidationOptions {
    bool run_connectivity_checks = true;
    bool run_capital_checks = true;
    bool run_system_checks = true;
    bool mutate_cpu_affinity = true;
};

struct StartupValidationReport {
    bool passed = true;
    std::vector<std::string> failures;

    void fail(std::string reason) {
        passed = false;
        failures.push_back(std::move(reason));
    }
};

class StartupValidator {
public:
    explicit StartupValidator(ProdConfig cfg);

    StartupValidationReport validate(const StartupValidationOptions& options = {}) const;

    // MFT-003: mirrors ops/scripts/pre_market_readiness.py's
    // _instrument_status()/check_instrument_expiry() exactly -- absent
    // (missing from the master) and expired (a non-empty expiry epoch-ms
    // before "today" in IST) both fail; no expiry field at all (equities/
    // indices) or an unparsable one are always valid. Public and static,
    // taking every input as a parameter, specifically so it can be
    // exercised in a unit test without needing a live Upstox token --
    // the rest of validate_connectivity() requires one before it ever
    // reaches the instrument master. See
    // docs/mft_readiness/core_edit_authorizations/mft-003.md.
    static void validate_instrument_expiry(StartupValidationReport& report,
                                           const std::vector<std::string>& instrument_keys,
                                           const UpstoxInstrumentMaster& master);

    // MFT-064: replay the MFT-063 journal and compare its open-order and
    // position projection with read-only broker snapshots. A missing,
    // malformed, or mismatched snapshot fails closed.
    static void reconcile_journal_with_broker(StartupValidationReport& report,
                                               const std::filesystem::path& journal_path,
                                               const nlohmann::json& broker_positions,
                                               const nlohmann::json& broker_orders);

    // MFT-040 + MFT-152 step 3a: may a live session start while the broker
    // reports open positions? Yes if allow_live_start_with_open_positions, or
    // if every open position in the journal is a delivery holding -- together
    // with MFT-064's exact journal/broker match, that admits a start only when
    // every broker position is a journaled delivery holding. Any intraday
    // leftover still refuses. Static so it can be tested without a broker.
    static bool live_start_positions_allowed(bool allow_live_start_with_open_positions,
                                             const nlohmann::json& broker_positions,
                                             const std::filesystem::path& journal_path,
                                             std::string* reason = nullptr);

private:
    void validate_connectivity(StartupValidationReport& report,
                               const StartupValidationOptions& options,
                               std::string& access_token) const;
    void validate_risk(StartupValidationReport& report) const;
    void validate_capital(StartupValidationReport& report,
                          const StartupValidationOptions& options,
                          const std::string& access_token) const;
    void validate_system(StartupValidationReport& report,
                         const StartupValidationOptions& options) const;

    ProdConfig cfg_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_STARTUP_STARTUP_VALIDATOR_HPP
