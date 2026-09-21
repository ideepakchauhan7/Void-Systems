"""Beta estimation and an index-futures hedge leg for a long cash book.

A2 measured cross-sectional momentum and produced two families of cell, each
unreadable for its own reason. The `neutral` cells are the clean factor
construction and need stock borrow through SLB for weeks at a time, which is
thin outside the largest names -- the desk cannot run them. The `longonly` cells
are implementable and rank highest in the grid precisely BECAUSE they carry full
market beta, so their Sharpe is a statement about the post-2020 bull market at
least as much as about momentum.

Hedging the long book with a short index future fixes both at once. There is no
borrow to arrange, because a futures short is just a short futures position, and
the market component is removed rather than merely acknowledged. The cost is
6.10 bps a round trip against 22.70 for cash delivery, so the hedge is the
cheapest leg on the book.

WHY THE INDEX LEVEL IS AN ACCEPTABLE STAND-IN FOR THE FUTURE

The rolled futures series built from expired contracts covers 23 months; this
study needs eleven years. A1b re-ran six index cells on real rolled futures over
the window where both exist and found the proxy-versus-real difference averaged
-0.46 bps with NO systematic sign, individual cells scattering -5.17 to +5.15.
That is the empirical licence to use the index level here, and it is a licence
about the SIGN of the error, not its size: at these sample sizes the proxy is
unbiased but not precise, so a hedged result that lands within a few bps of a
threshold is not resolved by this data.

THE ROLL IS CHARGED, BECAUSE IT WOULD OTHERWISE BE FREE

A futures hedge held for a year is not one position; it is twelve, each closed
and reopened at expiry. Modelled as a single column of constant target notional
the backtester sees no turnover between rebalances and charges nothing, silently
omitting 12 x 6.10 = 73 bps of gross a year -- a material figure against the few
hundred bps of alpha the strategy is hoping for.

So the hedge is carried as TWO alternating columns, swapping at each rebalance.
Both track the same price series, so the hedge's return is continuous across the
swap, but the position path genuinely goes flat in one column and opens in the
other, and `_cost_of_turnover` charges both sides exactly as a real roll would
be charged. Nothing about the cost model needed changing to make this work,
which is the point: the roll is expressed as what it is rather than bolted on as
a correction term.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Six months of daily returns. Long enough that a single earnings jump does not
# dominate the estimate, short enough to track a name whose beta genuinely moves.
BETA_WINDOW_SESSIONS = 126

# A name must have traded most of the window before its beta is believed. At 60
# of 126 the first version of this admitted names present for under half the
# window, and because the index is masked to the name's own sessions, such a name
# is regressed against whatever the index happened to do on its sparse trading
# days. When those days are quiet the denominator collapses and the estimate
# explodes: the run that exposed this produced a book beta of 8.69, which would
# have shorted INR 434M of index futures against a INR 50M cash book.
MIN_BETA_SESSIONS = 100

# Estimates outside this are treated as measurement failures and DISCARDED, not
# clipped. A listed Indian equity does not have a beta of 8.7 against NIFTY; a
# number like that says the regression failed, and clipping it to the bound would
# keep asserting the name is extreme when the truth is that it is unknown.
# Discarded estimates fall back to DEFAULT_BETA like any other unestimable name.
MAX_ABS_BETA = 3.0

# Beta assumed for a name with too little history to estimate one. An equity's
# honest prior is one, and it errs toward over-hedging rather than leaving
# unhedged market exposure the study would then misread as alpha.
DEFAULT_BETA = 1.0

HEDGE_COLUMNS = ("__hedge_front__", "__hedge_back__")

HEDGE_MODES = ("beta", "unit")


def trailing_betas(
    closes: pd.DataFrame,
    index_close: pd.Series,
    *,
    window: int = BETA_WINDOW_SESSIONS,
    min_periods: int = MIN_BETA_SESSIONS,
    max_abs_beta: float = MAX_ABS_BETA,
) -> pd.DataFrame:
    """Rolling OLS beta of each name against the index, one column per name.

    Computed from rolling moments rather than `rolling().cov()` so the whole
    2,442-name panel is a handful of vectorised passes instead of a per-column
    loop.

    The index return is masked to each name's own observed sessions before the
    moments are taken. Without that, a name that did not trade on some sessions
    would have its own moments over one set of dates and the index's over a
    larger set, and the ratio of the two would not be a beta of anything. The
    mask makes every moment in the quotient share a denominator.

    That mask is also why `min_periods` has to be strict. A name observed on only
    half the window is regressed against whatever the index did on its sparse
    trading days, and if those days were quiet the denominator collapses and the
    estimate explodes. An estimate outside `max_abs_beta` is discarded on the same
    reasoning: it is a failed measurement, not a high-beta stock.

    Shifted one session on the way out, matching the convention `liquid_universe`
    uses: a quantity applied from date t is estimated from data through t-1. The
    close at t is strictly speaking known when the book is set at t's close, so
    this costs one session of staleness on a 126-session estimate and buys a
    single convention across the research code.
    """
    if closes.empty or index_close.empty:
        return pd.DataFrame(index=closes.index, columns=closes.columns, dtype=float)

    name_returns = closes.pct_change(fill_method=None)
    index_returns = index_close.reindex(closes.index).pct_change(fill_method=None)

    # The index return, blanked wherever this name has no return of its own.
    aligned_index = name_returns.mul(0.0).add(index_returns, axis=0)

    def rolling_mean(frame: pd.DataFrame) -> pd.DataFrame:
        return frame.rolling(window, min_periods=min_periods).mean()

    mean_name = rolling_mean(name_returns)
    mean_index = rolling_mean(aligned_index)
    mean_cross = rolling_mean(name_returns.mul(aligned_index))
    mean_index_squared = rolling_mean(aligned_index.pow(2))

    variance = mean_index_squared - mean_index.pow(2)
    covariance = mean_cross - mean_name.mul(mean_index)
    betas = covariance.div(variance.where(variance > 0.0))
    betas = betas.replace([np.inf, -np.inf], np.nan)
    return betas.where(betas.abs() <= max_abs_beta).shift(1)


def book_beta(
    weights: pd.Series,
    betas_row: pd.Series,
    *,
    default_beta: float = DEFAULT_BETA,
) -> float:
    """Weighted-average beta of a book, in units of the book's own gross.

    Names with no estimate take `default_beta` rather than dropping out. Dropping
    them would treat an unmeasured name as having no market exposure, which
    under-hedges precisely the young or illiquid names whose exposure is least
    understood.
    """
    if weights.empty:
        return 0.0
    held = weights[weights != 0.0]
    if held.empty:
        return 0.0
    estimates = betas_row.reindex(held.index).astype(float).fillna(default_beta)
    return float((held * estimates).sum())


def hedge_notional_schedule(
    positions: pd.DataFrame,
    betas: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    *,
    mode: str,
    default_beta: float = DEFAULT_BETA,
) -> dict[pd.Timestamp, float]:
    """Signed hedge notional to hold from each rebalance until the next.

    `beta` sizes the hedge at the book's estimated beta; `unit` shorts the book's
    gross one-for-one. The pair is a real hypothesis rather than a parameter
    sweep: a liquid long-only equity book has a beta near one, so whether the
    estimation is worth its own error is a question the data can answer.
    """
    if mode not in HEDGE_MODES:
        raise ValueError(f"mode must be one of {HEDGE_MODES}, got {mode!r}")

    schedule: dict[pd.Timestamp, float] = {}
    for date in rebalances:
        if date not in positions.index:
            continue
        row = positions.loc[date]
        gross = float(row.abs().sum())
        if gross <= 0.0:
            schedule[date] = 0.0
            continue
        if mode == "unit":
            exposure = 1.0
        else:
            betas_row = betas.loc[date] if date in betas.index else pd.Series(dtype=float)
            exposure = book_beta(row / gross, betas_row, default_beta=default_beta)
        schedule[date] = -exposure * gross
    return schedule


def hedge_positions(
    index: pd.DatetimeIndex,
    schedule: dict[pd.Timestamp, float],
    *,
    columns: tuple[str, str] = HEDGE_COLUMNS,
) -> pd.DataFrame:
    """The hedge as two alternating contract columns, held between rebalances.

    Alternating is what makes the roll cost real: at each rebalance the live
    column is closed and the other opened, so the turnover the cost model sees is
    twice the hedge notional -- exactly what closing one contract and opening the
    next actually costs. A single column would show zero turnover whenever the
    hedge size happened not to change, and charge nothing for a roll the desk
    would certainly pay for.
    """
    frame = pd.DataFrame(0.0, index=index, columns=list(columns))
    if not schedule:
        return frame

    dates = [date for date in sorted(schedule) if date in index]
    for slot, date in enumerate(dates):
        frame.loc[date, columns[slot % 2]] = schedule[date]

    # Hold each rebalance's hedge until the next replaces it. Only rebalance rows
    # are carried forward, so the flat column stays flat rather than inheriting
    # the value it held before the swap.
    held = frame.loc[frame.index.isin(dates)]
    return held.reindex(index).ffill().fillna(0.0)
