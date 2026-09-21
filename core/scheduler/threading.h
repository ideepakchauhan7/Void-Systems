// ============================================================================
// File: infrastructure/scheduler/threading.h
// Purpose: Thread-affinity and kernel busy-poll helpers for production-paper runtime wiring.
// ============================================================================

#ifndef EVENT_STREET_INFRASTRUCTURE_SCHEDULER_THREADING_H
#define EVENT_STREET_INFRASTRUCTURE_SCHEDULER_THREADING_H

#ifdef __linux__
#include <pthread.h>
#include <sys/socket.h>
#endif

namespace hft::prod {

inline bool pin_current_thread(int core_id) {
#ifdef __linux__
    if (core_id < 0) return false;
    cpu_set_t cpuset;
    CPU_ZERO(&cpuset);
    CPU_SET(core_id, &cpuset);
    return pthread_setaffinity_np(pthread_self(), sizeof(cpu_set_t), &cpuset) == 0;
#else
    (void)core_id;
    return false;
#endif
}

inline bool enable_busy_poll(int socket_fd, int micros) {
#ifdef SO_BUSY_POLL
    return setsockopt(socket_fd, SOL_SOCKET, SO_BUSY_POLL, &micros, sizeof(micros)) == 0;
#else
    (void)socket_fd;
    (void)micros;
    return false;
#endif
}

} // namespace hft::prod

#endif // EVENT_STREET_INFRASTRUCTURE_SCHEDULER_THREADING_H
