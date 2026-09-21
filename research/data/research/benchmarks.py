"""The benchmark a long-only book must be scored against: its own universe.

A2b hedged a 500-name equal-weighted momentum book with NIFTY 50 futures and
measured a realised beta of +0.046. That number is true and it is misleading. It
says the book is neutral to LARGE CAPS; it says nothing about the book's exposure
to the breadth of names it actually holds, because NIFTY 50 is cap-weighted and
fifty names deep while the universe is equal-weighted and five hundred.

A2c measured the gap. Over the walk-forward test window an equal-weighted hold of
the whole 500-name universe returned +17.17% a year against NIFTY 50's +8.59%,
with a NIFTY beta of only 1.08 -- so roughly 860 bps a year of that gap is a
size-and-breadth premium that a NIFTY 50 short does not remove and that the
hedged book was reporting as alpha.

The rule this encodes: **a long-only book that selects from a universe must be
scored against an equal-weighted hold of that universe, not against an index.**
Anything else charges the selection with returns it did not generate and credits
it with returns it merely inherited. `equal_weight_universe_returns` builds the
benchmark on the strategy's own rebalance calendar, so the two are compared over
identical holding periods, and `selection_excess` reports the difference with the
t-statistic that says whether the selection did anything at all.

For A2b's best cell the decomposition came out:

    +27.3%/yr   the momentum book
     -8.6%/yr   NIFTY 50, correctly removed by the futures hedge
     -8.6%/yr   equal-weight breadth premium, NOT removed by it
    ---------
    +10.1%/yr   what the selection actually contributed (t = +2.74)

and that residual is significant only in the 500-name universe, whose capacity is
INR 7,242. In the tradable universes it runs t = +1.36 to +1.41.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ExcessReturn:
    """A book's return over its universe, and whether the gap is real."""

    book_annual: float
    benchmark_annual: float
    excess_annual: float
    mean_period_excess: float
    t_stat: float
    n_periods: int

    @property
    def significant(self) -> bool:
        """Two-sided at roughly the 5% level. Deliberately a property rather than
        a gate: this is a diagnostic the author reads, not a threshold that
        promotes anything."""
        return bool(np.isfinite(self.t_stat) and abs(self.t_stat) >= 2.0)


def held_period_returns(
    closes: pd.DataFrame,
    weights_by_date: dict[pd.Timestamp, pd.Series],
    dates: list[pd.Timestamp],
) -> pd.Series:
    """Return of a book rebalanced to `weights_by_date[date]` and held to the next.

    Weights are renormalised over the names that actually have a price at both
    ends, so a name that stops printing mid-period does not silently contribute a
    zero return; it is excluded and the rest of the book carries its share. That
    is the conservative direction for a survivorship-limited panel -- it cannot
    invent a loss, and it cannot invent a gain either.
    """
    out: dict[pd.Timestamp, float] = {}
    for current, following in zip(dates[:-1], dates[1:]):
        weights = weights_by_date.get(current)
        if weights is None or weights.empty:
            continue
        names = [name for name in weights.index if name in closes.columns]
        if not names:
            continue
        start = closes.loc[current, names]
        end = closes.loc[following, names]
        period = (end / start.where(start > 0.0)) - 1.0
        usable = period.notna() & (weights[names] != 0.0)
        if not usable.any():
            continue
        normalised = weights[names][usable].abs()
        if normalised.sum() <= 0.0:
            continue
        normalised = normalised / normalised.sum()
        out[following] = float((normalised * period[usable]).sum())
    return pd.Series(out, dtype=float)


def equal_weight_universe_returns(
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    dates: list[pd.Timestamp],
) -> pd.Series:
    """The passive benchmark: hold every universe member equally, rebalanced on
    the strategy's own dates.

    Built on the strategy's calendar rather than a fixed monthly one so the two
    series cover identical holding periods. A benchmark measured over different
    windows is not a benchmark.
    """
    weights: dict[pd.Timestamp, pd.Series] = {}
    for date in dates:
        if date not in membership.index or date not in closes.index:
            continue
        members = [name for name in membership.columns[membership.loc[date].to_numpy()]
                   if name in closes.columns and np.isfinite(closes.loc[date, name])]
        if members:
            weights[date] = pd.Series(1.0 / len(members), index=members)
    return held_period_returns(closes, weights, dates)


def _annualise(period_returns: pd.Series, years: float) -> float:
    if period_returns.empty or years <= 0.0:
        return 0.0
    growth = float((1.0 + period_returns).prod())
    if growth <= 0.0:
        return -1.0
    return float(growth ** (1.0 / years) - 1.0)


def selection_excess(
    book: pd.Series,
    benchmark: pd.Series,
    *,
    years: float,
) -> ExcessReturn:
    """How much the selection added over holding the universe, and its t-statistic.

    Both series are inner-joined first: a period only counts when both the book
    and its benchmark have a return, so the difference is never taken across
    mismatched windows.
    """
    joined = pd.concat({"book": book, "benchmark": benchmark}, axis=1).dropna()
    if joined.empty or years <= 0.0:
        return ExcessReturn(0.0, 0.0, 0.0, 0.0, float("nan"), 0)

    excess = joined["book"] - joined["benchmark"]
    spread = float(excess.std(ddof=1)) if len(excess) > 1 else 0.0
    t_stat = (float(excess.mean()) / (spread / np.sqrt(len(excess)))
              if spread > 0.0 else float("nan"))
    book_annual = _annualise(joined["book"], years)
    benchmark_annual = _annualise(joined["benchmark"], years)
    return ExcessReturn(
        book_annual=book_annual,
        benchmark_annual=benchmark_annual,
        excess_annual=book_annual - benchmark_annual,
        mean_period_excess=float(excess.mean()),
        t_stat=float(t_stat),
        n_periods=len(excess),
    )
