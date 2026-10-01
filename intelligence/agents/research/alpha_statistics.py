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


def effective_trials(series: list[dict[str, float] | None], min_overlap: int = 24) -> float:
    """MFT-204: how many independent trials a pool of CORRELATED trials is worth,
    N / (1 + (N - 1) * rho), rho the mean pairwise correlation of the trials' own
    per-period series (dicts of date -> value) over dates they share. The
    expected-maximum benchmark assumes independent trials; ten near-copies of one
    signal are not ten chances. Returns the raw N, the conservative side, when any
    trial lacks a series or no pair overlaps `min_overlap` periods. rho < 0 is
    taken as 0, so diversity never inflates N beyond the count."""
    n = len(series)
    if n <= 1 or any(not s for s in series):
        return float(n)
    correlations = []
    for i in range(n):
        for j in range(i + 1, n):
            shared = sorted(set(series[i]) & set(series[j]))
            if len(shared) < min_overlap:
                continue
            a = [series[i][d] for d in shared]
            b = [series[j][d] for d in shared]
            ma, mb = sum(a) / len(a), sum(b) / len(b)
            sa = math.sqrt(sum((x - ma) ** 2 for x in a))
            sb = math.sqrt(sum((y - mb) ** 2 for y in b))
            if sa > 0.0 and sb > 0.0:
                correlations.append(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb))
    if not correlations:
        return float(n)
    rho = max(0.0, sum(correlations) / len(correlations))
    return min(float(n), max(1.0, n / (1.0 + (n - 1) * rho)))


def expected_max_sharpe(n_trials: float, sharpe_variance: float) -> float:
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

    At a2mom's shape (n 70, 12.4/yr, SR0 0.16) a true IR of 1.1 passes ~5% at
    the old 19-family bar (0.99737) and ~34% at 0.95: a strategy whose plausible
    edge cannot clear the gate should not be registered (CLAUDE.md, research gates).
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
    n_effective: float | None = None

    def as_dict(self) -> dict:
        extra = {} if self.n_effective is None else {"n_trials_effective": round(self.n_effective, 3)}
        return extra | {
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
    n_effective: float | None = None,
) -> DeflatedSharpeResult:
    n_trials = len(all_trial_sharpes)
    variance = sharpe_variance_across_trials(all_trial_sharpes)
    # The dispersion comes from every trial; the count of chances from the
    # effective number when the pool's series show them correlated (MFT-204).
    benchmark = expected_max_sharpe(n_effective if n_effective is not None else n_trials, variance)
    probability = deflated_sharpe_ratio(observed_sharpe, benchmark, n_observations, skewness, kurtosis)
    return DeflatedSharpeResult(
        observed_sharpe=float(observed_sharpe),
        benchmark_sharpe=benchmark,
        deflated_probability=probability,
        n_trials=n_trials,
        n_observations=int(n_observations),
        skewness=float(skewness),
        kurtosis=float(kurtosis),
        n_effective=n_effective,
    )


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
    --per-year 12.4 --sr0 0.16` prints P(pass) at the promotion threshold (0.95
    since MFT-185) and the 0.90 pilot floor."""
    import argparse

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--power", type=float, nargs="+", required=True, metavar="ANNUAL_IR",
                        help="plausible true net annual Sharpe/IR, on the series the gate scores")
    parser.add_argument("--n", type=int, required=True, help="out-of-sample observations the study will score")
    parser.add_argument("--per-year", type=float, required=True, help="observations per year")
    parser.add_argument("--required", type=float, default=0.95,
                        help="required deflated probability (0.95 for every cell since MFT-185)")
    parser.add_argument("--sr0", type=float, default=0.0,
                        help="selection benchmark per observation (0 for a one-trial family)")
    args = parser.parse_args(argv)
    required = args.required
    print(f"n={args.n} at {args.per_year}/yr, SR0={args.sr0}, required {required:.5f}")
    for ir in args.power:
        promote = deflated_gate_power(ir, args.n, args.per_year, args.sr0, required)
        pilot = deflated_gate_power(ir, args.n, args.per_year, args.sr0, 0.90)
        print(f"  IR {ir:5.2f}: P(pass) {promote:6.1%} at {required:.5f}, {pilot:6.1%} at the 0.90 pilot floor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
