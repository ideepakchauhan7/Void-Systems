"""Forensics on gate 9's era test, using A2's five readings as the worked case.

A MEASUREMENT. No candidate documents, no trial budget spent -- the same
standing as `insider_forensics.py` (A15b) and `earnings_forensics.py` (A8d).

WHY THIS EXISTS
---------------
Five A2 readings have now been scored on `era_stability` and the pattern of
FAILURES is internally inconsistent:

    A2d  raw, parent universe        PASS  (early 2.12, late 2.59)
    A2e  raw, 1,480 disjoint names   FAIL  -- on the EARLY era (1.63)
    A2f  six-cell ensemble           FAIL  -- on the LATE era (1.80)
    A2g  risk-adjusted, parent       PASS  (early 2.22, late 2.26)
    A2g' risk-adjusted, disjoint     FAIL  -- on the LATE era (0.88)

A genuine time-decay fails LATE every time. This fails early once and late
twice, which is the signature of a threshold being crossed by sampling noise
rather than of an effect that dies.

WHAT GATE 9 ACTUALLY ASKS, AND WHY IT MAY BE THE WRONG QUESTION
----------------------------------------------------------------
`alpha_candidate_ranker` takes `weaker = min(|early_t|, |late_t|)` and requires
`weaker >= MIN_ERA_T` (2.0). Each half is tested against ZERO, independently.
The two halves are never compared to each other.

That is a POWER test, not a STABILITY test. A t-statistic scales with sqrt(n),
so splitting a sample in half divides each half's t by about sqrt(2). An effect
significant at t overall reads about t/1.41 in each half -- so gate 9 as
configured demands an overall t of at least 2.83 before BOTH halves can reach
2.0 even when the effect is perfectly constant, and realistically more, because
each half also has to survive its own sampling variation.

The question "is this effect era-stable" is properly "do the two halves
DIFFER" -- a two-sample test on the difference, which is what `era_difference`
computes here. An effect can be perfectly constant and fail gate 9 purely for
want of power; it can also be genuinely unstable and pass, if both halves are
large enough.

THE DECISIVE DIAGNOSTIC IS THE SPLIT SWEEP
-------------------------------------------
`split_sweep` re-splits the SAME excess series at every admissible point rather
than only at the midpoint. If a series' gate-9 verdict flips depending on where
the split lands, the gate is measuring the split location and not the effect.
A genuinely era-confined effect should fail at most split points; a constant
effect that merely lacks power should show a verdict that swings with the
boundary.

WHAT THIS FILE DOES NOT DO, DELIBERATELY
-----------------------------------------
It does NOT change gate 9, and must not. Changing a measurement rule in the
same session that its output decides one's own result is the failure this repo
documents most often -- A2d flagged a probable gate defect here and explicitly
declined to patch it for exactly this reason, and A15 declined to patch
`drift_profile` on the same grounds. This measures the gate's behaviour and
reports it. Any change to `MIN_ERA_T` or to the statistic is a Head of Trading
decision, recorded in CLAUDE.md first, in the form MFT-016 uses.

    python3 -m data.research.momentum_era_forensics --demo
    python3 -m data.research.momentum_era_forensics
"""
from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.benchmarks import (  # noqa: E402
    equal_weight_universe_returns,
    held_period_returns,
)
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_confirmation_study import (  # noqa: E402
    assert_disjoint,
    disjoint_membership,
)
from data.research.momentum_riskadjusted_study import (  # noqa: E402
    PARENT_TARGET,
    raw_positions,
    risk_adjusted_positions,
)
from data.research.momentum_study import (  # noqa: E402
    PIT_PANEL_ROOT,
    load_closes_pit,
    pit_notional_panel,
    rebalance_dates,
)

CAPITAL = 5_000_000.0
# Mirrors alpha_candidate_ranker.MIN_ERA_T. Deliberately NOT imported, so no
# reader can mistake this module for a change to the gate itself.
MIN_ERA_T = 2.0
MIN_ERA_PERIODS = 24     # a "half" shorter than two years is not an era.


@dataclass(frozen=True)
class EraReading:
    early_mean_bps: float
    early_t: float
    early_n: int
    late_mean_bps: float
    late_t: float
    late_n: int
    overall_t: float
    difference_bps: float
    difference_t: float

    @property
    def gate9_passes(self) -> bool:
        same_sign = self.early_mean_bps * self.late_mean_bps > 0.0
        return same_sign and min(abs(self.early_t), abs(self.late_t)) >= MIN_ERA_T

    @property
    def halves_differ(self) -> bool:
        """Whether the two eras are STATISTICALLY DISTINGUISHABLE -- the
        question 'is this era-stable' actually asks."""
        return abs(self.difference_t) >= MIN_ERA_T


def _one_sample_t(chunk: pd.Series) -> float:
    if len(chunk) < 2:
        return float("nan")
    sd = float(chunk.std(ddof=1))
    if not math.isfinite(sd) or sd <= 0.0:
        return float("nan")
    return float(chunk.mean() / (sd / math.sqrt(len(chunk))))


def era_difference(early: pd.Series, late: pd.Series) -> tuple[float, float]:
    """Welch two-sample t on (early - late). Welch rather than pooled because
    the two eras have no reason to share a variance -- and in this corpus they
    demonstrably do not (A2g's early SD runs well above its late SD)."""
    if len(early) < 2 or len(late) < 2:
        return float("nan"), float("nan")
    ve, vl = float(early.var(ddof=1)), float(late.var(ddof=1))
    se = math.sqrt(ve / len(early) + vl / len(late))
    diff = float(early.mean() - late.mean())
    if not math.isfinite(se) or se <= 0.0:
        return diff * 1e4, float("nan")
    return diff * 1e4, diff / se


def read_eras(series: pd.Series, split: int | None = None) -> EraReading:
    """Gate 9's own reading of a monthly excess series, PLUS the two-sample test
    it does not perform."""
    half = len(series) // 2 if split is None else split
    early, late = series.iloc[:half], series.iloc[half:]
    diff_bps, diff_t = era_difference(early, late)
    return EraReading(
        early_mean_bps=float(early.mean()) * 1e4, early_t=_one_sample_t(early), early_n=len(early),
        late_mean_bps=float(late.mean()) * 1e4, late_t=_one_sample_t(late), late_n=len(late),
        overall_t=_one_sample_t(series),
        difference_bps=diff_bps, difference_t=diff_t,
    )


def split_sweep(series: pd.Series) -> dict[str, float]:
    """Gate 9's verdict at EVERY admissible split point, not only the midpoint.

    A verdict that depends on where the boundary falls is a verdict about the
    boundary. Reported as the fraction of split points at which gate 9 passes.
    """
    verdicts = []
    for split in range(MIN_ERA_PERIODS, len(series) - MIN_ERA_PERIODS + 1):
        verdicts.append(read_eras(series, split=split).gate9_passes)
    if not verdicts:
        return {"n_splits": 0, "pass_fraction": float("nan")}
    return {"n_splits": len(verdicts), "pass_fraction": sum(verdicts) / len(verdicts)}


def required_overall_t() -> float:
    """The overall t a PERFECTLY CONSTANT effect needs before both halves can
    reach MIN_ERA_T. With a constant mean and variance each half's t is the
    overall t divided by sqrt(2), so the floor is MIN_ERA_T * sqrt(2).

    A floor, not a requirement: a real split must also survive its own sampling
    variation, so the practical bar sits above this.
    """
    return MIN_ERA_T * math.sqrt(2.0)


def split_half_universes(membership: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Partition the liquid-500 into two disjoint halves BY NAME, holding the
    liquidity band fixed.

    A2e and A2g' both confirmed on names ranked BELOW the top 500, which changes
    the population rather than the sample: A2h measures the effect there as
    20-25% weaker, so those tests carry a liquidity confound. `earnings_confirmation_study`
    already makes this argument for A8 -- a universe swap is the wrong test for a
    strategy that selects nothing per name, because it re-draws little and adds a
    confound. Momentum selects nothing per name either.

    The partition is a hash of the entity id, so it is:
      * SIGNAL-INDEPENDENT -- it cannot correlate with momentum, volatility or
        return, which a split on any market quantity would;
      * STABLE IN TIME -- a name never changes halves, so a book is not handed
        names its counterpart held last month;
      * REPRODUCIBLE -- `sha1` rather than `hash()`, whose seed varies per
        process and would make this unreproducible across runs.
    """
    import hashlib

    def side(name: str) -> int:
        return hashlib.sha1(str(name).encode()).digest()[0] & 1

    left_cols = [c for c in membership.columns if side(c) == 0]
    right_cols = [c for c in membership.columns if side(c) == 1]
    left = membership.copy()
    right = membership.copy()
    left[right_cols] = False
    right[left_cols] = False
    return left, right


def gate9_power(
    mean_bps: float,
    sd_bps: float,
    n_periods: int,
    trials: int = 20000,
    seed: int = 11,
) -> dict[str, float]:
    """How often gate 9 passes for an effect that is CONSTANT by construction.

    This is the question A2h's arithmetic raises and does not settle: given an
    effect of the size A2 actually measures, what fraction of samples would
    clear `min(|early t|, |late t|) >= MIN_ERA_T`? If that fraction is far below
    1.0, gate 9 is rejecting effects that are genuinely stable, and any
    confirmation of such an effect is expected to fail whatever the truth is.
    """
    rng = np.random.default_rng(seed)
    draws = rng.normal(mean_bps / 1e4, sd_bps / 1e4, size=(trials, n_periods))
    half = n_periods // 2
    early, late = draws[:, :half], draws[:, half:]

    def t_of(block: np.ndarray) -> np.ndarray:
        sd = block.std(axis=1, ddof=1)
        return np.where(sd > 0.0, block.mean(axis=1) / (sd / math.sqrt(block.shape[1])), 0.0)

    te, tl = t_of(early), t_of(late)
    overall = t_of(draws)
    same_sign = (early.mean(axis=1) * late.mean(axis=1)) > 0.0
    passes = same_sign & (np.minimum(np.abs(te), np.abs(tl)) >= MIN_ERA_T)
    return {
        "gate9_pass_rate": float(passes.mean()),
        "median_overall_t": float(np.median(overall)),
        "median_weaker_era_t": float(np.median(np.minimum(np.abs(te), np.abs(tl)))),
    }


def excess_series(
    positions: pd.DataFrame,
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
) -> pd.Series:
    """Monthly book-minus-universe excess -- the exact statistic gate 9 scores,
    rebuilt from positions so every reading is computed identically."""
    dates = [d for d in rebalances if d in positions.index and d in closes.index]
    weights = {d: positions.loc[d][positions.loc[d] != 0.0] for d in dates}
    weights = {d: w for d, w in weights.items() if not w.empty}
    dates = [d for d in dates if d in weights]
    book = held_period_returns(closes, weights, dates)
    universe = equal_weight_universe_returns(closes, membership, dates)
    return (book - universe).dropna()


def demo() -> None:
    """Self-check. No lake, no network. Pins the distinction this file exists
    to make: a CONSTANT effect can fail gate 9, and a CHANGED one is caught by
    the two-sample test gate 9 does not run."""
    rng = np.random.default_rng(3)
    # "M" rather than "ME": this repo's pandas predates the rename, and the
    # demo must run under the interpreter the studies actually use.
    idx = pd.date_range("2015-06-30", periods=122, freq="M")

    # 1. A perfectly CONSTANT effect, sized like A2's (~70 bps/mo, ~280 bps sd).
    #    The two-sample test must correctly see NO difference -- the truth is
    #    constant by construction here, which is the point of using synthetic
    #    data for this claim.
    constant = pd.Series(0.0070 + rng.normal(0.0, 0.0280, len(idx)), index=idx)
    r = read_eras(constant)
    assert not r.halves_differ, "a constant effect must not read as differing"

    # 2. A genuinely CHANGED effect: strong early, zero late. The two-sample
    #    test must see it, and gate 9 must fail it too.
    changed = pd.Series(
        np.concatenate([rng.normal(0.0150, 0.0200, 61), rng.normal(0.0, 0.0200, 61)]),
        index=idx,
    )
    r2 = read_eras(changed)
    assert r2.halves_differ, "a halved effect must read as differing"
    assert not r2.gate9_passes, "a null late era must fail gate 9 too"

    # 3. The arithmetic claim behind this whole file.
    assert abs(required_overall_t() - 2.8284) < 1e-3

    # 4. The split sweep must actually vary the boundary.
    sweep = split_sweep(constant)
    assert sweep["n_splits"] == len(constant) - 2 * MIN_ERA_PERIODS + 1
    assert 0.0 <= sweep["pass_fraction"] <= 1.0

    # 5. A degenerate series must not raise -- a zero-variance half has no t.
    flat = pd.Series(0.0, index=idx)
    assert math.isnan(read_eras(flat).early_t)

    # 6. Split-half: disjoint, exhaustive, and stable (a name never changes side).
    names = [f"E{i}" for i in range(400)]
    mem = pd.DataFrame(True, index=idx, columns=names)
    left, right = split_half_universes(mem)
    assert not (left & right).any().any(), "halves overlap"
    assert (left | right).all().all(), "a name was dropped from both halves"
    l2, _ = split_half_universes(mem)
    assert l2.equals(left), "partition is not reproducible"
    assert 150 < int(left.any(axis=0).sum()) < 250, "partition is badly unbalanced"

    # 7. Power: an effect far above the floor passes almost always; one exactly
    #    at gate 9's per-half threshold passes far less than always.
    strong = gate9_power(mean_bps=150.0, sd_bps=280.0, n_periods=122, trials=4000)
    marginal = gate9_power(mean_bps=70.0, sd_bps=280.0, n_periods=122, trials=4000)
    assert strong["gate9_pass_rate"] > 0.95
    assert marginal["gate9_pass_rate"] < strong["gate9_pass_rate"]

    print("momentum_era_forensics demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--capital", type=float, default=CAPITAL)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0

    notional = pit_notional_panel(args.pit_root)
    closes, _frames = load_closes_pit(args.pit_root)

    parent = select_universe(notional, UniverseParams(target_size=PARENT_TARGET))
    parent = parent.reindex(index=closes.index, columns=closes.columns).fillna(False)
    disjoint, parent_mask = disjoint_membership(notional)
    disjoint = disjoint.reindex(index=closes.index, columns=closes.columns).fillna(False)
    parent_mask = parent_mask.reindex(index=closes.index, columns=closes.columns).fillna(False)
    assert_disjoint(disjoint, parent_mask)

    readings: dict[str, pd.Series] = {}
    for label, membership, builder in (
        ("A2d  raw / parent", parent, raw_positions),
        ("A2e  raw / disjoint", disjoint, raw_positions),
        ("A2g  riskadj / parent", parent, risk_adjusted_positions),
        ("A2g' riskadj / disjoint", disjoint, risk_adjusted_positions),
    ):
        reb = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                if bool(membership.loc[d].any())])
        pos = builder(closes, membership, reb, args.capital)
        readings[label] = excess_series(pos, closes, membership, reb)

    print(f"gate 9 requires min(|early t|, |late t|) >= {MIN_ERA_T}, each half tested "
          f"against ZERO.\nA perfectly CONSTANT effect needs an overall t of at least "
          f"{required_overall_t():.2f} before both halves CAN reach it.\n")

    print(f"{'reading':26s} {'overall t':>9} {'early t':>8} {'late t':>7} "
          f"{'gate9':>6} | {'diff bps':>9} {'diff t':>7}  halves differ?")
    print("-" * 98)
    for label, series in readings.items():
        r = read_eras(series)
        print(f"{label:26s} {r.overall_t:9.2f} {r.early_t:8.2f} {r.late_t:7.2f} "
              f"{'PASS' if r.gate9_passes else 'FAIL':>6} | "
              f"{r.difference_bps:9.1f} {r.difference_t:7.2f}  "
              f"{'YES -- genuinely unstable' if r.halves_differ else 'no'}")

    print(f"\nSPLIT SWEEP -- gate 9's verdict at every admissible boundary "
          f"(>= {MIN_ERA_PERIODS} periods a side).")
    print("A verdict that moves with the boundary is a verdict about the boundary.\n")
    print(f"{'reading':26s} {'splits':>7} {'gate9 passes at':>16}")
    print("-" * 52)
    for label, series in readings.items():
        s = split_sweep(series)
        print(f"{label:26s} {s['n_splits']:7d} {s['pass_fraction']:15.0%}")

    # --- Liquidity-fixed confirmation: two disjoint halves of the SAME liquid-500.
    print("\nSPLIT-HALF CONFIRMATION -- the liquid-500 partitioned BY NAME (sha1 of the "
          "entity id),\nso the halves share a liquidity band and no names. A2e/A2g' changed "
          "the band; this does not.\n")
    left, right = split_half_universes(parent)
    print(f"{'reading':26s} {'names':>6} {'excess bps/mo':>14} {'overall t':>9} "
          f"{'early t':>8} {'late t':>7} {'gate9':>6} {'diff t':>7}")
    print("-" * 92)
    halves: dict[str, pd.Series] = {}
    for sig, builder in (("raw", raw_positions), ("riskadj", risk_adjusted_positions)):
        for side_name, membership in (("half A", left), ("half B", right)):
            reb = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                    if bool(membership.loc[d].any())])
            series = excess_series(builder(closes, membership, reb, args.capital),
                                   closes, membership, reb)
            label = f"{sig} / {side_name}"
            halves[label] = series
            r = read_eras(series)
            print(f"{label:26s} {int(membership.any(axis=0).sum()):6d} "
                  f"{series.mean() * 1e4:14.1f} {r.overall_t:9.2f} {r.early_t:8.2f} "
                  f"{r.late_t:7.2f} {'PASS' if r.gate9_passes else 'FAIL':>6} "
                  f"{r.difference_t:7.2f}")
    for sig in ("raw", "riskadj"):
        a, b = halves[f"{sig} / half A"], halves[f"{sig} / half B"]
        _, t_ab = era_difference(a, b)
        print(f"{sig}: half A vs half B excess differ at Welch t = {t_ab:.2f}")

    # --- Power: how often does gate 9 pass an effect that is CONSTANT by construction?
    print("\nGATE 9 POWER -- simulated CONSTANT effects at the measured size and noise "
          "of each reading.\n")
    print(f"{'effect sized like':26s} {'mean bps':>9} {'sd bps':>7} {'n':>4} "
          f"{'median t':>9} {'gate9 passes':>13}")
    print("-" * 74)
    for label, series in {**readings, **halves}.items():
        mean_bps, sd_bps = float(series.mean()) * 1e4, float(series.std(ddof=1)) * 1e4
        p = gate9_power(mean_bps, sd_bps, len(series))
        print(f"{label:26s} {mean_bps:9.1f} {sd_bps:7.1f} {len(series):4d} "
              f"{p['median_overall_t']:9.2f} {p['gate9_pass_rate']:12.0%}")

    print("\nNOTE: this module changes NOTHING. Gate 9 is untouched and every "
          "recorded verdict stands.\nAny change to MIN_ERA_T or to the statistic "
          "is a Head of Trading decision, recorded first.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
