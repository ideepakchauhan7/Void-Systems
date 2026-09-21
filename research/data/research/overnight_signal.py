"""Overnight / intraday return decomposition for the bar backtester.

A daily bar is not one return, it is two: close -> open (the overnight segment,
when the exchange is shut and news accumulates against a book nobody can trade)
and open -> close (the intraday segment, when it can). They are driven by
different things and there is no reason for them to have the same mean, variance,
or autocorrelation. Bhat (Journal of Futures Markets, 2024) reports exactly that
asymmetry in Indian index options -- positive overnight returns against negative
intraday ones -- and the cash-equity analogue is documented in many markets.

The whole study runs on the daily lake the desk already holds, which is what
makes it worth doing first: no new pipeline, no new vendor, no waiting.

HOW THE DECOMPOSITION IS EXPRESSED
----------------------------------
Rather than write a second backtester that understands two prices per day, the
panel is INTERLEAVED into one price series with two rows per session -- the open
stamped at 09:15 and the close at 15:30. Consecutive returns then alternate by
construction:

    returns at an OPEN row   = open[t] / close[t-1] - 1   (overnight segment)
    returns at a CLOSE row   = close[t] / open[t]   - 1   (intraday segment)

`run_backtest` already earns bar t's position over bar t+1's return, so a
position placed on a CLOSE row is held across the night, and one placed on an
OPEN row is held through the day. Nothing in the engine changes, the t -> t+1
discipline is inherited rather than reimplemented, and `extract_trades` counts
exactly one flat-to-flat round trip per segment held.

TWO THINGS THIS DELIBERATELY DOES NOT HIDE
------------------------------------------
* MARKET-ON-CLOSE / MARKET-ON-OPEN EXECUTION. The rule conditions on the same
  print it transacts at: an overnight trade is decided by the day's intraday
  return, which is only complete AT the closing price it then pays. That is the
  standard convention and it is what a closing-auction order actually does, but
  it is optimistic by roughly the cost of being early, and the slippage charge
  is the only thing standing in for it. No return that postdates the
  transaction price is ever used, so this is an execution assumption, not
  lookahead.

* OVERNIGHT EQUITY IS A DELIVERY TRADE. Carrying cash equity across the close
  leaves intraday STT rates behind and pays the delivery schedule -- 22.70 bps
  round trip against 4.00. That single fact, not the strength of the signal, is
  what most likely decides the cash cells, and the caller must pass the right
  InstrumentClass for it to be charged.

Positions are scale-invariant: every rule is a function of segment RETURNS and
never of an absolute price level, which matters because Upstox candles are
back-adjusted and a level-keyed rule would inherit lookahead from the
adjustment.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import numpy as np
import pandas as pd


# NSE equity session. The two segments a daily bar decomposes into, in market
# minutes: 09:15 -> 15:30 is 375, and the remaining 1,065 of the calendar day is
# the overnight gap. A weekend or holiday stretches the overnight segment without
# changing the trade, so 1,065 is the modal figure rather than the mean.
SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)

INTRADAY_SEGMENT_MINUTES = 375.0
OVERNIGHT_SEGMENT_MINUTES = 1065.0
DAILY_CYCLE_MINUTES = INTRADAY_SEGMENT_MINUTES + OVERNIGHT_SEGMENT_MINUTES

# Two rows per session, so a year of the interleaved panel is twice a year of
# sessions. Annualising the interleaved series at this rate recovers exactly the
# once-a-day Sharpe: half the bars are structurally flat, which divides the mean
# by two and the standard deviation by root two, and the surviving root-two is
# absorbed by 504 rather than 252 under the square root.
BARS_PER_YEAR = 504.0

SEGMENTS = ("overnight", "intraday")
RULES = ("uncond", "revert", "momo")


def interleave_open_close(
    daily: dict[str, pd.DataFrame],
    *,
    min_instruments: int = 1,
) -> pd.DataFrame:
    """Alternating open/close price panel, outer-joined across instruments.

    Outer, unlike `align_closes`, and the difference is not stylistic. A PAIR
    needs every leg to print or the trade cannot be put on, so an inner join is
    correct there. A BASKET does not: it trades whatever was listed that session,
    and demanding all 50 names truncates the panel to the newest member's
    history. On today's NIFTY 50 that member listed in August 2023, so the inner
    join silently discards eight of the eleven years in the lake -- survivorship
    reaching backwards and deleting the sample rather than flattering it.

    Absent names are left as NaN and carry no position, so nothing is
    forward-filled and no price the strategy could not have transacted at is ever
    invented. `min_instruments` drops sessions too thin to call a basket.

    Note what this does and does not fix. The panel now spans every name's real
    listed life, but the UNIVERSE is still today's index, so names that were
    dropped from it are missing entirely. That is the selection half of
    survivorship and it is untouched here -- which is why every cell in the study
    still reports point_in_time_data as False.

    Both halves of a session must survive together, so the alternation is never
    broken. A single missing open would otherwise put two consecutive close rows
    side by side and silently turn one overnight return into a close-to-close
    one, which is precisely the conflation this module exists to undo.

    Sessions are deduplicated by DATE, not by timestamp. The daily lake was
    backfilled in decade chunks that disagree about how to stamp a daily candle
    -- the older chunk uses the session open (09:15), the newer uses midnight --
    so every instrument spanning the boundary carries the same session twice
    under two labels. Deduplicating on the raw timestamp keeps both, and a
    session appearing twice would put two opens in a row and break the
    alternation. One bar per session is the defining property of a daily frame,
    so it is enforced here rather than assumed.
    """
    columns: dict[str, pd.Series] = {}
    for name, frame in daily.items():
        if frame.empty or "open" not in frame or "close" not in frame:
            continue
        frame = frame.sort_index()
        dates = frame.index.normalize()
        keep_first = ~dates.duplicated(keep="first")
        frame, dates = frame[keep_first], dates[keep_first]
        opens = pd.Series(
            frame["open"].to_numpy(dtype=float),
            index=dates + pd.Timedelta(hours=SESSION_OPEN.hour, minutes=SESSION_OPEN.minute),
        )
        closes = pd.Series(
            frame["close"].to_numpy(dtype=float),
            index=dates + pd.Timedelta(hours=SESSION_CLOSE.hour, minutes=SESSION_CLOSE.minute),
        )
        columns[name] = pd.concat([opens, closes]).sort_index()

    if not columns:
        return pd.DataFrame()

    panel = pd.DataFrame(columns).sort_index()
    panel = panel.replace([np.inf, -np.inf], np.nan)
    panel = panel[panel.notna().sum(axis=1) >= max(1, min_instruments)]
    # A row whose partner was dropped would break the alternation, so drop both
    # halves of any session that no longer has two.
    sessions = panel.index.normalize()
    keep = np.asarray(sessions.map(sessions.value_counts()) == 2)
    return panel[keep]


def is_open_row(index: pd.DatetimeIndex) -> np.ndarray:
    """True where the row carries a session's opening price."""
    return np.asarray(index.time == SESSION_OPEN)


def decision_rows(index: pd.DatetimeIndex, segment: str) -> np.ndarray:
    """Rows on which a trade in `segment` is entered.

    An overnight position is put on at the close and an intraday one at the open
    -- the row BEFORE the segment being captured, because the engine earns a
    position over the following bar's return.
    """
    if segment not in SEGMENTS:
        raise ValueError(f"segment must be one of {SEGMENTS}, got {segment!r}")
    opens = is_open_row(index)
    return opens if segment == "intraday" else ~opens


def segment_minutes(segment: str) -> float:
    if segment not in SEGMENTS:
        raise ValueError(f"segment must be one of {SEGMENTS}, got {segment!r}")
    return INTRADAY_SEGMENT_MINUTES if segment == "intraday" else OVERNIGHT_SEGMENT_MINUTES


@dataclass(frozen=True)
class SegmentParams:
    segment: str = "overnight"          # which half of the day to hold
    rule: str = "uncond"                # uncond | revert | momo
    gross_notional: float = 1_000_000.0

    def __post_init__(self) -> None:
        if self.segment not in SEGMENTS:
            raise ValueError(f"segment must be one of {SEGMENTS}, got {self.segment!r}")
        if self.rule not in RULES:
            raise ValueError(f"rule must be one of {RULES}, got {self.rule!r}")


def conditioning_series(prices: pd.DataFrame, segment: str) -> pd.Series:
    """The segment return the rule reads, equal-weighted across the panel.

    Sampled once per session -- an overnight rule reads that day's intraday
    return, an intraday rule reads the night just ended -- so one lag of this
    series is one full daily cycle, not one interleaved bar. Callers converting a
    half-life into minutes must scale by DAILY_CYCLE_MINUTES for that reason.

    Reported as a property of the signal for the half-life gate. It is computed
    over whatever frame it is handed and never used to generate positions, so it
    cannot leak into them.
    """
    if prices.empty:
        return pd.Series(dtype=float)
    returns = prices.pct_change(fill_method=None)
    rows = decision_rows(prices.index, segment)
    return returns.loc[rows].mean(axis=1).dropna()


def segment_positions(prices: pd.DataFrame, params: SegmentParams) -> pd.DataFrame:
    """Target notional for one cell of the grid.

    `uncond` is a pure directional hold of the segment and carries full market
    beta -- it is in the grid because leaving it out would be choosing which
    hypotheses to count, not because it is market-neutral. `revert` and `momo`
    take the opposite and same sign as the immediately preceding segment; they
    are cross-sectionally signed per name but NOT demeaned, so they retain
    whatever net exposure the cross-section happens to carry that day.
    """
    empty = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)
    if prices.empty or prices.shape[1] == 0:
        return empty

    available = prices.notna()
    if params.rule == "uncond":
        direction = available.astype(float)
    else:
        # The return on a decision row ends AT that row's transaction price, so
        # this reads only information already realised when the order is sent.
        signs = np.sign(prices.pct_change(fill_method=None))
        direction = (signs if params.rule == "momo" else -signs).fillna(0.0)
    direction = direction.where(available, 0.0)

    # Equal notional across the names actually listed that session, so gross
    # exposure is identical whether 45 names have printed or 50 -- otherwise the
    # book would quietly shrink in the early years, when fewer of today's index
    # members existed, and the PnL would be scaled by listing history.
    tradable = available.sum(axis=1).replace(0, np.nan)
    positions = direction.mul(params.gross_notional / tradable, axis=0).fillna(0.0)
    positions.loc[~decision_rows(prices.index, params.segment), :] = 0.0
    return positions


def make_segment_signal(params: SegmentParams):
    """Builds a signal_fn for run_purged_walk_forward.

    The training frame is accepted and ignored: these rules have no estimated
    parameters, so there is nothing to fit and nothing that could leak. The
    consequence for the walk-forward is worth stating plainly -- train-versus-test
    Sharpe here measures REGIME STABILITY, not overfitting, because no parameter
    ever saw the training window. A decay gate failure means the effect stopped
    working, not that the model was over-tuned.
    """

    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        return segment_positions(frame, params)

    return signal_fn
