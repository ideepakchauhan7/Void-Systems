// ============================================================================
// File: core/engine/FastPath.hpp
// Purpose: Low-latency primitives for the tick-to-trade path.
// ============================================================================

#ifndef EVENT_STREET_CORE_ENGINE_FASTPATH_HPP
#define EVENT_STREET_CORE_ENGINE_FASTPATH_HPP

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <type_traits>
#include <utility>

#ifndef likely
#define likely(x) __builtin_expect(!!(x), 1)
#endif

#ifndef unlikely
#define unlikely(x) __builtin_expect(!!(x), 0)
#endif

namespace hft::prod::fast {

constexpr std::size_t kCacheLine = 64;
constexpr std::size_t kInvalidPoolIndex = static_cast<std::size_t>(-1);

template<typename T, std::size_t N>
class alignas(kCacheLine) SPSCQueue {
public:
    static_assert(N > 1, "SPSCQueue capacity must be greater than 1");
    static_assert((N & (N - 1)) == 0, "SPSCQueue capacity must be a power of two");

    [[gnu::always_inline]] inline bool push(const T& item) noexcept {
        const std::size_t head = producer_.head_cache;
        const std::size_t next = (head + 1) & (N - 1);
        if (unlikely(next == producer_.tail_cache)) {
            producer_.tail_cache = consumer_.tail.load(std::memory_order_acquire);
            if (unlikely(next == producer_.tail_cache)) return false;
        }
        buffer_[head] = item;
        producer_.head_cache = next;
        producer_.head.store(next, std::memory_order_release);
        return true;
    }

    [[gnu::always_inline]] inline bool push(T&& item) noexcept {
        const std::size_t head = producer_.head_cache;
        const std::size_t next = (head + 1) & (N - 1);
        if (unlikely(next == producer_.tail_cache)) {
            producer_.tail_cache = consumer_.tail.load(std::memory_order_acquire);
            if (unlikely(next == producer_.tail_cache)) return false;
        }
        buffer_[head] = std::move(item);
        producer_.head_cache = next;
        producer_.head.store(next, std::memory_order_release);
        return true;
    }

    [[gnu::always_inline]] inline bool pop(T& out) noexcept {
        const std::size_t tail = consumer_.tail_cache;
        if (unlikely(tail == consumer_.head_cache)) {
            consumer_.head_cache = producer_.head.load(std::memory_order_acquire);
            if (unlikely(tail == consumer_.head_cache)) return false;
        }
        out = std::move(buffer_[tail]);
        const std::size_t next = (tail + 1) & (N - 1);
        consumer_.tail_cache = next;
        consumer_.tail.store(next, std::memory_order_release);
        return true;
    }

    bool empty() const noexcept {
        return consumer_.tail.load(std::memory_order_acquire) == producer_.head.load(std::memory_order_acquire);
    }

    std::size_t approx_size() const noexcept {
        const std::size_t head = producer_.head.load(std::memory_order_acquire);
        const std::size_t tail = consumer_.tail.load(std::memory_order_acquire);
        return (head - tail) & (N - 1);
    }

private:
    struct alignas(kCacheLine) ProducerState {
        std::atomic<std::size_t> head{0};
        std::size_t head_cache{0};
        std::size_t tail_cache{0};
    };

    struct alignas(kCacheLine) ConsumerState {
        std::atomic<std::size_t> tail{0};
        std::size_t tail_cache{0};
        std::size_t head_cache{0};
    };

    ProducerState producer_{};
    ConsumerState consumer_{};
    alignas(kCacheLine) std::array<T, N> buffer_{};
};

template<typename T, std::size_t PoolSize>
class alignas(kCacheLine) MemoryPool {
public:
    static_assert(PoolSize > 0, "MemoryPool must contain at least one object");
    static_assert(std::is_default_constructible_v<T>, "MemoryPool objects must be default constructible");

    MemoryPool() noexcept {
        for (std::size_t i = 0; i < PoolSize - 1; ++i) next_[i].store(i + 1, std::memory_order_relaxed);
        next_[PoolSize - 1].store(kInvalidPoolIndex, std::memory_order_relaxed);
        free_head_.store(0, std::memory_order_release);
    }

    T* allocate() noexcept {
        std::size_t head = free_head_.load(std::memory_order_acquire);
        while (head != kInvalidPoolIndex) {
            const std::size_t next = next_[head].load(std::memory_order_relaxed);
            if (free_head_.compare_exchange_weak(head, next, std::memory_order_acq_rel, std::memory_order_acquire)) {
                return &objects_[head];
            }
        }
        exhausted_.fetch_add(1, std::memory_order_relaxed);
        return &objects_[reuse_cursor_.fetch_add(1, std::memory_order_relaxed) % PoolSize];
    }

    void deallocate(T* ptr) noexcept {
        if (ptr == nullptr) return;
        const auto base = reinterpret_cast<std::uintptr_t>(objects_.data());
        const auto raw = reinterpret_cast<std::uintptr_t>(ptr);
        if (raw < base || raw >= base + sizeof(T) * PoolSize) return;
        const std::size_t index = static_cast<std::size_t>((raw - base) / sizeof(T));
        std::size_t head = free_head_.load(std::memory_order_acquire);
        do {
            next_[index].store(head, std::memory_order_relaxed);
        } while (!free_head_.compare_exchange_weak(head, index, std::memory_order_acq_rel, std::memory_order_acquire));
    }

    std::uint64_t exhausted_count() const noexcept {
        return exhausted_.load(std::memory_order_relaxed);
    }

private:
    alignas(kCacheLine) std::array<T, PoolSize> objects_{};
    alignas(kCacheLine) std::array<std::atomic<std::size_t>, PoolSize> next_{};
    alignas(kCacheLine) std::atomic<std::size_t> free_head_{0};
    alignas(kCacheLine) std::atomic<std::size_t> reuse_cursor_{0};
    alignas(kCacheLine) std::atomic<std::uint64_t> exhausted_{0};
};

inline void prefetch_read(const void* ptr, int locality = 3) noexcept {
    __builtin_prefetch(ptr, 0, locality);
}

inline void prefetch_write(const void* ptr, int locality = 1) noexcept {
    __builtin_prefetch(ptr, 1, locality);
}

struct alignas(kCacheLine) InstrumentData {
    double bid = 0.0;
    double ask = 0.0;
    double last = 0.0;
    double vwap = 0.0;
    std::uint64_t volume = 0;
    std::uint64_t timestamp_ns = 0;
    std::uint32_t instrument_id = 0;
    std::uint32_t flags = 0;
};

static_assert(alignof(InstrumentData) == kCacheLine);

struct alignas(kCacheLine) FastSignal {
    std::uint64_t timestamp_ns = 0;
    std::uint32_t instrument_id = 0;
    double value = 0.0;
    double confidence = 0.0;
    std::uint32_t type = 0;
    std::uint32_t flags = 0;
};

} // namespace hft::prod::fast

#endif // EVENT_STREET_CORE_ENGINE_FASTPATH_HPP
