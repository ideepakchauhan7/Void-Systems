"""Rolled continuous futures series from expired-contract candles.

A futures strategy cannot be backtested on a single contract -- each one lives a
few months and dies -- so the contracts have to be stitched. Stitching is where
futures backtests usually acquire a fake edge, in one of two ways.

THE ROLL GAP

Two contracts on the same underlying trade at different prices, because the far
one carries more cost of carry. Splicing their prices end to end therefore
manufactures a return on the roll date that no position ever earned. Worse, that
return has a systematic sign, so a directional strategy picks it up as a
persistent edge.

The fix here is not to price-adjust but to never compute a return across a roll
at all. Every return is measured within one contract, and the continuous series
is rebuilt from those returns. Roll dates then contribute the return of whichever
contract was actually held, which is the only return a book could have earned.

THE OVERNIGHT SEGMENT NEEDS THE SAME CARE

A1 splits each session into close->open and open->close. On a roll date the
previous close belongs to the OLD contract and today's open to the NEW one, so
the naive overnight return is a basis difference wearing a market move's
clothing. Because contracts overlap in trading -- the next month is quoted long
before the current one expires -- the new contract has its own previous close,
and that is what gets used.

WHY THE ROLL RULE IS FIXED AND DATED

Rolling on "whichever contract had more volume" reads the future: you cannot
know at today's open which contract will end the day more liquid. The rule here
is a fixed number of sessions before expiry, decided in advance, and the roll
dates are recorded on the output so a result can be checked against them.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Sessions before expiry at which the book moves to the next contract. Liquidity
# has migrated well before the final session, and holding into expiry invites
# settlement effects that have nothing to do with the signal.
DEFAULT_ROLL_BUFFER_SESSIONS = 3


@dataclass(frozen=True)
class ContractBars:
    """One expired contract's daily bars, indexed by session date."""
    instrument_key: str
    expiry: pd.Timestamp
    bars: pd.DataFrame          # columns: open, high, low, close, volume

    def __post_init__(self) -> None:
        # A contract quotes once per session. A duplicated date turns every
        # `bars.loc[date, col]` into a Series and the arithmetic below silently
        # stops being scalar, so the invariant is enforced where the data enters
        # rather than trusted.
        if not self.bars.empty and self.bars.index.has_duplicates:
            object.__setattr__(
                self, "bars", self.bars[~self.bars.index.duplicated(keep="first")])


def select_active_contract(
    contracts: list[ContractBars],
    roll_buffer_sessions: int = DEFAULT_ROLL_BUFFER_SESSIONS,
) -> pd.Series:
    """Which contract is held on each session.

    The nearest contract whose expiry is still more than `roll_buffer_sessions`
    sessions away. Purely a function of the calendar and the buffer, both known
    in advance, so nothing here can read the future.
    """
    if not contracts:
        return pd.Series(dtype=object)

    ordered = sorted(contracts, key=lambda c: c.expiry)
    sessions = sorted({d for c in ordered for d in c.bars.index})
    if not sessions:
        return pd.Series(dtype=object)
    session_index = {d: i for i, d in enumerate(sessions)}

    # A contract is eligible on a session if it trades then and its expiry is at
    # least `roll_buffer_sessions` sessions ahead.
    active: dict[pd.Timestamp, str] = {}
    for date in sessions:
        here = session_index[date]
        for contract in ordered:
            if date not in contract.bars.index:
                continue
            expiry_position = session_index.get(contract.expiry)
            if expiry_position is None:
                # Expiry itself may not be a session in this data; approximate by
                # counting sessions that fall on or before it.
                expiry_position = sum(1 for d in sessions if d <= contract.expiry) - 1
            if expiry_position - here >= roll_buffer_sessions:
                active[date] = contract.instrument_key
                break
    return pd.Series(active, name="instrument_key").sort_index()


def continuous_series(
    contracts: list[ContractBars],
    roll_buffer_sessions: int = DEFAULT_ROLL_BUFFER_SESSIONS,
    base_price: float = 100.0,
) -> pd.DataFrame:
    """Synthetic continuous open/close series with no roll artifact.

    Both segment returns are taken from the SAME contract on every session --
    the overnight one against that contract's own previous close, not the
    outgoing contract's -- and the price series is rebuilt from them. The levels
    are therefore synthetic and mean nothing on their own; the returns are exact
    and are all a backtest uses. `roll` marks the sessions where the held
    contract changed.
    """
    active = select_active_contract(contracts, roll_buffer_sessions)
    if active.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "roll"])

    by_key = {c.instrument_key: c.bars for c in contracts}
    rows: list[dict[str, float]] = []
    price = float(base_price)
    previous_key: str | None = None

    for date, key in active.items():
        bars = by_key[key]
        row = bars.loc[date]
        earlier = bars.index[bars.index < date]
        if earlier.empty:
            # No prior close in this contract: no overnight return can be formed,
            # so the session opens flat rather than inventing one.
            overnight = 0.0
        else:
            previous_close = float(bars.loc[earlier[-1], "close"])
            overnight = float(row["open"]) / previous_close - 1.0 if previous_close > 0 else 0.0
        intraday = float(row["close"]) / float(row["open"]) - 1.0 if float(row["open"]) > 0 else 0.0

        open_price = price * (1.0 + overnight)
        close_price = open_price * (1.0 + intraday)
        rows.append({
            "ts": date,
            "open": open_price,
            "close": close_price,
            "high": max(open_price, close_price),
            "low": min(open_price, close_price),
            "volume": float(row.get("volume", 0.0)),
            "roll": previous_key is not None and key != previous_key,
        })
        price = close_price
        previous_key = key

    frame = pd.DataFrame(rows).set_index("ts").sort_index()
    frame.index.name = None
    return frame


def session_dates(index: pd.Index) -> pd.Index:
    """The session each bar belongs to. Identity for a daily index."""
    return pd.DatetimeIndex(index).normalize()


def continuous_minute_series(
    contracts: list[ContractBars],
    roll_buffer_sessions: int = DEFAULT_ROLL_BUFFER_SESSIONS,
    base_price: float = 100.0,
) -> pd.DataFrame:
    """The same no-roll-artifact construction, for intraday bars.

    `continuous_series` CANNOT be reused: it decomposes each row into an overnight
    and an intraday segment, which is only meaningful when a row IS a session. Fed
    a minute index it would treat every minute as a session and read 375 overnight
    gaps a day.

    The invariant that matters is unchanged and is the whole point: **every return
    is measured between two bars OF THE SAME CONTRACT**, so no return is ever taken
    across a roll. Here that is a plain bar-to-bar close return, which subsumes the
    daily version's special handling of the overnight segment -- the first bar of a
    session is compared against the previous session's last bar in the SAME
    contract, and contracts overlap in trading, so that bar exists.

    Rolls happen at a SESSION boundary, never mid-session. Switching contracts at
    11:04 would be a rule no desk runs and would put a basis difference inside the
    session it was trying to avoid.

    The rebuilt levels are synthetic, as in the daily version. Each bar's own
    open/high/low are rescaled by the same factor as its close, so the intrabar
    shape survives exactly while the level means nothing on its own.
    """
    if not contracts:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "roll"])

    # Roll on session dates, then map each bar to its session's contract.
    session_view = [
        ContractBars(instrument_key=c.instrument_key, expiry=c.expiry,
                     bars=c.bars.groupby(session_dates(c.bars.index)).last())
        for c in contracts if not c.bars.empty
    ]
    active = select_active_contract(session_view, roll_buffer_sessions)
    if active.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "roll"])

    by_key = {c.instrument_key: c.bars for c in contracts}
    rows: list[dict[str, object]] = []
    price = float(base_price)
    previous_key: str | None = None

    for session, key in active.items():
        bars = by_key[key]
        stamps = pd.DatetimeIndex(bars.index)
        in_session = bars[session_dates(stamps) == session]
        if in_session.empty:
            continue
        rolled = previous_key is not None and key != previous_key

        has_oi = "oi" in bars.columns
        for timestamp, bar in in_session.iterrows():
            earlier = bars.index[bars.index < timestamp]
            oi_change = 0.0
            if earlier.empty:
                # No prior bar in THIS contract, so no return can be formed without
                # inventing one. The bar is carried flat instead.
                step = 0.0
            else:
                previous = bars.loc[earlier[-1]]
                previous_close = float(previous["close"])
                step = (float(bar["close"]) / previous_close - 1.0) if previous_close > 0 else 0.0
                # Same-contract rule as the return: OI across a roll would be the
                # new contract's whole open interest counted as fresh positioning.
                if has_oi:
                    oi_change = float(bar["oi"]) - float(previous["oi"])

            close_price = price * (1.0 + step)
            raw_close = float(bar["close"])
            scale = (close_price / raw_close) if raw_close > 0 else 0.0
            rows.append({
                "ts": timestamp,
                "open": float(bar["open"]) * scale,
                "high": float(bar["high"]) * scale,
                "low": float(bar["low"]) * scale,
                "close": close_price,
                "volume": float(bar.get("volume", 0.0)),
                "oi": float(bar["oi"]) if has_oi else 0.0,
                "oi_change": oi_change,
                # Marked on the session's FIRST bar only: the roll is one event, and
                # flagging all 375 bars would make roll counts meaningless.
                "roll": rolled and timestamp == in_session.index[0],
            })
            price = close_price

        previous_key = key

    frame = pd.DataFrame(rows).set_index("ts").sort_index()
    frame.index.name = None
    return frame


def roll_diagnostics(contracts: list[ContractBars], series: pd.DataFrame) -> dict[str, object]:
    """What the roll cost and how often it happened.

    The basis jump is reported rather than smoothed away: it is the return a
    naive splice WOULD have manufactured, and seeing it is the check that this
    construction avoided it.
    """
    rolls = series.index[series["roll"].to_numpy()] if "roll" in series else []
    return {
        "contracts": len(contracts),
        "sessions": int(len(series)),
        "rolls": int(len(rolls)),
        "first_session": str(series.index[0].date()) if len(series) else None,
        "last_session": str(series.index[-1].date()) if len(series) else None,
        "roll_dates": [str(d.date()) for d in rolls],
    }


def naive_splice_bias_bps(contracts: list[ContractBars], roll_buffer_sessions: int = DEFAULT_ROLL_BUFFER_SESSIONS) -> float:
    """Mean return per roll that end-to-end price splicing would invent.

    Reported so the size of the avoided error is on record. A desk that spliced
    naively would book this on every roll with a systematic sign, which is
    exactly how a futures backtest acquires an edge nobody could trade.
    """
    active = select_active_contract(contracts, roll_buffer_sessions)
    if active.empty:
        return 0.0
    by_key = {c.instrument_key: c.bars for c in contracts}
    dates = list(active.index)
    jumps: list[float] = []
    for i in range(1, len(dates)):
        previous_key, key = active.iloc[i - 1], active.iloc[i]
        if previous_key == key:
            continue
        old_close = float(by_key[previous_key].loc[dates[i - 1], "close"])
        new_open = float(by_key[key].loc[dates[i], "open"])
        if old_close > 0:
            jumps.append(new_open / old_close - 1.0)
    return float(np.mean(jumps) * 1e4) if jumps else 0.0
