"""MFT-203 adoption check: the approved boundaries under a block bootstrap of
a2mom's own net selection excess per rebalance, in place of Gaussian paths.

The series is demeaned and scaled to unit variance, so its skew, fat tails and
serial dependence are kept; a true IR is then added per decision. Compares the
MFT-181 single test (t >= 2.0 at 30 decisions) with the group-sequential rule.
"""
import json
from pathlib import Path

import numpy as np
from scipy.stats import kurtosis, skew

DOC = Path("research/data/analytics/backtest_a2mom_12m1_quintile_longonly_20261001.json")
LOOKS = ((12, -1.0, None), (24, 0.0, None), (36, 0.5, 2.7), (60, None, 2.0))
PATHS, HORIZON, PER_YEAR = 100_000, 60, 12

raw = np.array(list(json.loads(DOC.read_text())["deflation_series"]["periods"].values()))
z = (raw - raw.mean()) / raw.std(ddof=1)
rng = np.random.default_rng(203)


def bootstrap(block):
    """Circular block bootstrap, `PATHS` paths of `HORIZON` decisions."""
    starts = rng.integers(0, len(z), (PATHS, -(-HORIZON // block)))
    index = (starts[..., None] + np.arange(block)) % len(z)
    return z[index.reshape(PATHS, -1)[:, :HORIZON]]


def t(x, n):
    v = x[:, :n]
    return v.mean(1) / v.std(1, ddof=1) * np.sqrt(n)


def rules(x):
    single = t(x, 30) >= 2.0
    alive, passed, futile, when = np.ones(len(x), bool), np.zeros(len(x), bool), np.zeros(len(x), bool), np.full(len(x), HORIZON)
    for n, fut, eff in LOOKS:
        s = t(x, n)
        win = alive & (s >= (eff if eff is not None else np.inf))
        stop = alive & ~win & ((s < fut) if fut is not None else (n == HORIZON))
        passed |= win
        futile |= stop & (fut is not None)
        when[win | stop] = n
        alive &= ~(win | stop)
    return single.mean(), passed.mean(), futile.mean(), when.mean()


rows = []
for name, draw in (("gaussian", lambda: rng.standard_normal((PATHS, HORIZON))),
                   ("bootstrap_block1", lambda: bootstrap(1)),
                   ("bootstrap_block6", lambda: bootstrap(6)),
                   ("bootstrap_block12", lambda: bootstrap(12))):
    base = draw()
    for ir in (0.0, 0.7, 1.1):
        single, seq, futile, mean_n = rules(base + ir / np.sqrt(PER_YEAR))
        rows.append({"paths": name, "true_ir": ir, "single_test_pass": round(single, 4),
                     "sequential_pass": round(seq, 4), "sequential_futility_stop": round(futile, 4),
                     "sequential_mean_decisions": round(mean_n, 1)})
        print(rows[-1])
out = {"source": str(DOC), "n": len(raw), "skewness": float(skew(raw)),
       "excess_kurtosis": float(kurtosis(raw)), "paths": PATHS, "seed": 203, "rows": rows}
Path(__file__).with_name("bootstrap.json").write_text(json.dumps(out, indent=1) + "\n")
print({k: v for k, v in out.items() if k != "rows"})
