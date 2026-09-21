// ============================================================================
// File: core/engine/MemoryLayout.hpp
// Purpose: Cache-friendly memory layouts and shared-memory state definitions.
// ============================================================================

#ifndef EVENT_STREET_CORE_ENGINE_MEMORYLAYOUT_HPP
#define EVENT_STREET_CORE_ENGINE_MEMORYLAYOUT_HPP

#include <array>
#include <cstdint>

namespace hft::prod {

constexpr std::size_t kMaxFastInstruments = 1000;
constexpr std::size_t kSharedPositionSlots = 100;

struct alignas(64) InstrumentArrays {
    alignas(64) std::array<double, kMaxFastInstruments> bids{};
    alignas(64) std::array<double, kMaxFastInstruments> asks{};
    alignas(64) std::array<double, kMaxFastInstruments> lasts{};
    alignas(64) std::array<double, kMaxFastInstruments> vwaps{};
    alignas(64) std::array<std::uint64_t, kMaxFastInstruments> volumes{};
    alignas(64) std::array<std::uint64_t, kMaxFastInstruments> timestamps{};
};

struct alignas(64) SharedState {
    alignas(64) double positions[kSharedPositionSlots]{};
    alignas(64) double pnl_realtime = 0.0;
    alignas(64) double vix_level = 0.0;
    alignas(64) std::uint64_t last_tick_ns = 0;
    alignas(64) bool kill_switch_active = false;
    alignas(64) char regime[32]{};
};

static_assert(alignof(InstrumentArrays) == 64);
static_assert(alignof(SharedState) == 64);

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ENGINE_MEMORYLAYOUT_HPP
