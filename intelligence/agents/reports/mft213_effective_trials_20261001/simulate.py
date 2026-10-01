"""MFT-213: false-pass rate of the deflated-Sharpe gate when every trial's true Sharpe
is ZERO, under candidate rules for the trial count fed to the expected maximum.

The ranker's arithmetic exactly: SR0 = expected_max_sharpe(count, var(trial Sharpes)),
P = deflated_sharpe_ratio(best Sharpe, SR0, n, skew, kurt) of the best trial; a pass is
P >= 0.95. A calibrated rule passes ~5% of null pools whatever the correlation.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = ["intelligence"]
from agents.research.alpha_statistics import (deflated_sharpe_ratio, expected_max_sharpe,  # noqa: E402
                                              sample_kurtosis, sample_skewness,
                                              sharpe_variance_across_trials)

N_OBS, REQUIRED, SIMS = 70, 0.95, 4000


def kish(rho: float, n: int) -> float:
    return min(n, max(1.0, n / (1.0 + (n - 1) * max(0.0, rho))))


def nyholt(corr: np.ndarray) -> float:
    """Nyholt (2004): 1 + (N - 1)(1 - Var(eigenvalues) / N)."""
    n = corr.shape[0]
    lam = np.linalg.eigvalsh(corr)
    return float(min(n, max(1.0, 1.0 + (n - 1) * (1.0 - np.var(lam, ddof=1) / n))))


RULES = {
    "raw_N": lambda c, r, n: float(n),
    "kish": lambda c, r, n: kish(r, n),
    "nyholt": lambda c, r, n: nyholt(c),
    "kish_floor_half": lambda c, r, n: max(kish(r, n), n / 2.0),
}


def pool(rng, n_trials: int, structure: str, rho: float) -> np.ndarray:
    """n_trials x N_OBS returns with true Sharpe 0 and the given correlation structure."""
    z = rng.standard_normal((n_trials, N_OBS))
    if structure == "equi":
        common = rng.standard_normal(N_OBS)
        return np.sqrt(rho) * common + np.sqrt(1 - rho) * z
    # two clusters (like A2's 17 and A2b's 12): rho within, rho/3 across
    a, b, g = rng.standard_normal((3, N_OBS))
    half = n_trials * 17 // 29
    out = np.empty_like(z)
    out[:half] = np.sqrt(rho / 3) * g + np.sqrt(rho - rho / 3) * a + np.sqrt(1 - rho) * z[:half]
    out[half:] = np.sqrt(rho / 3) * g + np.sqrt(rho - rho / 3) * b + np.sqrt(1 - rho) * z[half:]
    return out


def run(seed: int = 213) -> dict:
    rng = np.random.default_rng(seed)
    rows = []
    for structure in ("equi", "clusters"):
        for n_trials in (12, 29):
            for rho in (0.0, 0.3, 0.6, 0.9):
                passes = {k: 0 for k in RULES}
                for _ in range(SIMS):
                    x = pool(rng, n_trials, structure, rho)
                    sharpes = x.mean(axis=1) / x.std(axis=1, ddof=1)
                    corr = np.corrcoef(x)
                    rho_hat = float((corr.sum() - n_trials) / (n_trials * (n_trials - 1)))
                    best = int(np.argmax(sharpes))
                    var = sharpe_variance_across_trials(list(sharpes))
                    skew, kurt = sample_skewness(list(x[best])), sample_kurtosis(list(x[best]))
                    for name, rule in RULES.items():
                        sr0 = expected_max_sharpe(rule(corr, rho_hat, n_trials), var)
                        if deflated_sharpe_ratio(sharpes[best], sr0, N_OBS, skew, kurt) >= REQUIRED:
                            passes[name] += 1
                row = {"structure": structure, "n_trials": n_trials, "rho": rho,
                       **{k: round(v / SIMS, 4) for k, v in passes.items()}}
                rows.append(row)
                print(row, flush=True)
    return {"n_obs": N_OBS, "required": REQUIRED, "sims_per_cell": SIMS, "seed": seed, "rows": rows}


if __name__ == "__main__":
    result = run()
    (Path(__file__).resolve().parent / "simulation.json").write_text(json.dumps(result, indent=1) + "\n")
