"""Sector-pair mean-reversion signal for the bar backtester.

The economic prior does the heavy lifting: two banks funded and regulated
alike, trading on the same rate and credit news, have a spread that is
genuinely mean-reverting. That prior is what protects against multiple testing --
screening all C(n,2) pairs in a universe and keeping the best is how spurious
cointegration gets discovered, whereas a handful of same-sector pairs chosen up
front is a small, defensible search.

The signal is scale-invariant by construction: it trades a z-score of a log
spread and never references an absolute price level. That matters here because
Upstox candles are back-adjusted, so absolute levels are rewritten with hindsight
while returns are not -- a level-based rule would inherit lookahead.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PairsParams:
    lookback_bars: int = 375          # one trading day of 1-minute bars
    entry_z: float = 2.0
    exit_z: float = 0.5
    stop_z: float = 4.0               # spread has broken, not reverted; get out
    gross_notional: float = 1_000_000.0


def hedge_ratio(train_left: pd.Series, train_right: pd.Series) -> float:
    """OLS beta of log(left) on log(right), estimated on TRAINING data only.

    Returned to the caller rather than recomputed per bar so the walk-forward
    harness can hold it fixed out of sample -- re-fitting beta inside the test
    window would leak test-period information into the hedge.
    """
    # Non-positive prices are placeholder rows, not prices; masking before the
    # log keeps -inf out of the regression rather than relying on the finite
    # filter below to catch it after the fact.
    left = np.log(train_left.where(train_left > 0.0).to_numpy())
    right = np.log(train_right.where(train_right > 0.0).to_numpy())
    mask = np.isfinite(left) & np.isfinite(right)
    left, right = left[mask], right[mask]
    if left.size < 2:
        return 1.0
    variance = float(right.var())
    # A constant price series has log-variance around 1e-30 rather than exactly
    # zero, so `variance <= 0` does not catch it and the covariance ratio comes
    # back as noise -- 1.02 instead of the intended fallback. Scale the floor to
    # the magnitude of the data rather than testing against zero.
    scale = max(float(np.abs(right).max()) ** 2, 1.0)
    if not math.isfinite(variance) or variance <= 1e-20 * scale:
        return 1.0
    beta = float(np.cov(right, left, ddof=1)[0, 1] / variance)
    return beta if math.isfinite(beta) and abs(beta) > 1e-6 else 1.0


def spread_series(closes: pd.DataFrame, left: str, right: str, beta: float) -> pd.Series:
    """Log spread, with non-positive prices treated as absent.

    The lake carries a handful of zero closes -- pre-listing placeholder rows,
    eight of them across the confirmation universe. `np.log(0)` is -inf, which
    propagates into the rolling z-score and then into whatever consumes it.
    Masking to NaN keeps the arithmetic honest: a zero close is a missing price,
    not a price of zero, and `positions_from_zscore` already treats a non-finite
    z-score as flat.
    """
    left_prices = closes[left].where(closes[left] > 0.0)
    right_prices = closes[right].where(closes[right] > 0.0)
    return np.log(left_prices) - beta * np.log(right_prices)


# MacKinnon critical values for the Engle-Granger residual-based cointegration
# test, two variables, constant in the cointegrating regression. These are NOT
# the plain Dickey-Fuller values: the residual being tested comes from an
# ESTIMATED regression, which biases the statistic toward rejection, so the
# threshold is materially more negative. Using -2.86 here would admit pairs that
# are not cointegrated at all.
ENGLE_GRANGER_CRITICAL = {0.01: -3.90, 0.05: -3.34, 0.10: -3.04}


def engle_granger_tstat(left: pd.Series, right: pd.Series) -> float | None:
    """Dickey-Fuller t-statistic on the residual of log(left) ~ a + b*log(right).

    More negative means stronger evidence the spread is stationary, i.e. that the
    two series are cointegrated rather than merely correlated. Returns None when
    the regression is degenerate.

    Unaugmented: no lagged difference terms. Serial correlation in the residual
    differences would bias the statistic, so treat this as a screen rather than a
    publication-grade test.
    """
    y = np.log(left.to_numpy(dtype=float))
    x = np.log(right.to_numpy(dtype=float))
    mask = np.isfinite(y) & np.isfinite(x)
    y, x = y[mask], x[mask]
    if y.size < 40:
        return None

    x_centered = x - x.mean()
    denominator = float((x_centered**2).sum())
    if denominator <= 0:
        return None
    beta = float((x_centered * (y - y.mean())).sum() / denominator)
    residual = y - (y.mean() - beta * x.mean()) - beta * x

    # Regress the change in residual on its own lag, through the origin: the
    # residual is mean-zero by construction, so a fitted constant is not wanted.
    lagged = residual[:-1]
    delta = np.diff(residual)
    lag_sum_squares = float((lagged**2).sum())
    if lag_sum_squares <= 0:
        return None
    gamma = float((lagged * delta).sum() / lag_sum_squares)
    errors = delta - gamma * lagged
    degrees_of_freedom = errors.size - 1
    if degrees_of_freedom <= 0:
        return None
    error_variance = float((errors**2).sum() / degrees_of_freedom)
    if error_variance <= 0:
        return None
    standard_error = math.sqrt(error_variance / lag_sum_squares)
    if standard_error <= 0:
        return None
    return gamma / standard_error


def is_cointegrated(left: pd.Series, right: pd.Series, *, significance: float = 0.05) -> bool:
    tstat = engle_granger_tstat(left, right)
    if tstat is None:
        return False
    return tstat < ENGLE_GRANGER_CRITICAL.get(significance, -3.34)


def zscore(spread: pd.Series, lookback_bars: int) -> pd.Series:
    """Rolling z-score. The window is strictly trailing -- pandas' rolling is
    left-inclusive of the current bar only, so no future bar enters the mean or
    standard deviation used to judge the current one."""
    mean = spread.rolling(lookback_bars, min_periods=lookback_bars).mean()
    std = spread.rolling(lookback_bars, min_periods=lookback_bars).std(ddof=1)
    return (spread - mean) / std.replace(0.0, np.nan)


def positions_from_zscore(z: pd.Series, params: PairsParams) -> pd.Series:
    """Stateful entry/exit: enter beyond entry_z, hold until |z| falls under
    exit_z, abandon beyond stop_z. Returns the signed spread position -- +1 means
    long the spread (long left, short right).

    Written as an explicit loop rather than a vectorized threshold because the
    position is path-dependent: whether bar t is in a trade depends on whether
    bar t-1 was, and a vectorized `sign(z) * (|z| > entry)` would silently
    re-enter on every bar the band is exceeded.

    A stop-out locks the pair out until |z| comes back inside the entry band.
    Without that lock the position re-enters on the very next bar -- the z-score
    is still beyond entry_z, which is precisely why it stopped out -- so a spread
    that has genuinely broken gets bought over and over all the way down, which
    is the opposite of what a stop is for.
    """
    values = z.to_numpy()
    out = np.zeros(values.size, dtype=float)
    state = 0.0
    locked = False
    for i, value in enumerate(values):
        if not math.isfinite(value):
            state = 0.0
            locked = False
        elif state == 0.0:
            if locked:
                if abs(value) < params.entry_z:
                    locked = False  # spread has normalised; the pair is tradable again
            elif value >= params.entry_z:
                state = -1.0   # spread rich: short it
            elif value <= -params.entry_z:
                state = 1.0    # spread cheap: long it
        else:
            if abs(value) >= params.stop_z:
                state = 0.0
                locked = True
            elif abs(value) <= params.exit_z:
                state = 0.0
        out[i] = state
    return pd.Series(out, index=z.index)


def make_pairs_signal(left: str, right: str, params: PairsParams = PairsParams()):
    """Builds a signal_fn for run_purged_walk_forward.

    The returned callable takes (frame, train_frame) and estimates beta from
    train_frame only, so the same function can be used for both the in-sample and
    out-of-sample legs of each split without leaking.
    """

    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None) -> pd.DataFrame:
        if frame.empty or left not in frame.columns or right not in frame.columns:
            return pd.DataFrame(0.0, index=frame.index, columns=frame.columns)
        fit_frame = train_frame if train_frame is not None and not train_frame.empty else frame
        beta = hedge_ratio(fit_frame[left], fit_frame[right])

        spread = spread_series(frame, left, right, beta)
        z = zscore(spread, params.lookback_bars)
        state = positions_from_zscore(z, params)

        # Split gross notional across the two legs so the pair is roughly
        # market-neutral in rupee terms rather than share terms.
        leg = params.gross_notional / 2.0
        positions = pd.DataFrame(0.0, index=frame.index, columns=frame.columns)
        positions[left] = state * leg
        positions[right] = -state * leg * beta
        return positions

    return signal_fn


def screen_cointegrated_pairs(
    train_frame: pd.DataFrame,
    pairs: list[tuple[str, str]],
    *,
    significance: float = 0.05,
) -> list[tuple[str, str]]:
    """Pairs whose spread is stationary over the TRAINING window.

    Screening on training data only is what makes this legitimate: a screen run
    over the full sample would select pairs using knowledge of how they behaved
    during the evaluation period, which is the most direct form of lookahead
    available in pairs research. Pairs that stop cointegrating simply drop out of
    the book on the next refit, which is also how a real book behaves.
    """
    if train_frame.empty:
        return []
    return [
        (left, right)
        for left, right in pairs
        if left in train_frame.columns
        and right in train_frame.columns
        and is_cointegrated(train_frame[left], train_frame[right], significance=significance)
    ]


def pair_spread_for_diagnostics(closes: pd.DataFrame, left: str, right: str) -> pd.Series:
    """Full-sample spread, for half-life estimation only. Reported as a property
    of the signal, never used to generate positions."""
    beta = hedge_ratio(closes[left], closes[right])
    return spread_series(closes, left, right, beta)


# A book of pairs only has a half-life worth reporting if most of what it trades
# actually reverts. Below this fraction the summary describes a minority of the
# book and the honest answer is "none" -- reporting the median over the handful
# of stationary pairs would let the gate pass on a book that is mostly a
# collection of random walks, which is the same class of error as measuring the
# wrong series entirely.
MIN_STATIONARY_FRACTION = 0.5


def portfolio_half_life_bars(
    closes: pd.DataFrame,
    pairs: list[tuple[str, str]],
    *,
    min_stationary_fraction: float = MIN_STATIONARY_FRACTION,
) -> tuple[float | None, dict[str, object]]:
    """Half-life of a BOOK of pairs, and the evidence behind it.

    A portfolio of pairs has a distribution of half-lives, not one -- the pairs
    are independent bets and nothing meaningful is obtained by concatenating
    their spreads. So each pair is tested on its own with the same Dickey-Fuller
    guard the single-pair path uses, and the book's figure is the MEDIAN over the
    pairs that demonstrably revert.

    Two things this deliberately does not do:

    * It does not average in the pairs that fail the unit-root test as though
      they had an infinite half-life, which would make the number meaningless.
    * It does not report a median over a stationary minority. If fewer than
      `min_stationary_fraction` of the traded pairs revert, it returns None, and
      the half-life gate then fails -- correctly, because a book that is mostly
      non-reverting has no reversion horizon to match a holding period to.

    Note this can make a candidate fail that previously had no half-life
    computed at all. That is the point: an absent measurement was being read as
    a missing field, and the field being present is not the same as the book
    having the property.

    Returns (median half-life in bars or None, detail dict for the document).
    """
    from data.research.bar_backtester import signal_half_life_bars

    per_pair: dict[str, float | None] = {}
    for left, right in pairs:
        if left not in closes.columns or right not in closes.columns:
            continue
        spread = pair_spread_for_diagnostics(closes, left, right).dropna()
        per_pair[f"{left}|{right}"] = signal_half_life_bars(spread) if not spread.empty else None

    reverting = [value for value in per_pair.values() if value is not None]
    tested = len(per_pair)
    fraction = (len(reverting) / tested) if tested else 0.0
    detail: dict[str, object] = {
        "pairs_tested": tested,
        "pairs_with_demonstrable_half_life": len(reverting),
        "stationary_fraction": round(fraction, 4),
        "min_stationary_fraction": min_stationary_fraction,
        "per_pair_half_life_bars": {
            name: (round(value, 2) if value is not None else None)
            for name, value in sorted(per_pair.items())
        },
    }
    if not reverting or fraction < min_stationary_fraction:
        detail["half_life_basis"] = (
            "none reported: fewer than the required fraction of traded pairs "
            "reject the unit-root null, so the book has no reversion horizon"
        )
        return None, detail

    detail["half_life_basis"] = (
        "median Dickey-Fuller-confirmed AR(1) half-life across the pairs the "
        "book actually traded"
    )
    return float(np.median(reverting)), detail
