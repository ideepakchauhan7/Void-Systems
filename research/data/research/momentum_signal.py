"""Cross-sectional momentum on the point-in-time liquid universe.

A2 from the strategy catalogue, and the first thing this desk has tested in the
LOW-TURNOVER regime. Every study so far -- the segment decomposition, the
reversal grid, the entry-timing test -- pays the full statutory floor on every
session. That is the regime where the floor dominates by construction, and all
31 cells died there. A monthly-rebalanced book pays 22.70 bps of delivery cost
roughly twelve times a year on whatever fraction of the book actually turns
over, which is a different arithmetic entirely.

THE FORMATION WINDOW SKIPS THE MOST RECENT MONTH

Standard practice, and here it is not cargo cult: A3 measured short-term
reversal in this very market and found the overnight gap fade worth ~17 bps
gross. Ranking on a window that runs up to yesterday would put that reversal
directly against the momentum signal. The skip is what keeps the two hypotheses
from cancelling.

THE SHORT LEG IS A REAL CONSTRAINT, NOT A MODELLING DETAIL

Carrying a short in Indian cash equity for weeks needs stock borrow through SLB,
which is thin and expensive for anything outside the largest names -- unlike
A3's intraday shorts, which square off before the close and need no borrow at
all. So `leg` is part of the declared grid: `neutral` is the clean factor
construction and `longonly` is the implementable one. If only the neutral cells
work, the honest reading is that the factor exists and the desk cannot trade it.

WHAT POINT-IN-TIME NOW MEANS HERE, AND WHAT IT STILL DOES NOT

Membership comes from `liquid_universe.py`, which ranks on trailing liquidity
and is shifted a session, so the universe applied from date t used data through
t-1 only. That fixes the selection half of survivorship. It does NOT fix the
delisting half: the Upstox instrument master is a live snapshot with no delisted
companies, so a name that died in 2019 is absent from the lake entirely and
cannot be selected at any date. Momentum is among the strategies most inflated
by exactly that absence -- the losers that kept losing are the ones missing --
so `point_in_time_data` stays False and gate 7 still fails.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from data.research.reversal_signal import cross_sectional_weights

# Trading sessions per calendar month, used to translate the formation and skip
# windows into bar offsets on a daily panel.
SESSIONS_PER_MONTH = 21

LOOKBACKS = ((12, 1), (6, 1), (3, 1))   # (formation months, skip months)
CONSTRUCTIONS = ("zscore", "quintile")
LEGS = ("neutral", "longonly")

MIN_NAMES = 30
TAIL_FRACTION = 0.2


@dataclass(frozen=True)
class MomentumParams:
    formation_months: int = 12
    skip_months: int = 1
    construction: str = "quintile"
    leg: str = "neutral"
    gross_notional: float = 50_000_000.0
    min_names: int = MIN_NAMES
    # Weights below this fraction of gross are dropped and the book renormalised.
    # A z-scored cross-section puts a name near the mean at effectively zero --
    # INR 0.26 on a INR 5 crore book -- and nobody sends that order. Leaving them
    # in also wrecks per-trade statistics, because a round trip's bps is its PnL
    # over its own entry notional. 1e-4 of gross is INR 5,000 at the default book.
    min_position_fraction: float = 1e-4

    def __post_init__(self) -> None:
        if (self.formation_months, self.skip_months) not in LOOKBACKS:
            raise ValueError(f"(formation, skip) must be one of {LOOKBACKS}")
        if self.construction not in CONSTRUCTIONS:
            raise ValueError(f"construction must be one of {CONSTRUCTIONS}")
        if self.leg not in LEGS:
            raise ValueError(f"leg must be one of {LEGS}")

    @property
    def label(self) -> str:
        return f"a2mom_{self.formation_months}m{self.skip_months}_{self.construction}_{self.leg}"


def formation_returns(
    closes: pd.DataFrame,
    formation_months: int,
    skip_months: int,
) -> pd.DataFrame:
    """Total return over the formation window, ending `skip_months` ago.

    At date t this reads prices at t - skip and t - skip - formation. Both are
    strictly in the past, so a position taken at t's close uses nothing the
    close itself revealed -- and the skipped month keeps the short-term reversal
    A3 measured from fighting the signal.
    """
    skip = skip_months * SESSIONS_PER_MONTH
    start = (skip_months + formation_months) * SESSIONS_PER_MONTH
    recent = closes.shift(skip)
    earlier = closes.shift(start)
    return (recent / earlier.where(earlier > 0.0)) - 1.0


def longonly_weights(
    signal_row: pd.Series,
    construction: str,
    *,
    min_names: int,
    tail_fraction: float = TAIL_FRACTION,
) -> pd.Series:
    """Long the winners, nothing short.

    Gross sums to 1.0 and net to 1.0 -- this book is fully long and carries the
    market, which is the price of not needing stock borrow. Its Sharpe is not
    comparable to a neutral book's and should not be read as if it were.

    `construction` is honoured rather than ignored. An earlier version always
    took an equal-weighted top tail, which made the zscore and quintile
    long-only cells numerically identical -- two entries in a declared grid that
    were secretly one hypothesis, quietly inflating the trial count with a
    duplicate.
    """
    values = signal_row.dropna()
    weights = pd.Series(0.0, index=signal_row.index)
    if values.size < max(2, min_names):
        return weights

    if construction == "quintile":
        take = max(1, int(round(values.size * tail_fraction)))
        winners = values.sort_values().index[-take:]
        raw = pd.Series(1.0, index=winners)
    elif construction == "zscore":
        spread = float(values.std(ddof=1))
        if not np.isfinite(spread) or spread <= 0.0:
            return weights
        z = (values - values.mean()) / spread
        raw = z[z > 0.0]   # above-average momentum only; no short side
    else:
        raise ValueError(f"construction must be one of {CONSTRUCTIONS}, got {construction!r}")

    if raw.empty or raw.sum() <= 0.0:
        return weights
    weights.loc[raw.index] = raw / raw.sum()
    return weights


def drop_dust(weights: pd.Series, min_fraction: float) -> pd.Series:
    """Zero out untradably small weights and restore the book's shape.

    Renormalising preserves whatever the construction established: a neutral
    book stays dollar-neutral at unit gross, a long-only book stays fully long.
    Each side is rescaled independently so dropping dust from one side cannot
    quietly leave the book net long.
    """
    if min_fraction <= 0.0 or weights.abs().sum() <= 0.0:
        return weights
    kept = weights.where(weights.abs() >= min_fraction, 0.0)
    longs, shorts = kept[kept > 0.0], kept[kept < 0.0]
    if longs.empty and shorts.empty:
        return weights * 0.0

    out = pd.Series(0.0, index=weights.index)
    if shorts.empty:                       # long-only book: restore gross of 1
        out.loc[longs.index] = longs / longs.sum()
        return out
    if longs.empty:
        out.loc[shorts.index] = shorts / shorts.abs().sum()
        return out
    out.loc[longs.index] = longs / longs.sum() * 0.5
    out.loc[shorts.index] = shorts / shorts.abs().sum() * 0.5
    return out


def momentum_positions(
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    params: MomentumParams,
) -> pd.DataFrame:
    """Target notional, set on rebalance dates and held flat until the next.

    Between rebalances the target is constant in rupees, so `run_backtest` sees
    no turnover and charges no cost -- which is the standard monthly-rebalance
    convention. A real book's weights drift with price between rebalances, so
    this slightly understates turnover; the alternative, marking the target to
    market daily, would charge a daily rebalance the strategy never performs and
    overstate it far more.
    """
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    if closes.empty:
        return positions

    signal = formation_returns(closes, params.formation_months, params.skip_months)
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    tradable = closes.notna()

    for date in rebalances:
        if date not in signal.index:
            continue
        candidates = signal.loc[date].where(eligible.loc[date] & tradable.loc[date])
        if params.leg == "longonly":
            weights = longonly_weights(candidates, params.construction, min_names=params.min_names)
        else:
            weights = cross_sectional_weights(
                candidates, params.construction,
                min_names=params.min_names, direction=1.0,
            )
        weights = drop_dust(weights, params.min_position_fraction)
        if weights.abs().sum() > 0.0:
            positions.loc[date] = weights * params.gross_notional

    # Hold each rebalance's book until the next one replaces it.
    held = positions.loc[positions.index.isin(rebalances)]
    return held.reindex(closes.index).ffill().fillna(0.0)


def make_momentum_signal(membership: pd.DataFrame, rebalances: pd.DatetimeIndex, params: MomentumParams):
    """Builds a signal_fn for run_purged_walk_forward.

    Nothing is fitted -- the cross-section is re-ranked from scratch at each
    rebalance and no parameter crosses the train/test boundary. Train-versus-test
    Sharpe therefore measures regime stability rather than overfitting, as in the
    earlier studies.

    Membership and the rebalance calendar are captured from outside because both
    are properties of the universe, not of the signal, and re-deriving them from
    a split's slice would let a short test window rebuild the universe from too
    little history.
    """

    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        window = rebalances[(rebalances >= frame.index[0]) & (rebalances <= frame.index[-1])]
        return momentum_positions(frame, membership, window, params)

    return signal_fn


# How stale the signal is allowed to get, in sessions. Dense early because a
# fast signal dies there; out to six months because a monthly book holds for one.
IC_LAGS = (0, 5, 10, 21, 42, 63, 89, 126)

# Every lag is scored over the SAME length of forward return -- one month, the
# holding period. Varying the window instead would confound staleness with
# accumulation: a longer forward window has more return variance, so IC grows
# with it roughly as its square root even for a signal of constant quality.
IC_FORWARD_SESSIONS = 21

# A cross-section thinner than this cannot support a rank correlation worth
# reporting for that date.
MIN_IC_NAMES = 20

# The shortest-lag IC must be this many standard errors above zero before any
# half-life is reported. An IC of 0.001 is noise, and letting noise produce a
# decay curve is how the half-life gate gets passed by a signal that never
# predicted anything.
MIN_IC_T = 2.0


def _spearman(left: pd.Series, right: pd.Series) -> float | None:
    """Rank correlation, computed as Pearson on ranks -- scipy is not a
    dependency here and this is the whole of what is needed."""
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
    membership: pd.DataFrame,
    params: MomentumParams,
    dates: pd.DatetimeIndex,
    lags: tuple[int, ...] = IC_LAGS,
    forward_sessions: int = IC_FORWARD_SESSIONS,
    signal: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """How well the signal predicts a one-month return that starts `lag`
    sessions after the signal was formed.

    This is the quantity the half-life gate is asking about: how long the signal
    stays predictive, or equivalently how stale it may get before the edge is
    gone. Two earlier versions of this diagnostic were wrong in instructive ways.

    The first reported the AR(1) half-life of the cross-sectional DISPERSION of
    formation returns, which measures how spread out the cross-section is over
    time and says nothing about predictive power at all.

    The second varied the forward HORIZON at zero lag and looked for the IC to
    halve. That measures accumulation rather than decay, and the sign of the
    mistake is visible in the output: the curves rose with horizon (12-1 ran
    -0.0135 at one day to +0.0515 at 89), because a longer forward window
    carries more return variance and a slow signal has barely acted after a
    single session. Anchoring a "decay" on the shortest horizon then produced a
    one-session half-life from what was really noise crossing zero.

    Holding the forward window fixed and moving the LAG separates the two: every
    point is the same kind of measurement, taken further from the signal's
    formation.

    An AR(1) fit on the signal itself would be no better, for a third reason: a
    12-month formation return sampled daily shares 251 of its 252 sessions with
    the previous day's, so its autocorrelation is near one BY CONSTRUCTION.

    Reported as a property of the signal and never used to generate positions,
    so computing it over the full sample cannot leak into the backtest.
    """
    # `signal` lets a caller measure the IC of a TRANSFORMED signal (e.g. the
    # risk-adjusted cell's formation-return-over-volatility) on identical
    # machinery, rather than duplicating this Spearman loop per construction.
    # Defaulting to None keeps every existing caller byte-identical, so adding
    # it cannot move a recorded half-life.
    if signal is None:
        signal = formation_returns(closes, params.formation_months, params.skip_months)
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


def ic_half_life_sessions(coefficients: pd.DataFrame) -> tuple[float | None, bool]:
    """Sessions of staleness for the IC to fall to half its value at zero lag,
    and whether that figure is only a lower bound.

    Returns None when the signal has no significant predictive power to begin
    with. A signal whose IC is 0.001 has nothing to decay, and reporting a
    half-life for it would let the gate pass on noise -- which is exactly what
    the previous two versions of this function did.

    When the IC has still not halved at the longest lag tested, that lag is
    returned with the bound flag set. A signal that stays fresh for six months is
    good news for a monthly book, and failing it for being too persistent would
    be backwards.
    """
    if coefficients.empty:
        return None, False
    lags = list(coefficients.index)
    base = float(coefficients["ic"].iloc[0])
    base_t = float(coefficients["t_stat"].iloc[0])
    if not np.isfinite(base) or base <= 0.0:
        return None, False
    if not np.isfinite(base_t) or base_t < MIN_IC_T:
        return None, False

    target = base / 2.0
    previous_lag, previous_ic = float(lags[0]), base
    for lag in lags[1:]:
        value = float(coefficients.loc[lag, "ic"])
        if not np.isfinite(value):
            continue
        if value <= target:
            if previous_ic == value:
                return float(lag), False
            fraction = (previous_ic - target) / (previous_ic - value)
            return previous_lag + fraction * (float(lag) - previous_lag), False
        previous_lag, previous_ic = float(lag), value
    return float(lags[-1]), True
