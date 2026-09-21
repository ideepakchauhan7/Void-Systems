// ============================================================================
// File: core/engine/ProcessTuning.hpp
// Purpose: Runtime process tuning hooks for memory locking and RT scheduling.
// ============================================================================

#ifndef EVENT_STREET_CORE_ENGINE_PROCESSTUNING_HPP
#define EVENT_STREET_CORE_ENGINE_PROCESSTUNING_HPP

#include <cstddef>
#include <pthread.h>
#include <sched.h>

#if defined(__linux__)
#include <sys/mman.h>
#endif

namespace hft::prod {

class ProcessTuning {
public:
    static bool lock_memory_and_prefault(std::size_t bytes = 8 * 1024 * 1024) noexcept {
        bool ok = true;
#if defined(__linux__)
        ok = (::mlockall(MCL_CURRENT | MCL_FUTURE) == 0);
#endif
        prefault_stack(bytes);
        return ok;
    }

    static bool set_current_thread_realtime(int priority) noexcept {
        sched_param sp{};
        sp.sched_priority = priority < 1 ? 1 : (priority > 99 ? 99 : priority);
        return pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) == 0;
    }

    static void prefault_stack(std::size_t bytes) noexcept {
        constexpr std::size_t page = 4096;
        bytes = bytes > 64 * 1024 ? 64 * 1024 : bytes;
        volatile char* buffer = static_cast<volatile char*>(__builtin_alloca(bytes));
        for (std::size_t i = 0; i < bytes; i += page) {
            buffer[i] = static_cast<char>(i);
        }
    }
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ENGINE_PROCESSTUNING_HPP
