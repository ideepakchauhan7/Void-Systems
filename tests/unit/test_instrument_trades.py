from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.bar_backtester import (
    build_evidence_document,
    extract_instrument_trades,
    extract_trades,
    rebalance_count,
    run_backtest,
    run_purged_walk_forward,
)
from data.research.india_costs import InstrumentClass

IST = "Asia/Kolkata"


def prices(n: int, names: int = 3, drift: float = 0.001, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.date_range("2020-01-01", periods=n, freq="D", tz=IST)
    return pd.DataFrame(
        {f"N{i}": 100.0 * np.cumprod(1.0 + drift + rng.normal(0, 0.005, n)) for i in range(names)},
        index=index,
    )


# --------------------------------------------------------------------------
# the artifact this exists to remove
# --------------------------------------------------------------------------


def test_a_continuously_held_book_reports_one_trade_at_book_level() -> None:
    """The bug, pinned. Book-level accounting is right for a strategy that goes
    flat and nonsense for one that never does."""
    closes = prices(200)
    held = pd.DataFrame(1_000_000.0 / 3, index=closes.index, columns=closes.columns)

    result = run_backtest(closes, held, instrument_class=InstrumentClass.EQUITY_DELIVERY)

    assert len(result.trades) == 1
    assert len(extract_instrument_trades(held, result.per_instrument_net_pnl)) == 3


def test_per_instrument_trades_match_book_trades_when_the_book_goes_flat() -> None:
    """Where book-level accounting is correct the two must agree, or the segment
    and reversal studies would silently change meaning."""
    closes = prices(60, names=1)
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    positions.iloc[::2] = 500_000.0  # in on even bars, flat on odd

    result = run_backtest(closes, positions, instrument_class=InstrumentClass.EQUITY_INTRADAY)
    per_name = extract_instrument_trades(positions, result.per_instrument_net_pnl)

    assert len(per_name) == len(result.trades)
    assert sum(t.net_pnl for t in per_name) == pytest.approx(sum(t.net_pnl for t in result.trades))


# --------------------------------------------------------------------------
# round-trip boundaries
# --------------------------------------------------------------------------


def test_a_trip_ends_when_the_position_closes() -> None:
    closes = prices(20, names=1)
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    positions.iloc[2:6] = 100_000.0
    positions.iloc[10:14] = 100_000.0

    result = run_backtest(closes, positions)
    trips = extract_instrument_trades(positions, result.per_instrument_net_pnl)

    assert [(t.entry_index, t.exit_index) for t in trips] == [(2, 6), (10, 14)]


def test_a_trip_ends_when_the_position_reverses() -> None:
    closes = prices(20, names=1)
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    positions.iloc[2:8] = 100_000.0
    positions.iloc[8:14] = -100_000.0

    trips = extract_instrument_trades(positions, run_backtest(closes, positions).per_instrument_net_pnl)

    assert len(trips) == 2
    assert (trips[0].entry_index, trips[0].exit_index) == (2, 8)
    assert trips[1].entry_index == 8


def test_a_position_resized_without_crossing_zero_stays_one_trip() -> None:
    closes = prices(20, names=1)
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    positions.iloc[2:6] = 100_000.0
    positions.iloc[6:10] = 250_000.0   # resized, never flat
    positions.iloc[10:] = 0.0

    trips = extract_instrument_trades(positions, run_backtest(closes, positions).per_instrument_net_pnl)

    assert len(trips) == 1
    assert (trips[0].entry_index, trips[0].exit_index) == (2, 10)
    # bps is measured against the notional at entry, as extract_trades does.
    assert trips[0].entry_notional == pytest.approx(100_000.0)


def test_an_open_position_at_the_end_is_reported_as_a_trailing_trip() -> None:
    closes = prices(20, names=1)
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    positions.iloc[5:] = 100_000.0

    trips = extract_instrument_trades(positions, run_backtest(closes, positions).per_instrument_net_pnl)

    assert len(trips) == 1
    assert trips[0].entry_index == 5
    assert trips[0].exit_index == len(closes) - 1


def test_empty_inputs_are_handled() -> None:
    assert extract_instrument_trades(pd.DataFrame(), pd.DataFrame()) == []


# --------------------------------------------------------------------------
# attribution adds up
# --------------------------------------------------------------------------


def test_per_instrument_pnl_sums_to_the_book_pnl() -> None:
    """If attribution did not reconcile, every per-name edge would be wrong in a
    way no other test would catch."""
    closes = prices(150, names=4)
    rng = np.random.default_rng(11)
    positions = pd.DataFrame(
        rng.choice([-250_000.0, 0.0, 250_000.0], size=closes.shape),
        index=closes.index, columns=closes.columns,
    )

    result = run_backtest(closes, positions, instrument_class=InstrumentClass.EQUITY_INTRADAY)

    assert np.allclose(
        result.per_instrument_net_pnl.sum(axis=1).to_numpy(),
        result.net_pnl.to_numpy(),
    )
    assert result.per_instrument_net_pnl.to_numpy().sum() == pytest.approx(result.net_pnl.sum())


def test_costs_are_attributed_to_the_name_that_traded() -> None:
    closes = prices(10, names=2)
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    positions.iloc[3:7, 0] = 500_000.0   # only N0 ever trades

    result = run_backtest(closes, positions, instrument_class=InstrumentClass.EQUITY_DELIVERY)
    per_name = result.per_instrument_net_pnl

    assert per_name["N1"].abs().sum() == pytest.approx(0.0)
    assert per_name["N0"].abs().sum() > 0.0


# --------------------------------------------------------------------------
# rebalance count and the observation basis
# --------------------------------------------------------------------------


def test_rebalance_count_counts_bars_where_the_book_changed() -> None:
    closes = prices(20, names=2)
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    positions.iloc[2:8] = 100_000.0    # change at 2 and at 8
    assert rebalance_count(positions) == 2

    held = pd.DataFrame(100_000.0, index=closes.index, columns=closes.columns)
    assert rebalance_count(held) == 1   # entered once, never changed
    assert rebalance_count(pd.DataFrame()) == 0


def test_observation_basis_decides_what_the_sample_size_gate_sees() -> None:
    """A cross-sectional book must not present pooled per-name trips as
    independent observations."""
    closes = prices(400, names=6)

    def signal(frame: pd.DataFrame, train: pd.DataFrame | None = None) -> pd.DataFrame:
        return pd.DataFrame(1_000_000.0 / frame.shape[1], index=frame.index, columns=frame.columns)

    outcome = run_purged_walk_forward(
        closes, signal, capital=1_000_000.0, holding_bars=1, embargo_bars=1,
        bars_per_year=252.0, per_instrument_trades=True,
    )
    frames = {c: pd.DataFrame({"close": closes[c], "volume": 1e6}) for c in closes.columns}

    by_trades = build_evidence_document(
        alpha_name="x", outcome=outcome, frames=frames, capital=1_000_000.0)
    by_rebalances = build_evidence_document(
        alpha_name="x", outcome=outcome, frames=frames, capital=1_000_000.0,
        observation_basis="rebalances")

    assert by_trades["n_observations"] == by_trades["round_trips"]
    assert by_rebalances["n_observations"] == by_rebalances["rebalances"]
    # A continuously held six-name book: far more per-name trips than decisions.
    assert by_trades["round_trips"] > by_rebalances["rebalances"]
    assert by_rebalances["observation_basis"] == "rebalances"

    with pytest.raises(ValueError):
        build_evidence_document(
            alpha_name="x", outcome=outcome, frames=frames, capital=1_000_000.0,
            observation_basis="bars")
