"""A14 -- betting-against-beta (BAB): long low-beta, short high-beta, monthly.

Hypothesis family #15, approved by Head of Trading (Deepak Chauhan) 2026-09-16
after MFT-016 froze new families at 14. See CLAUDE.md's 2026-09-16 entry for
the approval and the rationale for picking this over a fundamental-data factor
this desk cannot build.

THE ECONOMIC PRIOR IS LEVERAGE AVERSION, NOT TREND CONTINUATION

Investors who cannot lever up bid low-beta names down and high-beta names up to
get the market exposure they want, which is a different mechanism from A2's
momentum (price trend continuation) and A4's pairs (mean reversion in a
cointegrated spread). Documented specifically in this market by Agarwalla,
Jacob, Varma & Vasudevan (IIMA, 2014), "Betting Against Beta in the Indian
Market" -- see the CLAUDE.md entry for the caveat about their profitability-
factor confound, which this desk cannot separate out.

REUSES THE VETTED ESTIMATOR

`beta_hedge.trailing_betas` is unchanged from A2b/A2c: 126-session trailing OLS
beta against NIFTY 50, 100-session minimum, |beta| > 3 DISCARDED rather than
clipped -- the same guard that caught A2b's unbounded estimator producing a
book beta of 8.69. Re-deriving beta estimation here would risk reintroducing a
bug this desk already found and fixed once.

LEG SPLIT, FOR THE SAME REASON AS A2's

`neutral` (dollar-neutral, long-low/short-high) is the clean factor and needs
SLB borrow to carry the short in cash equity for weeks -- thin outside the
largest names, exactly A2's constraint. `longonly` (low-beta names only, no
short) is what the desk could actually run; it carries residual market beta
(less than the universe average, by construction, but not zero), so its Sharpe
is not directly comparable to `neutral`'s, matching A2's own caveat.

RANK CONSTRUCTION, NOT QUINTILE, AND ONLY ONE

The IIMA and Frazzini-Pedersen papers rank-weight the whole cross-section
rather than truncate to a tail. Declaring only `rank` keeps this family's
first trial count small -- Move 1c's lesson: a family opening for the first
time gets a small pre-declared set, not a grid, when the question is whether
the effect is there at all rather than which of many parameterisations wins.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from data.research.beta_hedge import trailing_betas
from data.research.momentum_signal import (
    IC_FORWARD_SESSIONS,
    IC_LAGS,
    MIN_IC_NAMES,
    drop_dust,
    ic_half_life_sessions,
    longonly_weights,
)
from data.research.reversal_signal import cross_sectional_weights

LEGS = ("neutral", "longonly")
MIN_NAMES = 30
MIN_POSITION_FRACTION = 1e-4


@dataclass(frozen=True)
class BABParams:
    leg: str = "neutral"
    gross_notional: float = 50_000_000.0
    min_names: int = MIN_NAMES
    min_position_fraction: float = MIN_POSITION_FRACTION

    def __post_init__(self) -> None:
        if self.leg not in LEGS:
            raise ValueError(f"leg must be one of {LEGS}, got {self.leg!r}")

    @property
    def label(self) -> str:
        return f"bab_rank_{self.leg}"


def bab_positions(
    closes: pd.DataFrame,
    index_close: pd.Series,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    params: BABParams,
) -> pd.DataFrame:
    """Target notional, set at each rebalance and held flat until the next.

    `trailing_betas` already shifts one session on its own way out (matching
    `liquid_universe`'s convention), so a value read at date t used data
    strictly through t-1 and a split's training slice cannot leak into test.
    """
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    if closes.empty:
        return positions

    betas = trailing_betas(closes, index_close)
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    tradable = closes.notna()

    for date in rebalances:
        if date not in betas.index:
            continue
        candidates = betas.loc[date].where(eligible.loc[date] & tradable.loc[date])
        if params.leg == "longonly":
            # Lowest beta is the "winner": longonly_weights takes the TOP tail
            # of whatever it is handed, so negating beta makes that the bottom.
            weights = longonly_weights(-candidates, "quintile", min_names=params.min_names)
        else:
            weights = cross_sectional_weights(
                candidates, "rank", min_names=params.min_names, direction=-1.0,
            )
        weights = drop_dust(weights, params.min_position_fraction)
        if weights.abs().sum() > 0.0:
            positions.loc[date] = weights * params.gross_notional

    held = positions.loc[positions.index.isin(rebalances)]
    return held.reindex(closes.index).ffill().fillna(0.0)


def make_bab_signal(
    index_close: pd.Series,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    params: BABParams,
):
    """Builds a signal_fn for run_purged_walk_forward.

    Nothing is fitted: beta is a trailing statistic re-estimated from scratch
    at every date the frame covers, and no parameter crosses the train/test
    boundary. Train-versus-test Sharpe therefore measures regime stability,
    exactly as in A2 and A2b.
    """

    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        window = rebalances[(rebalances >= frame.index[0]) & (rebalances <= frame.index[-1])]
        return bab_positions(frame, index_close.reindex(frame.index), membership, window, params)

    return signal_fn


def _spearman(left: pd.Series, right: pd.Series) -> float | None:
    """Rank correlation via Pearson-on-ranks. Duplicated from momentum_signal
    rather than imported, because that copy is a private helper (leading
    underscore) of a module this one does not otherwise depend on."""
    mask = left.notna() & right.notna()
    if int(mask.sum()) < MIN_IC_NAMES:
        return None
    left_ranks = left[mask].rank().to_numpy()
    right_ranks = right[mask].rank().to_numpy()
    if left_ranks.std() == 0.0 or right_ranks.std() == 0.0:
        return None
    return float(np.corrcoef(left_ranks, right_ranks)[0, 1])


def information_coefficients(
    closes: pd.DataFrame,
    index_close: pd.Series,
    membership: pd.DataFrame,
    dates: pd.DatetimeIndex,
    lags: tuple[int, ...] = IC_LAGS,
    forward_sessions: int = IC_FORWARD_SESSIONS,
) -> pd.DataFrame:
    """How well -beta predicts a one-month forward return, at increasing lags.

    Same construction as momentum_signal.information_coefficients and for the
    same reasons: fixed forward window, varying lag, so staleness is not
    confounded with accumulation. -beta is the ranking variable so a positive
    IC means "lower beta, higher forward return" -- the sign BAB predicts.
    """
    betas = trailing_betas(closes, index_close)
    signal = -betas
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    safe = closes.where(closes > 0.0)

    rows: list[dict[str, float]] = []
    for lag in lags:
        forward = safe.shift(-(lag + forward_sessions)) / safe.shift(-lag) - 1.0
        per_date = [
            value
            for date in dates
            if date in signal.index
            and (value := _spearman(signal.loc[date].where(eligible.loc[date]),
                                    forward.loc[date])) is not None
        ]
        values = np.asarray(per_date, dtype=float)
        if values.size < 2:
            rows.append({"lag": lag, "ic": float("nan"), "t_stat": float("nan"), "n_dates": values.size})
            continue
        spread = float(values.std(ddof=1))
        mean = float(values.mean())
        t_stat = mean / (spread / np.sqrt(values.size)) if spread > 0.0 else float("nan")
        rows.append({"lag": lag, "ic": mean, "t_stat": float(t_stat), "n_dates": values.size})
    return pd.DataFrame(rows).set_index("lag")


def era_ic_stability(
    closes: pd.DataFrame,
    index_close: pd.Series,
    membership: pd.DataFrame,
    dates: pd.DatetimeIndex,
    forward_sessions: int = IC_FORWARD_SESSIONS,
) -> dict:
    """Zero-lag rank IC of -beta vs forward return, split into two chronological
    halves of the rebalance calendar.

    The cheap version of what A8b measured on the drift profile: does the
    predictive relationship hold in both eras, or only in one -- the question
    the purged walk-forward cannot ask because it reserves the first half of
    the sample for training and never scores it. `era_stability` in the
    schema takes the gate's word for "applicable" and reports both halves;
    this is the statistic, and the ranker decides whether the weaker one
    clears MIN_ERA_T.
    """
    ordered = pd.DatetimeIndex(sorted(d for d in dates if d in closes.index))
    if len(ordered) < 4:
        return {"applicable": False, "reason": "fewer than 4 rebalances available for an era split"}
    mid = len(ordered) // 2
    halves = {"early": ordered[:mid], "late": ordered[mid:]}

    result: dict = {
        "applicable": True,
        "statistic": "zero-lag rank IC of -trailing_beta vs one-month forward return",
    }
    for era, era_dates in halves.items():
        coefficients = information_coefficients(
            closes, index_close, membership, era_dates,
            lags=(0,), forward_sessions=forward_sessions,
        )
        if coefficients.empty:
            result[era] = {"ic": None, "t_stat": None, "n_dates": 0}
            continue
        row = coefficients.loc[0]
        result[era] = {
            "ic": None if not np.isfinite(row["ic"]) else round(float(row["ic"]), 5),
            "t_stat": None if not np.isfinite(row["t_stat"]) else round(float(row["t_stat"]), 3),
            "n_dates": int(row["n_dates"]),
        }
    return result


__all__ = [
    "BABParams",
    "LEGS",
    "bab_positions",
    "era_ic_stability",
    "ic_half_life_sessions",
    "information_coefficients",
    "make_bab_signal",
]
