from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.bar_backtester import run_backtest
from data.research.india_costs import InstrumentClass
from data.research.overnight_signal import decision_rows, interleave_open_close, is_open_row
from data.research.reversal_signal import (
    MIN_NAMES,
    ReversalParams,
    cross_sectional_weights,
    ranking_variable,
    relative_log_price,
    reversal_positions,
    session_closes,
)

IST = "Asia/Kolkata"


def daily_frame(opens, closes, *, start="2024-01-01") -> pd.DataFrame:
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


def flat_panel(n_names: int, n_sessions: int, price: float = 100.0) -> pd.DataFrame:
    frames = {
        f"N{i:02d}": daily_frame([price] * n_sessions, [price] * n_sessions)
        for i in range(n_names)
    }
    return interleave_open_close(frames, min_instruments=1)


# --------------------------------------------------------------------------
# ranking variable: what the signal is allowed to know
# --------------------------------------------------------------------------


def test_overnight_signal_is_the_gap_being_faded() -> None:
    # close 100 -> open 102 is a +2% gap into session 2.
    frame = daily_frame([100.0, 102.0, 101.0], [100.0, 100.0, 100.0])
    panel = interleave_open_close({"A": frame}, min_instruments=1)

    signal = ranking_variable(panel, "overnight")
    at_opens = signal.loc[is_open_row(panel.index), "A"]

    assert np.isnan(at_opens.iloc[0])          # no prior close to gap from
    assert at_opens.iloc[1] == pytest.approx(0.02)
    assert at_opens.iloc[2] == pytest.approx(0.01)
    # Defined only where a trade is decided.
    assert signal.loc[~is_open_row(panel.index)].isna().all().all()


def test_ret1d_is_lagged_a_session_so_it_cannot_see_today() -> None:
    """The trap: a k-session return through session d's close is not knowable at
    session d's OPEN. Reading it unshifted hands the strategy a whole session of
    hindsight, and it is the single most likely way this study could lie."""
    # Close-to-close returns: session 2 = +10%, session 3 = +50% (distinctive).
    frame = daily_frame([100.0, 100.0, 100.0, 100.0], [100.0, 110.0, 165.0, 165.0])
    panel = interleave_open_close({"A": frame}, min_instruments=1)

    at_opens = ranking_variable(panel, "ret1d").loc[is_open_row(panel.index), "A"]

    assert np.isnan(at_opens.iloc[0])
    assert np.isnan(at_opens.iloc[1])                       # d-1 has no prior close
    assert at_opens.iloc[2] == pytest.approx(0.10)          # session 2's move, not session 3's
    assert at_opens.iloc[3] == pytest.approx(0.50)          # session 3's, offered on session 4


def test_ret5d_spans_five_sessions_and_is_also_lagged() -> None:
    closes = [100.0, 110.0, 120.0, 130.0, 140.0, 150.0, 160.0, 170.0]
    frame = daily_frame([100.0] * len(closes), closes)
    panel = interleave_open_close({"A": frame}, min_instruments=1)

    at_opens = ranking_variable(panel, "ret5d").loc[is_open_row(panel.index), "A"]

    assert at_opens.iloc[:6].isna().all()
    # Offered on session 7: the return over sessions 1..6, ending at session 6's close.
    assert at_opens.iloc[6] == pytest.approx(150.0 / 100.0 - 1.0)
    assert at_opens.iloc[7] == pytest.approx(160.0 / 110.0 - 1.0)


def test_session_closes_reindexes_to_dates() -> None:
    panel = flat_panel(2, 3)
    closes = session_closes(panel)
    assert len(closes) == 3
    assert (closes.index == closes.index.normalize()).all()


def test_unknown_signal_or_construction_is_rejected() -> None:
    panel = flat_panel(2, 3)
    with pytest.raises(ValueError):
        ranking_variable(panel, "ret20d")
    with pytest.raises(ValueError):
        ReversalParams(signal="ret20d")
    with pytest.raises(ValueError):
        ReversalParams(construction="softmax")
    with pytest.raises(ValueError):
        cross_sectional_weights(pd.Series(np.arange(20.0)), "softmax")


# --------------------------------------------------------------------------
# weights: neutral, unit gross, and pointing the right way
# --------------------------------------------------------------------------


@pytest.mark.parametrize("construction", ["zscore", "rank", "quintile"])
def test_weights_are_dollar_neutral_and_unit_gross(construction: str) -> None:
    rng = np.random.default_rng(7)
    signal = pd.Series(rng.normal(size=40), index=[f"N{i:02d}" for i in range(40)])

    weights = cross_sectional_weights(signal, construction)

    assert weights.sum() == pytest.approx(0.0, abs=1e-12)
    assert weights.abs().sum() == pytest.approx(1.0)
    assert weights[weights > 0].sum() == pytest.approx(0.5)
    assert weights[weights < 0].sum() == pytest.approx(-0.5)


@pytest.mark.parametrize("construction", ["zscore", "rank", "quintile"])
def test_the_worst_performer_is_bought_and_the_best_is_sold(construction: str) -> None:
    """Reversal, not momentum. Getting this sign backwards would still produce a
    symmetric-looking backtest, just with the P&L inverted."""
    signal = pd.Series(np.linspace(-0.05, 0.05, 20), index=[f"N{i:02d}" for i in range(20)])

    weights = cross_sectional_weights(signal, construction)

    assert weights.iloc[0] > 0.0    # biggest loser: long
    assert weights.iloc[-1] < 0.0   # biggest winner: short


def test_a_skewed_cross_section_still_comes_out_neutral() -> None:
    """Normalising by the sum of absolute weights would let a lopsided session
    run net long. Each side is normalised independently instead."""
    signal = pd.Series([-0.9] + [0.01] * 19, index=[f"N{i:02d}" for i in range(20)])

    weights = cross_sectional_weights(signal, "zscore")

    assert weights.sum() == pytest.approx(0.0, abs=1e-12)
    assert weights.iloc[0] == pytest.approx(0.5)  # the lone loser carries the whole long side


def test_quintile_takes_the_declared_tails_only() -> None:
    signal = pd.Series(np.linspace(-1.0, 1.0, 20), index=[f"N{i:02d}" for i in range(20)])

    weights = cross_sectional_weights(signal, "quintile")

    assert (weights > 0).sum() == 4   # 20% of 20
    assert (weights < 0).sum() == 4
    assert (weights == 0).sum() == 12


def test_a_thin_cross_section_sits_out() -> None:
    signal = pd.Series(np.arange(float(MIN_NAMES - 1)))
    assert cross_sectional_weights(signal, "zscore").abs().sum() == 0.0


def test_absent_names_are_excluded_from_the_ranking() -> None:
    values = [np.nan] * 5 + list(np.linspace(-0.02, 0.02, 15))
    signal = pd.Series(values, index=[f"N{i:02d}" for i in range(20)])

    weights = cross_sectional_weights(signal, "zscore")

    assert (weights.iloc[:5] == 0.0).all()
    assert weights.sum() == pytest.approx(0.0, abs=1e-12)
    assert weights.abs().sum() == pytest.approx(1.0)


# --------------------------------------------------------------------------
# positions and P&L
# --------------------------------------------------------------------------


def test_positions_are_flat_overnight() -> None:
    """The whole reason this is a 4.00 bps strategy and not a 22.70 bps one."""
    rng = np.random.default_rng(3)
    frames = {}
    for i in range(12):
        closes = list(100.0 * np.cumprod(1.0 + rng.normal(0, 0.01, 30)))
        opens = [c * (1.0 + g) for c, g in zip(closes, rng.normal(0, 0.005, 30))]
        frames[f"N{i:02d}"] = daily_frame(opens, closes)
    panel = interleave_open_close(frames, min_instruments=1)

    positions = reversal_positions(panel, ReversalParams(signal="overnight", construction="zscore"))

    assert (positions.loc[~is_open_row(panel.index)].to_numpy() == 0.0).all()
    live = positions.loc[decision_rows(panel.index, "intraday")]
    assert (live.abs().sum(axis=1) > 0).any()


def test_a_book_that_trades_is_neutral_every_session_it_trades() -> None:
    rng = np.random.default_rng(11)
    frames = {}
    for i in range(15):
        closes = list(100.0 * np.cumprod(1.0 + rng.normal(0, 0.01, 40)))
        opens = [c * (1.0 + g) for c, g in zip(closes, rng.normal(0, 0.006, 40))]
        frames[f"N{i:02d}"] = daily_frame(opens, closes)
    panel = interleave_open_close(frames, min_instruments=1)

    positions = reversal_positions(
        panel, ReversalParams(signal="overnight", construction="rank", gross_notional=1_000.0)
    )
    traded = positions[positions.abs().sum(axis=1) > 0]

    assert not traded.empty
    assert np.allclose(traded.sum(axis=1).to_numpy(), 0.0, atol=1e-9)
    assert np.allclose(traded.abs().sum(axis=1).to_numpy(), 1_000.0)


def test_a_panel_built_to_revert_is_profitable_gross() -> None:
    """Each name's intraday move is minus twice its overnight gap, so fading the
    gap must pay. If the ranking, the sign, or the t -> t+1 alignment were wrong,
    this could not come out positive."""
    n_names, n_sessions = 14, 60
    rng = np.random.default_rng(5)
    gaps = rng.normal(0, 0.01, size=(n_sessions, n_names))

    frames = {}
    for i in range(n_names):
        opens, closes, price = [], [], 100.0
        for t in range(n_sessions):
            open_price = price * (1.0 + gaps[t, i])
            close_price = open_price * (1.0 - 2.0 * gaps[t, i])
            opens.append(open_price)
            closes.append(close_price)
            price = close_price
        frames[f"N{i:02d}"] = daily_frame(opens, closes)

    panel = interleave_open_close(frames, min_instruments=1)
    positions = reversal_positions(panel, ReversalParams(signal="overnight", construction="zscore"))
    result = run_backtest(
        panel, positions, instrument_class=InstrumentClass.EQUITY_INTRADAY, slippage_bps=0.0
    )

    assert result.gross_pnl.sum() > 0.0
    # And momentum on the same panel is the mirror image.
    inverted = run_backtest(
        panel, -positions, instrument_class=InstrumentClass.EQUITY_INTRADAY, slippage_bps=0.0
    )
    assert inverted.gross_pnl.sum() == pytest.approx(-result.gross_pnl.sum())


# --------------------------------------------------------------------------
# half-life diagnostic
# --------------------------------------------------------------------------


def test_relative_log_price_is_demeaned_per_session() -> None:
    frames = {
        "A": daily_frame([100.0, 110.0], [100.0, 110.0]),
        "B": daily_frame([200.0, 190.0], [200.0, 190.0]),
    }
    panel = interleave_open_close(frames, min_instruments=1)

    relative = relative_log_price(panel)

    assert len(relative) == 2  # one row per session, sampled at the open
    assert np.allclose(relative.sum(axis=1).to_numpy(), 0.0, atol=1e-12)
    assert relative.iloc[0]["A"] < 0.0 < relative.iloc[0]["B"]
