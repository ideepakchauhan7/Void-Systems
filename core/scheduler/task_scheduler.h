// ============================================================================
// File: infrastructure/scheduler/task_scheduler.h
// Purpose: Lightweight IST-aware scheduler for market-close reports and weekly optimization.
// ============================================================================

#ifndef EVENT_STREET_INFRASTRUCTURE_SCHEDULER_TASK_SCHEDULER_H
#define EVENT_STREET_INFRASTRUCTURE_SCHEDULER_TASK_SCHEDULER_H

#include "markets/connectivity/session/session_manager.h"

#include <atomic>
#include <chrono>
#include <ctime>
#include <functional>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace hft::prod {

enum class ScheduledFrequency { Daily, WeeklySunday };

struct ScheduledTask {
    std::string name;
    ScheduledFrequency frequency = ScheduledFrequency::Daily;
    int ist_seconds = SessionManager::seconds_from_hms(16, 0);
    std::function<void()> callback;
};

class TaskScheduler {
public:
    TaskScheduler() = default;
    ~TaskScheduler() { stop(); }

    TaskScheduler(const TaskScheduler&) = delete;
    TaskScheduler& operator=(const TaskScheduler&) = delete;

    void add_task(ScheduledTask task) {
        if (task.callback) tasks_.push_back(std::move(task));
    }

    void start(std::chrono::seconds poll_interval = std::chrono::seconds(30)) {
        if (running_.exchange(true)) return;
        worker_ = std::thread([this, poll_interval]() { run_loop(poll_interval); });
    }

    void stop() {
        running_.store(false);
        if (worker_.joinable()) worker_.join();
    }

    static int seconds_until_next_ist_run(int current_seconds, int target_seconds) {
        if (target_seconds > current_seconds) return target_seconds - current_seconds;
        return 24 * 60 * 60 - current_seconds + target_seconds;
    }

private:
    static int ist_day_index() {
        const auto now = std::chrono::system_clock::now();
        const auto shifted = now + std::chrono::hours(5) + std::chrono::minutes(30);
        const auto days = std::chrono::duration_cast<std::chrono::hours>(shifted.time_since_epoch()).count() / 24;
        return static_cast<int>(days);
    }

    static bool is_sunday_ist() {
        const auto now = std::chrono::system_clock::now();
        const auto shifted = now + std::chrono::hours(5) + std::chrono::minutes(30);
        const std::time_t t = std::chrono::system_clock::to_time_t(shifted);
        std::tm tm{};
#ifdef _WIN32
        gmtime_s(&tm, &t);
#else
        gmtime_r(&t, &tm);
#endif
        return tm.tm_wday == 0;
    }

    void run_loop(std::chrono::seconds poll_interval) {
        std::vector<int> last_run_day(tasks_.size(), -1);
        while (running_.load()) {
            const int current_seconds = SessionManager::current_ist_seconds_since_midnight();
            const int day = ist_day_index();
            for (size_t i = 0; i < tasks_.size(); ++i) {
                const auto& task = tasks_[i];
                if (last_run_day[i] == day || current_seconds < task.ist_seconds) continue;
                if (task.frequency == ScheduledFrequency::WeeklySunday && !is_sunday_ist()) continue;
                task.callback();
                last_run_day[i] = day;
            }
            std::this_thread::sleep_for(poll_interval);
        }
    }

    std::vector<ScheduledTask> tasks_;
    std::atomic<bool> running_{false};
    std::thread worker_;
};

} // namespace hft::prod

#endif // EVENT_STREET_INFRASTRUCTURE_SCHEDULER_TASK_SCHEDULER_H
