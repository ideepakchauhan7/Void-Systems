// ============================================================================
// File: connectivity/session/reconnect_policy.h
// Purpose: Bounded reconnect backoff policy shared by live feed/session code.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_SESSION_RECONNECT_POLICY_H
#define EVENT_STREET_CONNECTIVITY_SESSION_RECONNECT_POLICY_H

#include <algorithm>

namespace hft::prod {

inline int reconnect_backoff_ms(int attempt) {
    return std::min(1000, 50 * (1 << std::max(0, attempt - 1)));
}

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_SESSION_RECONNECT_POLICY_H
