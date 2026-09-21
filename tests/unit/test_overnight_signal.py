from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.bar_backtester import run_backtest
from data.research.india_costs import InstrumentClass
from data.research.overnight_signal import (
    DAILY_CYCLE_MINUTES,
    SegmentParams,
    conditioning_series,
    decision_rows,
    interleave_open_close,
    is_open_row,
    segment_minutes,
    segment_positions,
)

IST = "Asia/Kolkata"


def daily_frame(opens: list[float], closes: list[float], *, start: str = "2024-01-01") -> pd.DataFrame:
    """One row per session at midnight IST, matching how the lake stores daily bars."""
    index = pd.date_range(start, periods=len(opens), freq="D", tz=IST)
    return pd.DataFrame(
        {
            "open": opens,
            "close": closes,
            "high": np.maximum(opens, closes),
            "low": np.minimum(opens, closes),
            "volume": [1_000_000.0] * len(opens),
        },
        index=index,
    )


def split_day_series(n: int, overnight: float, intraday: float, first_open: float = 100.0):
    """Prices whose overnight and intraday segments have KNOWN, distinct returns."""
    opens, closes = [], []
    price = first_open
    for _ in range(n):
        opens.append(price)
        close = price * (1.0 + intraday)
        closes.append(close)
        price = close * (1.0 + overnight)
    return opens, closes


# --------------------------------------------------------------------------
# interleaving
# --------------------------------------------------------------------------


def test_interleave_alternates_open_and_close_rows() -> None:
    frame = daily_frame([100.0, 101.0, 102.0], [100.5, 101.5, 102.5])
    panel = interleave_open_close({"A": frame})

    assert len(panel) == 6
    assert list(is_open_row(panel.index)) == [True, False, True, False, True, False]
    assert list(panel["A"]) == [100.0, 100.5, 101.0, 101.5, 102.0, 102.5]


def test_interleaved_returns_recover_each_segment_exactly() -> None:
    """The property the whole module rests on: consecutive returns of the
    interleaved panel alternate overnight, intraday, overnight, ..."""
    opens, closes = split_day_series(6, overnight=0.004, intraday=-0.002)
    panel = interleave_open_close({"A": daily_frame(opens, closes)})
    returns = panel["A"].pct_change()

    at_open = returns[is_open_row(panel.index)].dropna()
    at_close = returns[~is_open_row(panel.index)].dropna()

    assert np.allclose(at_open.to_numpy(), 0.004)   # close -> next open
    assert np.allclose(at_close.to_numpy(), -0.002)  # open -> same close


def test_a_name_missing_one_half_sits_out_rather_than_voiding_the_session() -> None:
    """B has no open on the middle session. The session still happens for A, so
    it stays -- but B must hold nothing across it, because the only return the
    engine could compute for B there is a close-to-close one, which is exactly
    the conflation this module exists to undo."""
    good = daily_frame([100.0, 101.0, 102.0], [100.5, 101.5, 102.5])
    partial = good.copy()
    partial.iloc[1, partial.columns.get_loc("open")] = np.nan

    panel = interleave_open_close({"A": good, "B": partial}, min_instruments=1)

    assert list(is_open_row(panel.index)) == [True, False, True, False, True, False]
    assert bool(panel["B"].isna().iloc[2])

    intraday = segment_positions(panel, SegmentParams(segment="intraday", rule="uncond"))
    assert intraday.iloc[2]["B"] == 0.0   # no open price, no intraday position
    assert intraday.iloc[2]["A"] != 0.0   # A trades the session normally


def test_a_session_no_instrument_opened_is_dropped_entirely() -> None:
    """With no open row at all the panel would hold two consecutive closes and
    the alternation would break."""
    frame = daily_frame([100.0, np.nan, 102.0], [100.5, 101.5, 102.5])

    panel = interleave_open_close({"A": frame}, min_instruments=1)

    assert list(is_open_row(panel.index)) == [True, False, True, False]
    assert list(panel["A"]) == [100.0, 100.5, 102.0, 102.5]


def test_a_session_stamped_twice_collapses_to_one() -> None:
    """The daily lake stamps pre-2016 candles at 09:15 and later ones at
    midnight, so instruments spanning that boundary carry one session under two
    timestamps. Keeping both would put two opens in a row and break the
    alternation the decomposition depends on."""
    frame = daily_frame([100.0, 101.0], [100.5, 101.5])
    restamped = frame.iloc[[0]].copy()
    restamped.index = restamped.index + pd.Timedelta(hours=9, minutes=15)
    doubled = pd.concat([frame, restamped]).sort_index()
    assert len(doubled) == 3

    panel = interleave_open_close({"A": doubled})

    assert len(panel) == 4
    assert list(is_open_row(panel.index)) == [True, False, True, False]
    assert list(panel["A"]) == [100.0, 100.5, 101.0, 101.5]


def test_empty_input_yields_empty_panel() -> None:
    assert interleave_open_close({}).empty
    assert interleave_open_close({"A": pd.DataFrame()}).empty


# --------------------------------------------------------------------------
# decision rows
# --------------------------------------------------------------------------


def test_overnight_decides_at_the_close_and_intraday_at_the_open() -> None:
    panel = interleave_open_close({"A": daily_frame([100.0, 101.0], [100.5, 101.5])})

    assert list(decision_rows(panel.index, "overnight")) == [False, True, False, True]
    assert list(decision_rows(panel.index, "intraday")) == [True, False, True, False]


def test_unknown_segment_is_rejected() -> None:
    panel = interleave_open_close({"A": daily_frame([100.0], [100.5])})
    with pytest.raises(ValueError):
        decision_rows(panel.index, "weekly")
    with pytest.raises(ValueError):
        segment_minutes("weekly")
    with pytest.raises(ValueError):
        SegmentParams(segment="weekly")
    with pytest.raises(ValueError):
        SegmentParams(rule="fade")


# --------------------------------------------------------------------------
# positions
# --------------------------------------------------------------------------


def test_positions_are_flat_outside_the_traded_segment() -> None:
    opens, closes = split_day_series(4, overnight=0.003, intraday=0.001)
    panel = interleave_open_close({"A": daily_frame(opens, closes)})

    positions = segment_positions(panel, SegmentParams(segment="overnight", rule="uncond"))
    assert (positions.loc[is_open_row(panel.index)].to_numpy() == 0.0).all()
    assert (positions.loc[~is_open_row(panel.index)].to_numpy() > 0.0).all()


def test_revert_takes_the_opposite_sign_of_the_preceding_segment() -> None:
    # Intraday returns alternate up, down, up, down; an overnight `revert` rule
    # reads each day's intraday move and takes the other side into the night.
    opens = [100.0, 100.0, 100.0, 100.0]
    closes = [101.0, 99.0, 101.0, 99.0]
    panel = interleave_open_close({"A": daily_frame(opens, closes)})

    positions = segment_positions(panel, SegmentParams(segment="overnight", rule="revert"))
    held = positions.loc[decision_rows(panel.index, "overnight"), "A"].to_numpy()
    assert list(np.sign(held)) == [-1.0, 1.0, -1.0, 1.0]

    momo = segment_positions(panel, SegmentParams(segment="overnight", rule="momo"))
    held_momo = momo.loc[decision_rows(panel.index, "overnight"), "A"].to_numpy()
    assert list(np.sign(held_momo)) == [1.0, -1.0, 1.0, -1.0]


def test_a_late_listing_does_not_truncate_the_panel() -> None:
    """The real failure this replaced: today's NIFTY 50 contains a name that
    listed in August 2023, and inner-joining on it threw away eight of the
    eleven years in the lake."""
    opens, closes = split_day_series(10, overnight=0.001, intraday=0.001)
    old = daily_frame(opens, closes)
    newcomer = daily_frame(opens[6:], closes[6:], start="2024-01-07")

    panel = interleave_open_close({"OLD": old, "NEW": newcomer}, min_instruments=1)

    assert len(panel) == 20  # all ten sessions survive, not just the newcomer's four
    assert panel["NEW"].isna().sum() == 12
    assert panel["OLD"].notna().all()


def test_absent_names_hold_no_position_and_gross_stays_constant() -> None:
    opens, closes = split_day_series(10, overnight=0.001, intraday=0.001)
    panel = interleave_open_close(
        {"OLD": daily_frame(opens, closes), "NEW": daily_frame(opens[6:], closes[6:], start="2024-01-07")},
        min_instruments=1,
    )

    positions = segment_positions(
        panel, SegmentParams(segment="overnight", rule="uncond", gross_notional=1_000.0)
    )
    live = positions.loc[decision_rows(panel.index, "overnight")]

    # A name that has not listed carries nothing...
    assert (live.loc[panel["NEW"].loc[decision_rows(panel.index, "overnight")].isna(), "NEW"] == 0.0).all()
    # ...and the book still deploys the full notional every session, rather than
    # shrinking in the years when fewer of today's members existed.
    assert np.allclose(live.abs().sum(axis=1).to_numpy(), 1_000.0)


def test_min_instruments_drops_sessions_too_thin_to_be_a_basket() -> None:
    opens, closes = split_day_series(10, overnight=0.001, intraday=0.001)
    panel = interleave_open_close(
        {"OLD": daily_frame(opens, closes), "NEW": daily_frame(opens[6:], closes[6:], start="2024-01-07")},
        min_instruments=2,
    )
    assert len(panel) == 8  # only the four sessions where both names print
    assert panel.notna().all().all()


def test_gross_notional_is_split_across_the_panel() -> None:
    opens, closes = split_day_series(3, overnight=0.002, intraday=0.001)
    frames = {name: daily_frame(opens, closes) for name in ("A", "B", "C", "D")}
    panel = interleave_open_close(frames)

    positions = segment_positions(panel, SegmentParams(segment="intraday", rule="uncond", gross_notional=1_000.0))
    live = positions.loc[decision_rows(panel.index, "intraday")]
    assert np.allclose(live.to_numpy(), 250.0)
    assert np.allclose(live.abs().sum(axis=1).to_numpy(), 1_000.0)


# --------------------------------------------------------------------------
# end to end: the decomposition isolates the segment it claims to
# --------------------------------------------------------------------------


def test_each_segment_earns_only_its_own_return() -> None:
    """Overnight is built positive and intraday negative, so close-to-close is
    nearly flat. A backtest that confused the two -- or that acted on a signal's
    own bar -- could not produce these two signs from this one series."""
    opens, closes = split_day_series(40, overnight=0.005, intraday=-0.005)
    panel = interleave_open_close({"A": daily_frame(opens, closes)})

    overnight = run_backtest(
        panel,
        segment_positions(panel, SegmentParams(segment="overnight", rule="uncond")),
        instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=0.0,
    )
    intraday = run_backtest(
        panel,
        segment_positions(panel, SegmentParams(segment="intraday", rule="uncond")),
        instrument_class=InstrumentClass.EQUITY_INTRADAY,
        slippage_bps=0.0,
    )

    assert overnight.gross_pnl.sum() > 0.0
    assert intraday.gross_pnl.sum() < 0.0

    # One flat-to-flat round trip per session held, not one per interleaved bar.
    # An intraday book opens and closes inside the panel every time. An overnight
    # book cannot: the last close row puts on a position the panel never gets to
    # unwind, and the engine reports that as a trailing stub carrying its entry
    # cost and no return. One stub in forty is immaterial, but it is a real drag
    # on mean edge and it is here so nobody rediscovers it as a bug.
    assert len(intraday.trades) == 40
    assert len(overnight.trades) == 40
    assert overnight.trades[-1].entry_index == overnight.trades[-1].exit_index
    assert overnight.trades[-1].net_pnl < 0.0
    assert all(t.net_pnl > 0.0 for t in overnight.trades[:-1])


def test_round_trip_costs_reflect_the_instrument_class() -> None:
    """Same positions, same prices: delivery must cost materially more than
    intraday, which is why an overnight cash cell is hard and a futures one is
    not."""
    opens, closes = split_day_series(30, overnight=0.001, intraday=0.001)
    panel = interleave_open_close({"A": daily_frame(opens, closes)})
    positions = segment_positions(panel, SegmentParams(segment="overnight", rule="uncond"))

    delivery = run_backtest(panel, positions, instrument_class=InstrumentClass.EQUITY_DELIVERY, slippage_bps=0.0)
    futures = run_backtest(panel, positions, instrument_class=InstrumentClass.EQUITY_FUTURES, slippage_bps=0.0)

    assert delivery.costs.sum() > 3.0 * futures.costs.sum()


# --------------------------------------------------------------------------
# conditioning series
# --------------------------------------------------------------------------


def test_conditioning_series_is_sampled_once_per_session() -> None:
    opens, closes = split_day_series(10, overnight=0.004, intraday=-0.002)
    panel = interleave_open_close({"A": daily_frame(opens, closes)})

    overnight_rule_reads = conditioning_series(panel, "overnight")
    intraday_rule_reads = conditioning_series(panel, "intraday")

    # One value per session, not one per interleaved bar -- which is why a
    # half-life in these units scales by a full daily cycle.
    assert len(overnight_rule_reads) == 10
    assert np.allclose(overnight_rule_reads.to_numpy(), -0.002)  # the day just traded
    assert len(intraday_rule_reads) == 9  # first open has no prior close
    assert np.allclose(intraday_rule_reads.to_numpy(), 0.004)    # the night just ended
    assert DAILY_CYCLE_MINUTES == 1440.0
