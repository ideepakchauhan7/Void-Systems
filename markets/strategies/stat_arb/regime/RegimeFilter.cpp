#include "markets/strategies/stat_arb/regime/RegimeFilter.hpp"

namespace void_systems::stat_arb {

RegimeDecision RegimeFilter::update(const Candle& candle, double vix, double vix_change_3d_pct, bool event_window) {
    ++update_count_;
    if (candle.close > 0.0) {
        candles_.push_back(candle);
        while (candles_.size() > kMaxCandles) candles_.pop_front();
    }
    last_.adx = estimate_adx();
    if (update_count_ == 1 || update_count_ % 300 == 0 || candles_.size() < 64) {
        cached_hurst_ = estimate_hurst();
    }
    last_.hurst = cached_hurst_;
    last_.bollinger_width_pct = bollinger_width_pct();
    last_.vix = vix;
    last_.vix_change_3d_pct = vix_change_3d_pct;
    last_.event_window = event_window;

    if (event_window) {
        last_.regime = Regime::Event;
        last_.size_multiplier = 0.0;
        last_.reason = "macro_or_corporate_event_window";
        return last_;
    }
    if (candles_.size() >= 2) {
        const double first = candles_.front().close;
        const double last = candles_.back().close;
        const double intraday_pct = safe_div(last - first, first) * 100.0;
        if (intraday_pct <= cfg_.crisis_intraday_down_pct || (vix > 0.0 && vix_change_3d_pct > 30.0)) {
            last_.regime = Regime::Crisis;
            last_.size_multiplier = 0.0;
            last_.reason = "crisis_price_or_vix_move";
            return last_;
        }
    }
    if (vix >= cfg_.vix_extreme_threshold) {
        last_.regime = Regime::HighVol;
        last_.size_multiplier = 0.0;
        last_.reason = "vix_extreme_veto";
        return last_;
    }
    if (vix >= cfg_.vix_high_threshold) {
        last_.regime = Regime::HighVol;
        last_.size_multiplier = 0.5;
        last_.reason = "high_vix_reduced_size";
        return last_;
    }
    const bool trend_vote = last_.adx > cfg_.adx_trend_threshold || last_.hurst > cfg_.hurst_trending;
    const bool ranging_vote = last_.adx < cfg_.adx_ranging_threshold && last_.hurst < cfg_.hurst_reverting &&
                              std::fabs(vix_change_3d_pct) < 10.0 && last_.bollinger_width_pct < 1.5;
    if (trend_vote && !ranging_vote) {
        last_.regime = Regime::Trending;
        last_.size_multiplier = 0.0;
        last_.reason = "trend_indicators_dominate";
    } else if (ranging_vote) {
        last_.regime = Regime::Ranging;
        last_.size_multiplier = 1.0;
        last_.reason = "ranging_mean_reverting_votes";
    } else {
        last_.regime = Regime::HighVol;
        last_.size_multiplier = 0.75;
        last_.reason = "mixed_regime_conservative";
    }
    return last_;
}

double RegimeFilter::estimate_adx() const {
    if (candles_.size() < 16) return 0.0;
    double plus_dm = 0.0;
    double minus_dm = 0.0;
    double tr = 0.0;
    const size_t start = candles_.size() > 15 ? candles_.size() - 14 : 1;
    for (size_t i = start; i < candles_.size(); ++i) {
        const auto& prev = candles_[i - 1];
        const auto& cur = candles_[i];
        const double up = cur.high - prev.high;
        const double down = prev.low - cur.low;
        plus_dm += (up > down && up > 0.0) ? up : 0.0;
        minus_dm += (down > up && down > 0.0) ? down : 0.0;
        tr += std::max({cur.high - cur.low, std::fabs(cur.high - prev.close), std::fabs(cur.low - prev.close)});
    }
    const double plus_di = 100.0 * safe_div(plus_dm, tr);
    const double minus_di = 100.0 * safe_div(minus_dm, tr);
    return 100.0 * safe_div(std::fabs(plus_di - minus_di), plus_di + minus_di);
}

double RegimeFilter::estimate_hurst() const {
    if (candles_.size() < 32) return 0.5;
    std::vector<double> returns;
    returns.reserve(candles_.size() - 1);
    for (size_t i = 1; i < candles_.size(); ++i) {
        returns.push_back(std::log(std::max(1e-9, candles_[i].close) / std::max(1e-9, candles_[i - 1].close)));
    }
    const double mean = std::accumulate(returns.begin(), returns.end(), 0.0) / static_cast<double>(returns.size());
    double cumulative = 0.0;
    double min_c = 0.0;
    double max_c = 0.0;
    double var = 0.0;
    for (double r : returns) {
        cumulative += r - mean;
        min_c = std::min(min_c, cumulative);
        max_c = std::max(max_c, cumulative);
        var += (r - mean) * (r - mean);
    }
    const double range = max_c - min_c;
    const double stdev = std::sqrt(var / std::max<size_t>(1, returns.size() - 1));
    if (range <= 0.0 || stdev <= 0.0) return 0.5;
    return clamp(std::log(range / stdev) / std::log(static_cast<double>(returns.size())), 0.0, 1.0);
}

double RegimeFilter::bollinger_width_pct() const {
    if (candles_.size() < 20) return 0.0;
    std::vector<double> closes;
    closes.reserve(20);
    for (size_t i = candles_.size() - 20; i < candles_.size(); ++i) closes.push_back(candles_[i].close);
    const double mean = std::accumulate(closes.begin(), closes.end(), 0.0) / static_cast<double>(closes.size());
    double var = 0.0;
    for (double c : closes) var += (c - mean) * (c - mean);
    const double stdev = std::sqrt(var / static_cast<double>(closes.size()));
    return safe_div(4.0 * stdev, mean) * 100.0;
}

} // namespace void_systems::stat_arb
