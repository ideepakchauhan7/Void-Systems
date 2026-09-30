#!/usr/bin/env python3
"""Multiple-testing-aware statistics for alpha candidate selection.

Screening many candidates and keeping the best one GUARANTEES a high in-sample
Sharpe even when every candidate is pure noise: the maximum of N draws from a
zero-mean distribution grows like sqrt(2*ln N). Ranking on a raw Sharpe therefore
does not measure skill, it measures how many things were tried.

This module implements the Deflated Sharpe Ratio (Bailey & Lopez de Prado, "The
Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting and
Non-Normality", 2014), which answers the question actually worth asking: given
that N strategies were tried, what is the probability this one's true Sharpe is
above zero?

Implemented with the standard library only -- no scipy dependency -- because
CLAUDE.md forbids adding third-party dependencies without approval.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


EULER_MASCHERONI = 0.5772156649015329


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF via Acklam's rational approximation
    (|relative error| < 1.15e-9), refined by one Halley step."""
    if p <= 0.0:
        return -math.inf
    if p >= 1.0:
        return math.inf

    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00)

    p_low, p_high = 0.02425, 1.0 - 0.02425
    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    elif p <= p_high:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
             ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)

    # One Halley refinement against the true CDF.
    e = norm_cdf(x) - p
    u = e * math.sqrt(2.0 * math.pi) * math.exp(x * x / 2.0)
    return x - u / (1.0 + x * u / 2.0)


def expected_max_sharpe(n_trials: int, sharpe_variance: float) -> float:
    """Expected MAXIMUM Sharpe across `n_trials` independent strategies whose true
    Sharpe is zero. This is the bar a candidate must clear to be distinguishable
    from the best of N coin flips -- it rises with the number of things tried.

    Returns 0.0 for n_trials <= 1: with a single un-selected trial there is no
    selection bias to correct for.
    """
    if n_trials <= 1 or sharpe_variance <= 0.0:
        return 0.0
    sd = math.sqrt(sharpe_variance)
    n = float(n_trials)
    term_1 = (1.0 - EULER_MASCHERONI) * norm_ppf(1.0 - 1.0 / n)
    term_2 = EULER_MASCHERONI * norm_ppf(1.0 - 1.0 / (n * math.e))
    return sd * (term_1 + term_2)


def deflated_sharpe_ratio(
    observed_sharpe: float,
    benchmark_sharpe: float,
    n_observations: int,
    skewness: float = 0.0,
    kurtosis: float = 3.0,
) -> float:
    """Probability that the candidate's TRUE Sharpe exceeds `benchmark_sharpe`,
    adjusting for sample length and non-normal returns.

    All Sharpes must be PER OBSERVATION, on the basis `n_observations` counts.
    Passing annualised Sharpes with n in months or event dates inflates z by
    sqrt(observations per year) (gate defect #15); the ranker converts with
    `per_observation_scale`. `kurtosis` is raw, not excess: 3.0 is normal.

    Negative skew and fat tails both inflate a naive Sharpe, so both widen the
    denominator and lower the resulting probability.
    """
    if n_observations < 2:
        return 0.0
    sr = float(observed_sharpe)
    # Mertens/Lo standard error of the Sharpe estimator, including higher moments.
    variance_term = 1.0 - skewness * sr + ((kurtosis - 1.0) / 4.0) * sr * sr
    if variance_term <= 0.0:
        # The higher-moment correction is asymptotic and can go non-positive for
        # large POSITIVE skew at moderate Sharpe, which is an artifact of the
        # approximation rather than a real zero-variance estimator. Returning no
        # confidence here would penalise positive skew -- the benign direction --
        # so fall back to Lo (2002)'s iid-normal variance, which is always
        # positive and never more optimistic than the degenerate branch.
        variance_term = 1.0 + 0.5 * sr * sr
    numerator = (sr - benchmark_sharpe) * math.sqrt(n_observations - 1)
    return norm_cdf(numerator / math.sqrt(variance_term))


def deflated_gate_power(
    annual_ir: float,
    n_observations: int,
    observations_per_year: float,
    benchmark_sharpe: float,
    required_probability: float,
) -> float:
    """MFT-193: probability that a strategy whose TRUE net Sharpe is `annual_ir`
    clears the deflated-Sharpe gate, before anyone runs it.

    The gate passes when deflated_sharpe_ratio(observed) >= required, i.e. when
    the observed per-observation Sharpe reaches a fixed cutoff. The observed
    Sharpe is ~Normal(true, sqrt((1 + SR^2/2) / (n - 1))) (Lo 2002), so power is
    one normal tail. Normal returns assumed (skew 0, kurtosis 3), the same as
    deflated_sharpe_ratio's defaults.

    At a2mom's shape (n 70, 12.4/yr, SR0 0.16, 19 families) a true IR of 1.1
    passes ~5% of the time: a family whose plausible edge cannot clear the gate
    should not be spent (CLAUDE.md, research gates).
    """
    if n_observations < 2 or observations_per_year <= 0.0:
        return 0.0
    root_n = math.sqrt(n_observations - 1)
    z = norm_ppf(required_probability)
    # The cutoff solves (c - SR0) * root_n / sqrt(1 + c^2/2) = z; a fixed point
    # that converges in a few steps for any Sharpe this desk will see.
    cutoff = benchmark_sharpe
    for _ in range(50):
        cutoff = benchmark_sharpe + z * math.sqrt(1.0 + 0.5 * cutoff * cutoff) / root_n
    sr = annual_ir / math.sqrt(observations_per_year)
    return norm_cdf((sr - cutoff) * root_n / math.sqrt(1.0 + 0.5 * sr * sr))


def sharpe_variance_across_trials(sharpes: list[float]) -> float:
    """Sample variance of the Sharpes actually observed across the screened
    candidates. This is the standard practical estimator for the dispersion term
    in expected_max_sharpe when the trials' return series are not all retained."""
    values = [float(s) for s in sharpes if isinstance(s, (int, float)) and math.isfinite(s)]
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / (len(values) - 1)


@dataclass(frozen=True)
class DeflatedSharpeResult:
    observed_sharpe: float
    benchmark_sharpe: float
    deflated_probability: float
    n_trials: int
    n_observations: int
    skewness: float
    kurtosis: float

    def as_dict(self) -> dict:
        return {
            "observed_sharpe": round(self.observed_sharpe, 4),
            "benchmark_sharpe_from_selection_bias": round(self.benchmark_sharpe, 4),
            "deflated_probability": round(self.deflated_probability, 4),
            "n_trials_screened": self.n_trials,
            "n_observations": self.n_observations,
            "skewness": round(self.skewness, 4),
            "kurtosis": round(self.kurtosis, 4),
        }


def evaluate_deflated_sharpe(
    observed_sharpe: float,
    all_trial_sharpes: list[float],
    n_observations: int,
    skewness: float = 0.0,
    kurtosis: float = 3.0,
) -> DeflatedSharpeResult:
    n_trials = len(all_trial_sharpes)
    variance = sharpe_variance_across_trials(all_trial_sharpes)
    benchmark = expected_max_sharpe(n_trials, variance)
    probability = deflated_sharpe_ratio(observed_sharpe, benchmark, n_observations, skewness, kurtosis)
    return DeflatedSharpeResult(
        observed_sharpe=float(observed_sharpe),
        benchmark_sharpe=benchmark,
        deflated_probability=probability,
        n_trials=n_trials,
        n_observations=int(n_observations),
        skewness=float(skewness),
        kurtosis=float(kurtosis),
    )


def family_adjusted_threshold(base_probability: float, n_families: int) -> float:
    """Required P(skill) once `n_families` separate hypothesis families have been
    screened and the best is being promoted.

    The deflated Sharpe corrects for picking the best of N configurations WITHIN a
    hypothesis -- its benchmark comes from the dispersion of those trials under a
    common null. That assumption breaks across families: A1's cells differ from
    A11's by cost drag and instrument class, not by luck, so pooling them
    estimates a dispersion that is real rather than noise and produces a benchmark
    Sharpe of 8.14, which is not a threshold for anything.

    Splitting the pool by family fixes the benchmark and would, on its own, make
    the gate more permissive -- a smaller pool has a lower expected maximum. The
    cross-family selection is therefore corrected here instead, and explicitly:
    with F families screened, a union bound keeps the overall false-positive rate
    at (1 - base) by requiring (1 - base) / F of each family.

    Bonferroni rather than Šidák: the two differ by less than 0.001 at the family
    counts this desk will ever reach, and the union bound needs no independence
    assumption the families do not satisfy.

    Deliberately uncapped. Screening a hundred families SHOULD require
    near-certainty of the winner; a cap would let breadth buy a pass.
    """
    if n_families <= 1:
        return float(base_probability)
    alpha = (1.0 - float(base_probability)) / float(n_families)
    return min(1.0 - 1e-12, 1.0 - alpha)


def fdr_required_probability(leader_p_values: list[float], base_probability: float) -> tuple[float, int]:
    """MFT-150 (approved 2026-09-26): the cross-family rule is Benjamini-Hochberg.

    Each family is represented by its best document, p = 1 - P_deflated. With the
    m leader p-values sorted, k* is the largest k with p(k) <= k/m * q, where
    q = 1 - base_probability. Every document whose p <= p(k*) passes, so the
    required probability is 1 - p(k*). With no k* nothing can pass, and the
    Bonferroni value 1 - q/m is returned: no leader is below it, so no document is.

    BH bounds the expected SHARE of false promotions at q, where Bonferroni bounds
    the chance of even one. It admits everything Bonferroni admits, and possibly
    more. Returns (required probability, k*).
    """
    q = 1.0 - float(base_probability)
    ps = sorted(float(p) for p in leader_p_values)
    m = len(ps)
    if m <= 1:
        return float(base_probability), int(bool(ps) and ps[0] <= q)
    k_star = 0
    for k, p in enumerate(ps, 1):
        if p <= k / m * q:
            k_star = k
    bonferroni = family_adjusted_threshold(base_probability, m)
    if k_star == 0:
        return bonferroni, 0
    # Never stricter than Bonferroni: when leaders sit at p = 0 (2026-09-26: two
    # pre-#15 documents on the annualised basis), p(k*) collapses to 0, but a
    # document at p <= q/m still passes Bonferroni and must pass BH.
    return min(bonferroni, 1.0 - ps[k_star - 1]), k_star


def sample_skewness(values: list[float]) -> float:
    n = len(values)
    if n < 3:
        return 0.0
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / n
    if variance <= 0.0:
        return 0.0
    return (sum((v - mean) ** 3 for v in values) / n) / (variance**1.5)


def sample_kurtosis(values: list[float]) -> float:
    """Raw (not excess) kurtosis; 3.0 for a normal distribution."""
    n = len(values)
    if n < 4:
        return 3.0
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / n
    if variance <= 0.0:
        return 3.0
    return (sum((v - mean) ** 4 for v in values) / n) / (variance**2)


def main(argv: list[str] | None = None) -> int:
    """MFT-193: `python -m agents.research.alpha_statistics --power 0.8 1.1 --n 70
    --per-year 12.4 --families 20` prints P(pass) at the promotion threshold and
    the 0.90 pilot floor. --families is the count AFTER the family is approved."""
    import argparse

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--power", type=float, nargs="+", required=True, metavar="ANNUAL_IR",
                        help="plausible true net annual Sharpe/IR, on the series the gate scores")
    parser.add_argument("--n", type=int, required=True, help="out-of-sample observations the study will score")
    parser.add_argument("--per-year", type=float, required=True, help="observations per year")
    parser.add_argument("--families", type=int, required=True, help="hypothesis families once this one is approved")
    parser.add_argument("--sr0", type=float, default=0.0,
                        help="selection benchmark per observation (0 for a one-trial family)")
    args = parser.parse_args(argv)
    required = family_adjusted_threshold(0.95, args.families)
    print(f"n={args.n} at {args.per_year}/yr, SR0={args.sr0}, required {required:.5f} ({args.families} families)")
    for ir in args.power:
        promote = deflated_gate_power(ir, args.n, args.per_year, args.sr0, required)
        pilot = deflated_gate_power(ir, args.n, args.per_year, args.sr0, 0.90)
        print(f"  IR {ir:5.2f}: P(pass) {promote:6.1%} at {required:.5f}, {pilot:6.1%} at the 0.90 pilot floor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
