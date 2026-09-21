"""Cross-sectional short-term reversal, held on the intraday segment only.

The economic prior is liquidity provision. A name that gapped down against its
peers overnight, or sold off hardest yesterday, has often been pushed there by
someone who needed to trade rather than by news about that name. Taking the
other side of that pressure and giving it back by the close is one of the
oldest equity effects there is, and it is documented in Indian equities with a
liquidity interaction (Momentum, reversals and liquidity: Indian evidence).

THREE DESIGN CHOICES, ALL FORCED BY WHAT A1 MEASURED
-----------------------------------------------------
* HELD INTRADAY, NEVER OVERNIGHT. Open to close and flat by the bell. That is
  what makes this a 4.00 bps round trip instead of the 22.70 bps delivery
  schedule a carried position pays, and A1 established that the delivery floor
  alone is enough to kill a cash strategy. It also makes the short leg legal
  without stock borrow: an intraday short squared off before the close needs no
  SLB arrangement, a carried one does.

* DOLLAR-NEUTRAL BY CONSTRUCTION. A1's `revert` cell took the raw sign of each
  name's move and was therefore a disguised market bet whenever the cross-section
  leaned one way. Here the long side and the short side are each normalised to
  half the gross book, so the net is zero every session and the return is the
  spread between losers and winners rather than the market's drift.

* RANKED, NOT SIGNED. A1 used sign(return), which throws away magnitude and
  treats a name that fell 5 bps the same as one that fell 500. All three
  constructions here use the size or the order of the move.

WHAT THE SIGNAL MAY READ
------------------------
Positions go on at the OPEN, so the ranking variable may use everything through
that opening print and nothing after it. `overnight` reads the gap the strategy
is about to fade; `ret1d` and `ret5d` read closed sessions strictly before
today. Nothing here reads today's close, which is the price the position exits
at -- that would be the whole edge, fabricated.

Every variable is a RETURN, never a price level, because Upstox candles are
back-adjusted and a level-keyed rule would inherit lookahead from the
adjustment.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from data.research.overnight_signal import decision_rows, is_open_row

SIGNALS = ("overnight", "ret1d", "ret5d")
CONSTRUCTIONS = ("zscore", "rank", "quintile")

# Below this many listed names the cross-section is too thin to rank into two
# sides, and the book sits out the session rather than concentrating.
MIN_NAMES = 10

# Fraction of the cross-section taken on each side by the `quintile` construction.
TAIL_FRACTION = 0.2


@dataclass(frozen=True)
class ReversalParams:
    signal: str = "overnight"
    construction: str = "zscore"
    gross_notional: float = 50_000_000.0
    # Lowered only for the minute-bar universe, which has 8 names rather than 50.
    # A thinner cross-section is a weaker test, not a better one -- it is
    # tolerated there because the question is whether the effect survives a
    # delayed entry, not how large the effect is.
    min_names: int = MIN_NAMES

    def __post_init__(self) -> None:
        if self.signal not in SIGNALS:
            raise ValueError(f"signal must be one of {SIGNALS}, got {self.signal!r}")
        if self.construction not in CONSTRUCTIONS:
            raise ValueError(f"construction must be one of {CONSTRUCTIONS}, got {self.construction!r}")


def session_closes(prices: pd.DataFrame) -> pd.DataFrame:
    """The close of each session, re-indexed by session date."""
    closes = prices.loc[~is_open_row(prices.index)]
    return closes.set_axis(closes.index.normalize())


def ranking_variable(prices: pd.DataFrame, signal: str) -> pd.DataFrame:
    """The per-name quantity the cross-section is ranked on, aligned to the full
    interleaved index and defined only on the open rows where a trade is decided.

    `ret1d` and `ret5d` are deliberately lagged a session. A k-session return
    measured through session d's close is not knowable at session d's OPEN, so
    the value offered at session d is the one ending at d-1's close. Skipping
    that shift is the most natural way to give this strategy a whole session of
    hindsight.
    """
    if signal not in SIGNALS:
        raise ValueError(f"signal must be one of {SIGNALS}, got {signal!r}")

    opens = is_open_row(prices.index)
    frame = pd.DataFrame(np.nan, index=prices.index, columns=prices.columns)

    if signal == "overnight":
        # close[t-1] -> open[t]: complete exactly at the price being traded.
        frame.loc[opens] = prices.pct_change(fill_method=None).loc[opens]
        return frame

    lookback = 1 if signal == "ret1d" else 5
    by_session = session_closes(prices).pct_change(lookback, fill_method=None).shift(1)
    open_rows = prices.index[opens]
    frame.loc[opens] = by_session.reindex(open_rows.normalize()).to_numpy()
    return frame


def cross_sectional_weights(
    signal_row: pd.Series,
    construction: str,
    *,
    min_names: int = MIN_NAMES,
    direction: float = -1.0,
) -> pd.Series:
    """Signal values for one session -> portfolio weights summing to zero.

    The long side is normalised to +0.5 and the short side to -0.5 independently,
    so the book is exactly dollar-neutral and exactly one unit gross regardless of
    how lopsided the signal distribution happens to be that day. Normalising by
    the sum of absolute weights instead would let a skewed session run net long
    without anyone noticing.

    `direction` is -1 for reversal (buy what fell) and +1 for momentum (buy what
    rose). It defaults to reversal because that is what this module is for; the
    momentum study passes +1 rather than pre-negating its signal, so the sign it
    intends is legible at the call site instead of hidden in an argument.
    """
    values = signal_row.dropna()
    weights = pd.Series(0.0, index=signal_row.index)
    if values.size < max(2, min_names):
        return weights

    if construction == "zscore":
        spread = float(values.std(ddof=1))
        if not np.isfinite(spread) or spread <= 0.0:
            return weights
        raw = direction * (values - values.mean()) / spread
    elif construction == "rank":
        ranks = values.rank()
        raw = direction * (ranks - ranks.mean())
    elif construction == "quintile":
        take = max(1, int(round(values.size * TAIL_FRACTION)))
        ordered = values.sort_values()
        raw = pd.Series(0.0, index=values.index)
        raw.loc[ordered.index[:take]] = -direction   # bottom tail
        raw.loc[ordered.index[-take:]] = direction   # top tail
    else:
        raise ValueError(f"construction must be one of {CONSTRUCTIONS}, got {construction!r}")

    longs, shorts = raw[raw > 0], raw[raw < 0]
    if longs.empty or shorts.empty:
        return weights  # cannot be neutral with only one side
    # `shorts` is already negative, so dividing by its absolute sum and scaling
    # by +0.5 lands the short side at exactly -0.5. Negating here as well would
    # flip it long and quietly produce a 100% net-long "market-neutral" book.
    weights.loc[longs.index] = longs / longs.sum() * 0.5
    weights.loc[shorts.index] = shorts / shorts.abs().sum() * 0.5
    return weights


def reversal_positions(prices: pd.DataFrame, params: ReversalParams) -> pd.DataFrame:
    """Target notional. Non-zero on open rows, flat on close rows, which is what
    makes the hold exactly one intraday segment."""
    positions = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)
    if prices.empty or prices.shape[1] == 0:
        return positions

    signal = ranking_variable(prices, params.signal)
    trade_on = decision_rows(prices.index, "intraday")
    available = prices.notna()

    for row in prices.index[trade_on]:
        candidates = signal.loc[row].where(available.loc[row])
        weights = cross_sectional_weights(candidates, params.construction, min_names=params.min_names)
        if weights.abs().sum() > 0.0:
            positions.loc[row] = weights * params.gross_notional
    return positions


def make_reversal_signal(params: ReversalParams):
    """Builds a signal_fn for run_purged_walk_forward.

    Like the overnight rules, nothing here is fitted -- the cross-section is
    re-ranked from scratch each session and no parameter carries across the
    train/test boundary. Train-versus-test Sharpe therefore measures regime
    stability rather than overfitting.
    """

    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        return reversal_positions(frame, params)

    return signal_fn


def relative_log_price(prices: pd.DataFrame) -> pd.DataFrame:
    """Each name's log price against the cross-sectional mean, sampled once per
    session at the open.

    This, and not the return series, is the thing whose decay the half-life gate
    should be measuring. A reversal strategy's premise is that a name's price
    RELATIVE to its peers is stationary and pulls back; the return series that
    premise implies has negative autocorrelation and no exponential half-life at
    all, so feeding returns to an AR(1) half-life is a category error that can
    only ever report None. Reported per name; the caller aggregates.
    """
    opens = prices.loc[is_open_row(prices.index)]
    logs = np.log(opens.where(opens > 0))
    return logs.sub(logs.mean(axis=1), axis=0)
