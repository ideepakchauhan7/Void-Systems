from __future__ import annotations

import math

from agents.research.alpha_statistics import (
    deflated_gate_power,
    deflated_sharpe_ratio,
    evaluate_deflated_sharpe,
    expected_max_sharpe,
    norm_cdf,
    norm_ppf,
    sample_kurtosis,
    sample_skewness,
    sharpe_variance_across_trials,
)


def test_norm_cdf_known_values() -> None:
    assert abs(norm_cdf(0.0) - 0.5) < 1e-12
    assert abs(norm_cdf(1.959963985) - 0.975) < 1e-6
    assert abs(norm_cdf(-1.959963985) - 0.025) < 1e-6


def test_norm_ppf_inverts_norm_cdf() -> None:
    for p in (0.001, 0.01, 0.025, 0.2, 0.5, 0.8, 0.975, 0.99, 0.999):
        assert abs(norm_cdf(norm_ppf(p)) - p) < 1e-9


def test_norm_ppf_known_quantiles() -> None:
    assert abs(norm_ppf(0.975) - 1.959963985) < 1e-6
    assert abs(norm_ppf(0.5)) < 1e-12
    assert norm_ppf(0.0) == -math.inf
    assert norm_ppf(1.0) == math.inf


def test_expected_max_sharpe_is_zero_without_selection() -> None:
    # A single trial cannot be cherry-picked, so there is no bias to deflate.
    assert expected_max_sharpe(1, 0.5) == 0.0
    assert expected_max_sharpe(0, 0.5) == 0.0
    # No dispersion across trials also means no selection advantage.
    assert expected_max_sharpe(100, 0.0) == 0.0


def test_expected_max_sharpe_grows_with_trial_count() -> None:
    # The core multiple-testing insight: screening more candidates raises the bar
    # a winner must clear, because the best of N noise strategies looks better
    # the larger N gets.
    variance = 0.25
    bars = [expected_max_sharpe(n, variance) for n in (2, 10, 100, 1000)]
    assert all(later > earlier for earlier, later in zip(bars, bars[1:]))
    assert bars[0] > 0.0


def test_sharpe_variance_across_trials() -> None:
    assert sharpe_variance_across_trials([]) == 0.0
    assert sharpe_variance_across_trials([1.0]) == 0.0
    assert abs(sharpe_variance_across_trials([1.0, 1.0, 1.0])) < 1e-12
    # Sample (n-1) variance of [0, 2] is 2.0.
    assert abs(sharpe_variance_across_trials([0.0, 2.0]) - 2.0) < 1e-12
    # Non-finite entries are discarded rather than poisoning the estimate.
    assert abs(sharpe_variance_across_trials([0.0, 2.0, float("nan")]) - 2.0) < 1e-12


def test_deflated_sharpe_rises_with_sample_length() -> None:
    # The same observed Sharpe is more convincing over a longer sample.
    short = deflated_sharpe_ratio(1.5, 0.5, n_observations=50)
    long = deflated_sharpe_ratio(1.5, 0.5, n_observations=2000)
    assert long > short
    assert 0.0 <= short <= 1.0 and 0.0 <= long <= 1.0


def test_deflated_sharpe_falls_as_benchmark_rises() -> None:
    easy = deflated_sharpe_ratio(1.5, 0.2, n_observations=500)
    hard = deflated_sharpe_ratio(1.5, 1.4, n_observations=500)
    assert easy > hard


def test_deflated_sharpe_at_benchmark_is_a_coin_flip() -> None:
    # Observed exactly equal to the selection-bias benchmark carries no evidence
    # of skill either way.
    assert abs(deflated_sharpe_ratio(1.0, 1.0, n_observations=500) - 0.5) < 1e-9


def test_deflated_sharpe_penalises_negative_skew_and_fat_tails() -> None:
    # Deliberately a short sample with the observed Sharpe close to the
    # benchmark: over a long sample the probability saturates at 1.0 for all
    # three and the ordering, while still correct, is invisible in float.
    base = deflated_sharpe_ratio(1.0, 0.5, 20, skewness=0.0, kurtosis=3.0)
    negative_skew = deflated_sharpe_ratio(1.0, 0.5, 20, skewness=-1.5, kurtosis=3.0)
    fat_tails = deflated_sharpe_ratio(1.0, 0.5, 20, skewness=0.0, kurtosis=12.0)
    # Both distortions inflate a naive Sharpe, so both must reduce confidence.
    assert negative_skew < base
    assert fat_tails < base
    # Positive skew is the benign direction and must not be penalised.
    assert deflated_sharpe_ratio(1.0, 0.5, 20, skewness=0.5, kurtosis=3.0) > base


def test_deflated_sharpe_handles_degenerate_positive_skew() -> None:
    # At skew=1.5, SR=1.0 the Mertens variance term is exactly zero, and beyond
    # that it goes negative. That is an artifact of the asymptotic expansion, not
    # a real result, so the estimator falls back to Lo's iid-normal variance
    # instead of reporting zero confidence for what is the benign tail direction.
    degenerate = deflated_sharpe_ratio(1.0, 0.5, 20, skewness=1.5, kurtosis=3.0)
    normal_case = deflated_sharpe_ratio(1.0, 0.5, 20, skewness=0.0, kurtosis=3.0)
    assert 0.0 < degenerate <= 1.0
    # The fallback must not be more optimistic than the ordinary normal case.
    assert abs(degenerate - normal_case) < 1e-12

    very_degenerate = deflated_sharpe_ratio(1.0, 0.5, 20, skewness=5.0, kurtosis=3.0)
    assert 0.0 < very_degenerate <= 1.0


def test_deflated_sharpe_refuses_unusable_sample_lengths() -> None:
    # A Sharpe cannot be assigned confidence from fewer than two observations.
    assert deflated_sharpe_ratio(1.0, 0.0, n_observations=1) == 0.0
    assert deflated_sharpe_ratio(1.0, 0.0, n_observations=0) == 0.0


def test_evaluate_deflated_sharpe_end_to_end_penalises_wide_screens() -> None:
    # One candidate at Sharpe 2.0 found among 2 trials vs among 200 noisy trials.
    narrow = evaluate_deflated_sharpe(2.0, [2.0, 1.9], n_observations=500)
    wide_trials = [2.0] + [0.1 * ((i % 21) - 10) for i in range(199)]
    wide = evaluate_deflated_sharpe(2.0, wide_trials, n_observations=500)
    assert wide.benchmark_sharpe > narrow.benchmark_sharpe
    assert wide.deflated_probability < narrow.deflated_probability
    assert wide.n_trials == 200


def test_evaluate_deflated_sharpe_as_dict_shape() -> None:
    result = evaluate_deflated_sharpe(1.5, [1.5, 0.5, -0.2], n_observations=300).as_dict()
    assert set(result) == {
        "observed_sharpe",
        "benchmark_sharpe_from_selection_bias",
        "deflated_probability",
        "n_trials_screened",
        "n_observations",
        "skewness",
        "kurtosis",
    }
    assert result["n_trials_screened"] == 3
    assert result["n_observations"] == 300


def test_sample_moments() -> None:
    assert sample_skewness([1.0, 2.0]) == 0.0          # too few points
    assert abs(sample_skewness([1.0, 2.0, 3.0])) < 1e-9  # symmetric
    assert sample_skewness([1.0, 1.0, 1.0, 10.0]) > 0.0  # right tail
    assert sample_skewness([1.0, 10.0, 10.0, 10.0]) < 0.0  # left tail
    assert sample_kurtosis([1.0, 2.0]) == 3.0          # too few points -> normal
    assert sample_kurtosis([5.0, 5.0, 5.0, 5.0]) == 3.0  # zero variance -> normal


# ---------------------------------------------------------------------------
# Cross-family multiplicity (Move 3)
# ---------------------------------------------------------------------------


def test_a_single_family_needs_no_adjustment() -> None:
    from agents.research.alpha_statistics import family_adjusted_threshold

    assert math.isclose(family_adjusted_threshold(0.95, 1), 0.95)
    assert math.isclose(family_adjusted_threshold(0.95, 0), 0.95)


def test_the_threshold_rises_with_the_number_of_families() -> None:
    """Splitting the trial pool by family lowers each family's benchmark, so the
    cross-family selection has to be charged somewhere. Here."""
    from agents.research.alpha_statistics import family_adjusted_threshold

    thresholds = [family_adjusted_threshold(0.95, n) for n in (1, 2, 5, 10, 50)]
    assert thresholds == sorted(thresholds)
    assert math.isclose(thresholds[3], 1.0 - 0.05 / 10.0)


def test_the_threshold_never_reaches_certainty() -> None:
    """A threshold of exactly 1.0 would be unreachable by any finite evidence,
    which is a different failure from being demanding."""
    from agents.research.alpha_statistics import family_adjusted_threshold

    assert family_adjusted_threshold(0.95, 10_000) < 1.0


def test_breadth_cannot_buy_a_pass() -> None:
    """Deliberately uncapped: screening a hundred families SHOULD require
    near-certainty of the winner."""
    from agents.research.alpha_statistics import family_adjusted_threshold

    assert family_adjusted_threshold(0.95, 100) > 0.9994


def test_splitting_the_pool_alone_would_be_more_permissive() -> None:
    """Pins why BOTH halves of the fix are needed. A family's benchmark is lower
    than the pooled one, so family-splitting without the threshold adjustment
    would be a loosening rather than a correction."""
    from agents.research.alpha_statistics import expected_max_sharpe, sharpe_variance_across_trials

    family = [0.9, 1.0, 1.1, 1.05, 0.95]
    other_families = [-2.0, 5.0, -3.0, 8.0, 0.1, -1.5]

    family_benchmark = expected_max_sharpe(len(family), sharpe_variance_across_trials(family))
    pooled = family + other_families
    pooled_benchmark = expected_max_sharpe(len(pooled), sharpe_variance_across_trials(pooled))

    assert family_benchmark < pooled_benchmark


def test_gate_power_is_a_coin_flip_at_the_cutoff_and_rises_with_the_edge() -> None:
    # MFT-193. A true Sharpe sitting exactly on the cutoff passes half the time,
    # and the cutoff is the observed Sharpe whose deflated probability equals the
    # requirement -- so power and the gate cannot drift apart.
    n, per_year, sr0, required = 70, 12.4, 0.16, 0.99737
    lo, hi = sr0, 2.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if deflated_sharpe_ratio(mid, sr0, n) < required else (lo, mid)
    assert math.isclose(deflated_gate_power(hi * math.sqrt(per_year), n, per_year, sr0, required), 0.5, abs_tol=1e-6)
    powers = [deflated_gate_power(ir, n, per_year, sr0, required) for ir in (0.5, 1.1, 1.5, 2.0)]
    assert powers == sorted(powers)
    # a2mom's measured IR at its own shape: about one pass in twenty.
    assert 0.03 < powers[1] < 0.07
