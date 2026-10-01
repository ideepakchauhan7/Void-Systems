from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from data.research.bar_backtester import (
    IST,
    Trade,
    align_closes,
    annualized_sharpe,
    build_evidence_document,
    capacity_inr,
    extract_trades,
    load_bars,
    max_drawdown,
    profit_factor,
    purged_walk_forward_splits,
    run_backtest,
    run_purged_walk_forward,
    signal_half_life_bars,
)
from data.research.india_costs import InstrumentClass


def index_of(n: int, start: str = "2024-01-02 09:15") -> pd.DatetimeIndex:
    return pd.date_range(start, periods=n, freq="1min", tz=IST)


# ---------------------------------------------------------------------------
# Purged walk-forward splits
# ---------------------------------------------------------------------------


def test_train_always_precedes_test() -> None:
    for split in purged_walk_forward_splits(10_000, n_splits=5, holding_bars=60, embargo_bars=30):
        assert split.train_end <= split.test_start
        assert split.train_start == 0


def test_gap_equals_holding_plus_embargo() -> None:
    # The purge covers label overlap; the embargo widens it for serial
    # correlation. Both must be present in the gap or the gate is a fiction.
    splits = purged_walk_forward_splits(10_000, n_splits=4, holding_bars=60, embargo_bars=30)
    assert splits
    for split in splits:
        assert split.test_start - split.train_end == 90


def test_zero_embargo_still_purges_label_overlap() -> None:
    splits = purged_walk_forward_splits(10_000, n_splits=4, holding_bars=60, embargo_bars=0)
    assert all(s.test_start - s.train_end == 60 for s in splits)


def test_splits_tile_the_test_region_without_overlap() -> None:
    splits = purged_walk_forward_splits(10_000, n_splits=5, holding_bars=10, embargo_bars=5)
    for earlier, later in zip(splits, splits[1:]):
        assert earlier.test_end == later.test_start
    assert splits[-1].test_end == 10_000


def test_degenerate_inputs_produce_no_splits() -> None:
    assert purged_walk_forward_splits(0, n_splits=5) == []
    assert purged_walk_forward_splits(1000, n_splits=0) == []
    # Gap wider than the sample leaves no room to train.
    assert purged_walk_forward_splits(100, n_splits=3, holding_bars=500, embargo_bars=500) == []


# ---------------------------------------------------------------------------
# PnL mechanics
# ---------------------------------------------------------------------------


def test_position_earns_the_next_bar_not_its_own() -> None:
    # The single most common way a bar backtest fabricates edge is acting on the
    # same bar that produced the signal. Prices jump only at bar 2, and a position
    # taken at bar 1 must capture it while one taken at bar 2 must not.
    closes = pd.DataFrame({"A": [100.0, 100.0, 110.0]}, index=index_of(3))

    early = pd.DataFrame({"A": [0.0, 1_000_000.0, 0.0]}, index=closes.index)
    late = pd.DataFrame({"A": [0.0, 0.0, 1_000_000.0]}, index=closes.index)

    assert run_backtest(closes, early, slippage_bps=0.0).gross_pnl.sum() == pytest.approx(100_000.0)
    assert run_backtest(closes, late, slippage_bps=0.0).gross_pnl.sum() == pytest.approx(0.0)


def test_flat_strategy_pays_nothing() -> None:
    closes = pd.DataFrame({"A": [100.0, 101.0, 102.0]}, index=index_of(3))
    result = run_backtest(closes, pd.DataFrame(0.0, index=closes.index, columns=["A"]))
    assert result.costs.sum() == pytest.approx(0.0)
    assert result.net_pnl.sum() == pytest.approx(0.0)
    assert result.trades == []


def test_costs_are_charged_on_turnover_and_reduce_pnl() -> None:
    closes = pd.DataFrame({"A": [100.0, 110.0, 110.0]}, index=index_of(3))
    positions = pd.DataFrame({"A": [1_000_000.0, 0.0, 0.0]}, index=closes.index)
    result = run_backtest(closes, positions, slippage_bps=0.0)
    assert result.costs.sum() > 0.0
    assert result.net_pnl.sum() < result.gross_pnl.sum()


def test_slippage_scales_with_turnover() -> None:
    closes = pd.DataFrame({"A": [100.0, 100.0]}, index=index_of(2))
    positions = pd.DataFrame({"A": [1_000_000.0, 0.0]}, index=closes.index)
    cheap = run_backtest(closes, positions, slippage_bps=0.0).costs.sum()
    dear = run_backtest(closes, positions, slippage_bps=10.0).costs.sum()
    # 2 crossings of 10 lakh at 10bps = 2000 rupees of slippage.
    assert dear - cheap == pytest.approx(2000.0)


def test_options_cost_more_than_equity_for_identical_turnover() -> None:
    closes = pd.DataFrame({"A": [100.0, 100.0]}, index=index_of(2))
    positions = pd.DataFrame({"A": [1_000_000.0, 0.0]}, index=closes.index)
    equity = run_backtest(closes, positions, instrument_class=InstrumentClass.EQUITY_INTRADAY, slippage_bps=0.0)
    options = run_backtest(closes, positions, instrument_class=InstrumentClass.EQUITY_OPTIONS, slippage_bps=0.0)
    assert options.costs.sum() > equity.costs.sum() * 3.0


def test_short_position_profits_when_price_falls() -> None:
    closes = pd.DataFrame({"A": [100.0, 90.0]}, index=index_of(2))
    positions = pd.DataFrame({"A": [-1_000_000.0, -1_000_000.0]}, index=closes.index)
    assert run_backtest(closes, positions, slippage_bps=0.0).gross_pnl.sum() == pytest.approx(100_000.0)


# ---------------------------------------------------------------------------
# Trade extraction and metrics
# ---------------------------------------------------------------------------


def test_extract_trades_finds_flat_to_flat_round_trips() -> None:
    positions = pd.DataFrame({"A": [0.0, 100.0, 100.0, 0.0, 0.0, 50.0, 0.0]}, index=index_of(7))
    pnl = pd.Series([0.0, 1.0, 2.0, 3.0, 0.0, 5.0, 6.0], index=positions.index)
    trades = extract_trades(positions, pnl)
    assert len(trades) == 2
    assert (trades[0].entry_index, trades[0].exit_index) == (1, 3)
    assert trades[0].net_pnl == pytest.approx(6.0)
    assert trades[0].entry_notional == pytest.approx(100.0)


def test_open_position_at_end_is_still_counted() -> None:
    positions = pd.DataFrame({"A": [0.0, 100.0, 100.0]}, index=index_of(3))
    pnl = pd.Series([0.0, 1.0, 2.0], index=positions.index)
    trades = extract_trades(positions, pnl)
    assert len(trades) == 1
    assert trades[0].exit_index == 2


def test_trade_bps_is_measured_against_entry_notional() -> None:
    assert Trade(0, 1, 1_000_000.0, 1500.0).bps == pytest.approx(15.0)
    assert Trade(0, 1, 0.0, 100.0).bps == 0.0


def test_sharpe_and_drawdown() -> None:
    assert annualized_sharpe(pd.Series(dtype=float), 1.0, 1000) == 0.0
    assert annualized_sharpe(pd.Series([5.0, 5.0, 5.0]), 100.0, 1000) == 0.0  # zero variance
    assert annualized_sharpe(pd.Series([1.0, -1.0, 2.0, -0.5]), 100.0, 1000) != 0.0
    assert max_drawdown(pd.Series([10.0, -30.0, 5.0])) == pytest.approx(30.0)
    assert max_drawdown(pd.Series(dtype=float)) == 0.0


def test_profit_factor() -> None:
    trades = [Trade(0, 1, 100.0, 30.0), Trade(2, 3, 100.0, -10.0)]
    assert profit_factor(trades) == pytest.approx(3.0)
    assert profit_factor([]) == 0.0


def test_half_life_detects_mean_reversion_and_rejects_a_random_walk() -> None:
    rng = np.random.default_rng(7)
    n = 4000

    # AR(1) with phi = 0.9 has a half-life of -ln2/ln(0.9) ~= 6.58 bars.
    reverting = np.zeros(n)
    for i in range(1, n):
        reverting[i] = 0.9 * reverting[i - 1] + rng.normal(0, 0.1)
    estimated = signal_half_life_bars(pd.Series(reverting))
    assert estimated == pytest.approx(6.58, rel=0.2)

    # A random walk has no half-life; reporting one would justify trading a
    # signal that never reverts.
    walk = pd.Series(np.cumsum(rng.normal(0, 1, n)))
    assert signal_half_life_bars(walk) is None
    assert signal_half_life_bars(pd.Series([1.0, 2.0])) is None


def test_capacity_is_bound_by_the_thinnest_leg() -> None:
    idx = index_of(3)
    thick = pd.DataFrame({"close": [100.0] * 3, "high": [1.0] * 3, "low": [1.0] * 3, "open": [1.0] * 3,
                          "volume": [1_000_000.0] * 3}, index=idx)
    thin = pd.DataFrame({"close": [100.0] * 3, "high": [1.0] * 3, "low": [1.0] * 3, "open": [1.0] * 3,
                         "volume": [1_000.0] * 3}, index=idx)
    both = capacity_inr({"THICK": thick, "THIN": thin}, participation_cap=0.01)
    assert both == pytest.approx(capacity_inr({"THIN": thin}, participation_cap=0.01))
    assert both < capacity_inr({"THICK": thick}, participation_cap=0.01)
    assert capacity_inr({}) == 0.0


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def test_load_bars_sorts_ascending_and_drops_duplicates(tmp_path: Path) -> None:
    target = tmp_path / "intraday_minutes_1" / "NSE_EQ_X" / "date=20260830"
    target.mkdir(parents=True)
    # Written newest-first, as the backfill actually writes them, plus a duplicate.
    rows = [
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T09:17:00+05:30", "open": 3, "high": 3, "low": 3, "close": 3, "volume": 1},
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T09:16:00+05:30", "open": 2, "high": 2, "low": 2, "close": 2, "volume": 1},
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T09:16:00+05:30", "open": 2, "high": 2, "low": 2, "close": 2, "volume": 1},
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T09:15:00+05:30", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
    ]
    (target / "2024-01.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    frames = load_bars(["NSE_EQ|X"], lake_root=tmp_path)
    frame = frames["NSE_EQ|X"]
    assert list(frame["close"]) == [1.0, 2.0, 3.0]
    assert frame.index.is_monotonic_increasing


def test_load_bars_missing_instrument_returns_empty(tmp_path: Path) -> None:
    frames = load_bars(["NSE_EQ|ABSENT"], lake_root=tmp_path)
    assert frames["NSE_EQ|ABSENT"].empty


def test_load_bars_matches_the_general_parser_on_a_ragged_timestamp(tmp_path: Path) -> None:
    """The fast IST-offset timestamp path must fall back correctly.

    One row uses a different (but still valid ISO8601) offset than the lake's
    usual "+05:30" -- the shape check that gates the fast path must reject the
    whole column rather than mis-parse the odd row.
    """
    target = tmp_path / "intraday_minutes_1" / "NSE_EQ_X" / "date=20260830"
    target.mkdir(parents=True)
    rows = [
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T09:15:00+05:30", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T03:46:00+00:00", "open": 2, "high": 2, "low": 2, "close": 2, "volume": 1},
    ]
    (target / "2024-01.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    frame = load_bars(["NSE_EQ|X"], lake_root=tmp_path)["NSE_EQ|X"]
    assert list(frame["close"]) == [1.0, 2.0]
    # Both rows are the same real instant (03:46 UTC == 09:16 IST); the fallback
    # parser must still land them one minute apart, not collapse or misorder them.
    assert frame.index[1] - frame.index[0] == pd.Timedelta(minutes=1)


def test_load_bars_fast_and_parquet_paths_agree_on_mixed_files(tmp_path: Path) -> None:
    """A parquet file and a jsonl file for the same instrument must concatenate
    into one frame identical to what the pre-fast-path parser would have built."""
    pytest.importorskip("pyarrow")
    target = tmp_path / "intraday_minutes_1" / "NSE_EQ_X" / "date=20260830"
    target.mkdir(parents=True)
    jsonl_rows = [
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T09:15:00+05:30", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
    ]
    (target / "2024-01.jsonl").write_text("\n".join(json.dumps(r) for r in jsonl_rows) + "\n", encoding="utf-8")
    parquet_rows = pd.DataFrame([
        {"instrument_key": "NSE_EQ|X", "ts": "2024-01-02T09:16:00+05:30", "open": 2, "high": 2, "low": 2, "close": 2, "volume": 1},
    ])
    parquet_rows.to_parquet(target / "2024-02.parquet")

    frame = load_bars(["NSE_EQ|X"], lake_root=tmp_path)["NSE_EQ|X"]
    assert list(frame["close"]) == [1.0, 2.0]
    assert frame.index.is_monotonic_increasing
    expected = pd.to_datetime(
        ["2024-01-02T09:15:00+05:30", "2024-01-02T09:16:00+05:30"], utc=True
    ).tz_convert(IST)
    assert list(frame.index) == list(expected)


def test_align_closes_inner_joins_on_timestamp() -> None:
    idx = index_of(4)
    frames = {
        "A": pd.DataFrame({"close": [1.0, 2.0, 3.0, 4.0]}, index=idx),
        "B": pd.DataFrame({"close": [1.0, 2.0]}, index=idx[:2]),
    }
    closes = align_closes(frames)
    # Only the bars where BOTH legs traded survive; a forward-filled leg would be
    # a price the strategy could not have transacted at.
    assert len(closes) == 2
    assert list(closes.columns) == ["A", "B"]


# ---------------------------------------------------------------------------
# End-to-end evidence
# ---------------------------------------------------------------------------


def test_evidence_document_matches_the_ranker_schema() -> None:
    from agents.research.alpha_candidate_ranker import evaluate_gates, load_evidence

    rng = np.random.default_rng(3)
    n = 6000
    idx = index_of(n)
    closes = pd.DataFrame({"A": 100 + np.cumsum(rng.normal(0, 0.05, n))}, index=idx)

    def always_long(frame: pd.DataFrame, train: pd.DataFrame | None) -> pd.DataFrame:
        return pd.DataFrame({"A": [1_000_000.0] * len(frame)}, index=frame.index)

    outcome = run_purged_walk_forward(
        closes, always_long, capital=1_000_000.0, n_splits=3, holding_bars=60, embargo_bars=30
    )
    frames = {"A": pd.DataFrame({"close": closes["A"], "volume": [10_000.0] * n}, index=idx)}
    document = build_evidence_document(
        alpha_name="unit_test_alpha", outcome=outcome, frames=frames, capital=1_000_000.0,
        signal_series=closes["A"], point_in_time_data=True,
    )

    # The ranker must be able to read it without special-casing.
    evidence = load_evidence(document, "unit_test")
    assert evidence.purged is True
    assert evidence.embargo_bars == 30
    assert evidence.capacity_inr is not None and evidence.capacity_inr > 0
    assert evidence.point_in_time is True
    gates = {g.name for g in evaluate_gates(evidence, {"deflated_probability": 0.99, "benchmark_sharpe_from_selection_bias": 0.0, "n_trials_screened": 1})}
    assert "purged_walk_forward" in gates


def test_point_in_time_defaults_to_false() -> None:
    # Back-adjusted candles carry lookahead in absolute levels, so only the
    # strategy author can assert this. It must never default to permissive.
    outcome = run_purged_walk_forward(
        pd.DataFrame({"A": [100.0] * 500}, index=index_of(500)),
        lambda frame, train: pd.DataFrame(0.0, index=frame.index, columns=frame.columns),
        capital=1_000_000.0, n_splits=2, holding_bars=5, embargo_bars=5,
    )
    document = build_evidence_document(
        alpha_name="x", outcome=outcome, frames={}, capital=1_000_000.0
    )
    assert document["point_in_time_data"] is False


def test_signal_fn_receives_training_slice_separately() -> None:
    # Parameters must be estimable from training data alone; the harness has to
    # hand the callee that slice rather than trusting it not to peek.
    seen: list[tuple[int, int]] = []

    def recording_signal(frame: pd.DataFrame, train: pd.DataFrame | None) -> pd.DataFrame:
        seen.append((len(frame), len(train) if train is not None else -1))
        return pd.DataFrame(0.0, index=frame.index, columns=frame.columns)

    closes = pd.DataFrame({"A": [100.0] * 4000}, index=index_of(4000))
    run_purged_walk_forward(closes, recording_signal, capital=1e6, n_splits=2, holding_bars=10, embargo_bars=5)
    assert seen
    # Every call carries a non-empty training frame.
    assert all(train_len > 0 for _, train_len in seen)


def test_constant_pnl_does_not_report_an_astronomical_sharpe() -> None:
    # Regression: a constant series has std ~1e-17 in floating point, not 0, so a
    # `std <= 0` guard divides through to a Sharpe near 1e17.
    assert annualized_sharpe(pd.Series([5.0] * 50), 100.0, 1000) == 0.0
    assert annualized_sharpe(pd.Series([0.0] * 50), 100.0, 1000) == 0.0
    # Genuine variation still produces a finite, sane number.
    sharpe = annualized_sharpe(pd.Series([1.0, -1.0, 2.0, -0.5] * 20), 100.0, 1000)
    assert 0.0 < abs(sharpe) < 1e4


def test_half_life_rejects_a_unit_root_even_when_phi_looks_below_one() -> None:
    # Regression: a random walk samples phi ~= 0.9998, inside (0, 1), and a naive
    # check reports a confident half-life of thousands of bars for a series with
    # no mean to revert to.
    rng = np.random.default_rng(11)
    for _ in range(5):
        walk = pd.Series(np.cumsum(rng.normal(0, 1, 4000)))
        assert signal_half_life_bars(walk) is None


def test_half_life_still_found_for_genuinely_reverting_series() -> None:
    rng = np.random.default_rng(23)
    for phi in (0.8, 0.9, 0.95):
        values = np.zeros(6000)
        for i in range(1, values.size):
            values[i] = phi * values[i - 1] + rng.normal(0, 0.1)
        expected = -np.log(2.0) / np.log(phi)
        assert signal_half_life_bars(pd.Series(values)) == pytest.approx(expected, rel=0.25)


def test_warmup_lets_a_long_lookback_signal_trade_in_a_short_test_window() -> None:
    # Regression: passing only the test slice to signal_fn meant any rolling
    # window longer than that slice never warmed up, silently producing zero
    # positions. A live strategy standing at test_start has the prior bars.
    n = 2000
    closes = pd.DataFrame({"A": np.linspace(100.0, 200.0, n)}, index=index_of(n))

    def long_lookback_signal(frame: pd.DataFrame, train: pd.DataFrame | None) -> pd.DataFrame:
        rolling = frame["A"].rolling(300, min_periods=300).mean()
        return pd.DataFrame({"A": np.where(rolling.notna(), 1_000_000.0, 0.0)}, index=frame.index)

    without = run_purged_walk_forward(
        closes, long_lookback_signal, capital=1e6, n_splits=5,
        holding_bars=5, embargo_bars=5, warmup_bars=0,
    )
    with_warmup = run_purged_walk_forward(
        closes, long_lookback_signal, capital=1e6, n_splits=5,
        holding_bars=5, embargo_bars=5, warmup_bars=300,
    )
    assert len(without.test_trades) == 0
    assert len(with_warmup.test_trades) > 0


def test_warmup_pnl_is_scored_only_over_the_test_window() -> None:
    # The warmup prefix feeds rolling state; counting its PnL would double-count
    # bars an earlier split already evaluated.
    n = 3000
    closes = pd.DataFrame({"A": np.linspace(100.0, 130.0, n)}, index=index_of(n))

    def always_long(frame: pd.DataFrame, train: pd.DataFrame | None) -> pd.DataFrame:
        return pd.DataFrame({"A": [1_000_000.0] * len(frame)}, index=frame.index)

    outcome = run_purged_walk_forward(
        closes, always_long, capital=1e6, n_splits=4,
        holding_bars=10, embargo_bars=5, warmup_bars=200,
    )
    splits = purged_walk_forward_splits(n, n_splits=4, holding_bars=10, embargo_bars=5)
    assert len(outcome.test_net_pnl) == sum(s.test_size for s in splits)
    assert outcome.test_net_pnl.index.is_unique


# ---------------------------------------------------------------------------
# Portfolio walk-forward
# ---------------------------------------------------------------------------


def _flat_signal_factory(left: str, right: str):
    def signal_fn(frame: pd.DataFrame, train: pd.DataFrame | None) -> pd.DataFrame:
        return pd.DataFrame(0.0, index=frame.index, columns=frame.columns)
    return signal_fn


def _always_long_left_factory(left: str, right: str):
    def signal_fn(frame: pd.DataFrame, train: pd.DataFrame | None) -> pd.DataFrame:
        out = pd.DataFrame(0.0, index=frame.index, columns=frame.columns)
        out[left] = 1_000_000.0
        return out
    return signal_fn


def _portfolio_frame(n: int = 3000) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    idx = index_of(n)
    return pd.DataFrame(
        {name: 100 + np.cumsum(rng.normal(0, 0.05, n)) for name in ("A", "B", "C")}, index=idx
    )


def test_portfolio_pools_trades_across_pairs() -> None:
    from data.research.bar_backtester import run_portfolio_walk_forward

    closes = _portfolio_frame()
    pairs = [("A", "B"), ("A", "C"), ("B", "C")]
    outcome = run_portfolio_walk_forward(
        closes, pairs, _always_long_left_factory, capital=1e6,
        n_splits=3, holding_bars=10, embargo_bars=5,
    )
    # Trades are counted per pair and pooled, not measured on aggregate
    # flat-to-flat exposure -- a book of three pairs is rarely flat overall.
    assert len(outcome.test_trades) >= len(pairs)


def test_portfolio_screen_runs_on_training_data_only() -> None:
    from data.research.bar_backtester import run_portfolio_walk_forward

    closes = _portfolio_frame()
    seen_lengths: list[int] = []
    splits = purged_walk_forward_splits(len(closes), n_splits=3, holding_bars=10, embargo_bars=5)

    def screen(train_frame: pd.DataFrame) -> list[tuple[str, str]]:
        seen_lengths.append(len(train_frame))
        return [("A", "B")]

    run_portfolio_walk_forward(
        closes, [("A", "B")], _always_long_left_factory, capital=1e6,
        screen_fn=screen, n_splits=3, holding_bars=10, embargo_bars=5,
    )
    # Every screen call sees exactly a training slice, never the whole frame.
    assert seen_lengths == [s.train_size for s in splits]
    assert all(length < len(closes) for length in seen_lengths)


def test_portfolio_with_no_qualifying_pairs_is_flat_not_skipped() -> None:
    from data.research.bar_backtester import run_portfolio_walk_forward

    closes = _portfolio_frame()
    outcome = run_portfolio_walk_forward(
        closes, [("A", "B")], _always_long_left_factory, capital=1e6,
        screen_fn=lambda train: [], n_splits=3, holding_bars=10, embargo_bars=5,
    )
    # An empty book is a real outcome and must contribute zero PnL over the test
    # window, not silently drop those bars from the evaluation.
    assert not outcome.test_net_pnl.empty
    assert outcome.test_net_pnl.sum() == pytest.approx(0.0)
    assert outcome.test_trades == []


def test_portfolio_capital_is_split_not_multiplied() -> None:
    from data.research.bar_backtester import run_portfolio_walk_forward

    closes = _portfolio_frame()
    one = run_portfolio_walk_forward(
        closes, [("A", "B")], _always_long_left_factory, capital=1e6,
        n_splits=3, holding_bars=10, embargo_bars=5,
    )
    three = run_portfolio_walk_forward(
        closes, [("A", "B"), ("A", "C"), ("B", "C")], _always_long_left_factory,
        capital=1e6, n_splits=3, holding_bars=10, embargo_bars=5,
    )
    # Adding pairs must not scale gross exposure; a book of three at the same
    # capital cannot swing three times as hard as a book of one.
    assert abs(three.test_net_pnl.sum()) < abs(one.test_net_pnl.sum()) * 2.0


def test_flat_portfolio_costs_nothing() -> None:
    from data.research.bar_backtester import run_portfolio_walk_forward

    outcome = run_portfolio_walk_forward(
        _portfolio_frame(), [("A", "B")], _flat_signal_factory, capital=1e6,
        n_splits=3, holding_bars=10, embargo_bars=5,
    )
    assert outcome.test_net_pnl.sum() == pytest.approx(0.0)
    assert outcome.test_trades == []


# ---------------------------------------------------------------------------
# Capacity over multiple sessions (2026-09-04)
# ---------------------------------------------------------------------------


def _liquid_frame(notional: float, sessions: int = 60) -> pd.DataFrame:
    index = pd.DatetimeIndex(pd.bdate_range("2024-01-01", periods=sessions))
    price = 100.0
    return pd.DataFrame({"open": price, "high": price, "low": price, "close": price,
                         "volume": notional / price}, index=index)


def test_a_short_hold_gets_no_execution_credit() -> None:
    """A five-session position cannot be sliced: it must be built, held and
    unwound inside that window. This is what keeps the change from reading as a
    rescue of the one candidate that held for five sessions."""
    from data.research.bar_backtester import execution_days

    assert execution_days(1) == 1
    assert execution_days(5) == 1


def test_a_long_hold_may_work_the_order_over_days() -> None:
    from data.research.bar_backtester import execution_days

    assert execution_days(21) == 7
    assert execution_days(60) == 10


def test_the_execution_credit_is_capped() -> None:
    """Uncapped, a quarterly strategy would collect a sixty-fold capacity multiple
    off one line of arithmetic, and beyond a couple of weeks the signal that
    justified the position has usually moved on."""
    from data.research.bar_backtester import MAX_EXECUTION_DAYS, execution_days

    assert execution_days(2520) == MAX_EXECUTION_DAYS


def test_a_missing_holding_period_gets_the_single_session_assumption() -> None:
    from data.research.bar_backtester import execution_days

    assert execution_days(None) == 1
    assert execution_days(0) == 1


def test_capacity_scales_with_the_sessions_worked() -> None:
    frames = {"A": _liquid_frame(1_000_000.0)}
    one = capacity_inr(frames)
    seven = capacity_inr(frames, execution_days=7)
    assert seven == pytest.approx(7.0 * one)


def test_capacity_defaults_to_the_single_session_figure() -> None:
    """Every recorded result predates the parameter and must not move."""
    frames = {"A": _liquid_frame(1_000_000.0)}
    assert capacity_inr(frames) == pytest.approx(0.01 * 1_000_000.0)


def test_execution_days_reads_bars_as_sessions_only_on_a_daily_panel() -> None:
    """The defect: `execution_days` names its argument `holding_bars` and treats
    it as SESSIONS. `build_evidence_document` feeds it `exit_index - entry_index`,
    which is in panel bars. On a daily panel those units coincide; on a 1-minute
    panel a two-hour hold is 120 bars and was credited the full 10-session
    working window, inflating `capacity_inr` tenfold in the permissive direction."""
    from data.research.bar_backtester import execution_days

    # Daily panel: unchanged, and this is what pins that no recorded result moves.
    assert execution_days(5) == 1
    assert execution_days(21) == 7
    assert execution_days(120) == 10

    # 1-minute panel: a 120-bar hold is 120 minutes, well inside one session.
    assert execution_days(120, bars_per_session=375) == 1
    # A genuine 21-session hold on the same panel still earns its seven.
    assert execution_days(21 * 375, bars_per_session=375) == 7


def test_a_fractional_session_hold_still_gets_one_execution_day() -> None:
    """Rounding a sub-session hold to zero would make capacity infinite."""
    from data.research.bar_backtester import execution_days

    assert execution_days(30, bars_per_session=375) == 1


def _minute_closes(sessions: int = 8, bars: int = 20) -> pd.DataFrame:
    stamps = []
    for d in range(sessions):
        start = pd.Timestamp("2024-01-01 09:15") + pd.Timedelta(days=d)
        stamps.extend(start + pd.Timedelta(minutes=i) for i in range(bars))
    index = pd.DatetimeIndex(stamps)
    return pd.DataFrame({"A": np.linspace(100, 110, len(index)),
                         "B": np.linspace(50, 55, len(index))}, index=index)


def test_a_purge_declared_in_sessions_spans_a_session_not_a_minute() -> None:
    """The defect: `purged_walk_forward_splits` counts BARS, and the defaults
    (60 + 30) are 90 MINUTES on a 1-minute panel -- not even one overnight, so a
    training label realising next session leaks straight into test. Silently, and
    in the direction that flatters. Declaring the purge in SESSIONS lets the panel
    supply the conversion."""
    from data.research.bar_backtester import run_purged_walk_forward

    closes = _minute_closes()
    flat = lambda full, train: pd.DataFrame(0.0, index=full.index, columns=full.columns)

    in_bars = run_purged_walk_forward(closes, flat, capital=1e6, n_splits=2,
                                      holding_bars=1, embargo_bars=1)
    in_sessions = run_purged_walk_forward(closes, flat, capital=1e6, n_splits=2,
                                          holding_sessions=1, embargo_sessions=1)
    assert in_bars.holding_bars == 1
    # 20 bars per session in the fixture, so one session is 20 bars.
    assert in_sessions.holding_bars == 20
    assert in_sessions.embargo_bars == 20


def test_declaring_the_purge_in_both_units_is_refused() -> None:
    """Ambiguity here is a silent wrong answer, so it must be an error."""
    from data.research.bar_backtester import run_purged_walk_forward

    flat = lambda full, train: pd.DataFrame(0.0, index=full.index, columns=full.columns)
    with pytest.raises(ValueError, match="sessions"):
        run_purged_walk_forward(_minute_closes(), flat, capital=1e6,
                                holding_bars=5, holding_sessions=1)


def test_a_daily_panel_is_unchanged_by_declaring_sessions() -> None:
    """One bar per session, so the two declarations must coincide exactly -- this
    is what pins that no recorded daily result moves."""
    from data.research.bar_backtester import run_purged_walk_forward

    index = pd.bdate_range("2024-01-01", periods=120)
    closes = pd.DataFrame({"A": np.linspace(100, 120, 120),
                           "B": np.linspace(50, 60, 120)}, index=index)
    flat = lambda full, train: pd.DataFrame(0.0, index=full.index, columns=full.columns)
    out = run_purged_walk_forward(closes, flat, capital=1e6, n_splits=2,
                                  holding_sessions=3, embargo_sessions=2)
    assert out.holding_bars == 3 and out.embargo_bars == 2


def test_a_gap_in_one_name_does_not_invent_a_return() -> None:
    """The defect: `closes.pct_change()` without `fill_method=None` PADS the
    previous price forward under pandas' default, so a NaN close becomes a real
    price and the bar after it earns a return the market never printed. It never
    mattered on an inner-joined panel, which has no NaNs -- and it destroys
    `align_closes_outer`'s entire contract ("a missing close stays NaN rather
    than being filled") at the first line of the engine that consumes it."""
    from data.research.bar_backtester import run_backtest

    index = pd.bdate_range("2024-01-01", periods=5)
    #                     gap on day 3, then resumes 10% higher
    closes = pd.DataFrame({"A": [100.0, 100.0, np.nan, 110.0, 110.0],
                           "B": [50.0, 50.0, 50.0, 50.0, 50.0]}, index=index)
    target = pd.DataFrame({"A": [1e6] * 5, "B": [0.0] * 5}, index=index)

    result = run_backtest(closes, target)
    # Padding prices the gap day at 100 and books the whole +10% on day 4 --
    # Rs 100,000 on a Rs 1M position. Honouring the gap contributes nothing.
    # Asserted tightly on purpose: a loose bound passes with the bug present.
    assert np.isfinite(result.gross_pnl.to_numpy()).all()
    assert result.gross_pnl.abs().max() < 1.0, (
        f"a padded price invented a return: {result.gross_pnl.abs().max():,.0f}")


# --------------------------------------------------------------------------
# intraday resampling
# --------------------------------------------------------------------------


def _intraday_frame(sessions: int = 2, bars: int = 30) -> pd.DataFrame:
    stamps, rows_ = [], []
    for d in range(sessions):
        start = pd.Timestamp("2024-01-01 09:15") + pd.Timedelta(days=d)
        for i in range(bars):
            stamps.append(start + pd.Timedelta(minutes=i))
            base = 100.0 + d * 10 + i
            rows_.append((base, base + 2, base - 1, base + 1, 10.0))
    return pd.DataFrame(rows_, columns=["open", "high", "low", "close", "volume"],
                        index=pd.DatetimeIndex(stamps))


def test_a_resampled_bucket_never_spans_the_overnight_gap() -> None:
    """The headline claim, and the reason a plain `resample()` is wrong here: it
    bins on absolute time, so a bucket can open at 15:29 and close the next
    morning -- manufacturing a return no position could have held. Grouping by
    (session, bucket) makes that impossible."""
    from data.research.bar_backtester import resample_intraday

    out = resample_intraday({"X": _intraday_frame(sessions=2, bars=30)}, minutes=15)["X"]
    # Each bucket's timestamp must fall on the session it aggregates.
    sessions_seen = pd.DatetimeIndex(out.index).normalize().unique()
    assert len(sessions_seen) == 2
    for ts in out.index:
        assert pd.Timestamp("09:15").time() <= ts.time() <= pd.Timestamp("15:30").time()


def test_ohlcv_aggregates_the_way_a_bar_must() -> None:
    """open=first, high=max, low=min, close=last, volume=sum. Getting close wrong
    is the one that silently changes every return in the panel."""
    from data.research.bar_backtester import resample_intraday

    frame = _intraday_frame(sessions=1, bars=30)
    out = resample_intraday({"X": frame}, minutes=15)["X"]
    first = frame.iloc[:15]
    assert out.iloc[0]["open"] == pytest.approx(first["open"].iloc[0])
    assert out.iloc[0]["high"] == pytest.approx(first["high"].max())
    assert out.iloc[0]["low"] == pytest.approx(first["low"].min())
    assert out.iloc[0]["close"] == pytest.approx(first["close"].iloc[-1])
    assert out.iloc[0]["volume"] == pytest.approx(first["volume"].sum())


def test_a_buckets_close_is_not_the_price_at_its_label(tmp_path: Path) -> None:
    """Pins the defect A13 hit: a bucket labelled "13:00" is left-labelled (its
    START), so its close is the LAST print before the next boundary -- here,
    the 13:14 bar, not a price observed at 13:00. A caller matching an exact
    label and treating the close as "the price at that clock time" is wrong by
    up to `minutes - 1` minutes. See `resample_intraday`'s docstring and
    `intraday_reversal_study.py`'s 2026-09-22 EXIT_TIME fix."""
    from data.research.bar_backtester import resample_intraday

    frame = _intraday_frame(sessions=1, bars=30)  # 09:15..09:44, one bar/minute
    out = resample_intraday({"X": frame}, minutes=15)["X"]

    bucket_13_00_equiv = out.iloc[0]                  # labelled 09:15
    last_real_print_in_bucket = frame.iloc[14]         # 09:15 + 14 minutes = 09:29
    assert out.index[0] == frame.index[0]              # label IS the bucket start
    assert out.index[0] != frame.index[14]              # label is NOT the close's real time
    assert bucket_13_00_equiv["close"] == pytest.approx(last_real_print_in_bucket["close"])


def test_a13_exit_bucket_closes_before_the_sessions_final_print() -> None:
    """The regression this bug produced: A13 declared EXIT_TIME="15:15" meaning
    "before the closing auction / the 15:29 print", but the "15:15" bucket's
    close WAS that print. Pins the corrected EXIT_TIME="15:00" against a full
    09:15-15:29 session: its close must be strictly earlier than the session's
    last real print."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research"))
    from data.research.bar_backtester import resample_intraday
    from data.research.intraday_reversal_study import EXIT_TIME

    stamps = pd.date_range("2024-01-02 09:15", "2024-01-02 15:29", freq="1min")
    frame = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0,
                          "close": np.arange(len(stamps), dtype=float),
                          "volume": 1.0}, index=stamps)
    out = resample_intraday({"X": frame}, minutes=15)["X"]

    exit_row = out.loc[out.index.time == pd.Timestamp(EXIT_TIME).time()].iloc[0]
    assert exit_row["close"] < frame["close"].iloc[-1], (
        "the declared exit bucket's close is the session's final print again")


def test_a_bucket_with_no_prints_is_dropped_not_invented() -> None:
    """A fabricated bar is worse than a missing one -- it asserts a price the
    market never made, which is the same error `pct_change` padding makes."""
    from data.research.bar_backtester import resample_intraday

    frame = _intraday_frame(sessions=1, bars=30)
    gapped = frame.drop(frame.index[15:30])          # second bucket never traded
    out = resample_intraday({"X": gapped}, minutes=15)["X"]
    assert len(out) == 1


def test_resampling_reduces_the_panel_by_the_expected_factor() -> None:
    """375 bars a session at 1-minute becomes 25 at 15-minute. This is what makes
    a 875-name panel fit in RAM, so the ratio is worth pinning."""
    from data.research.bar_backtester import resample_intraday

    out = resample_intraday({"X": _intraday_frame(sessions=4, bars=375)}, minutes=15)["X"]
    assert len(out) == 4 * 25


def test_a_nonpositive_interval_is_refused() -> None:
    from data.research.bar_backtester import resample_intraday
    with pytest.raises(ValueError):
        resample_intraday({"X": _intraday_frame()}, minutes=0)


# --------------------------------------------------------------------------
# the memory-bounded loader
# --------------------------------------------------------------------------


def _write_minute_lake(root, name: str, sessions: int, bars: int, price: float = 100.0):
    d = root / "intraday_minutes_1" / name / "date=x"
    d.mkdir(parents=True, exist_ok=True)
    lines = []
    for s in range(sessions):
        start = pd.Timestamp("2024-01-01 09:15", tz="Asia/Kolkata") + pd.Timedelta(days=s)
        for i in range(bars):
            ts = (start + pd.Timedelta(minutes=i)).isoformat()
            p = price + s + i * 0.01
            lines.append(json.dumps({"ts": ts, "open": p, "high": p + 1, "low": p - 1,
                                     "close": p, "volume": 100.0}))
    (d / "bars.jsonl").write_text("\n".join(lines) + "\n")


def test_the_loader_returns_an_outer_joined_panel_at_the_requested_interval(tmp_path) -> None:
    """One thin name must not delete a bar for every other name -- `align_closes`
    inner-joins, which is right for a pair and ruinous for a wide panel."""
    from data.research.bar_backtester import load_resampled_panels

    _write_minute_lake(tmp_path, "NSE_EQ_A", sessions=2, bars=60)
    _write_minute_lake(tmp_path, "NSE_EQ_B", sessions=1, bars=60)   # half the history

    closes, notional = load_resampled_panels(
        ["NSE_EQ_A", "NSE_EQ_B"], minutes=15, lake_root=tmp_path)

    assert list(closes.columns) == ["NSE_EQ_A", "NSE_EQ_B"]
    assert len(closes) == 2 * 4          # 60 bars -> 4 buckets, over 2 sessions
    # B is absent for the second session and stays NaN rather than being filled.
    assert closes["NSE_EQ_B"].isna().sum() == 4
    assert closes["NSE_EQ_A"].notna().all()


def test_daily_notional_is_a_daily_panel_regardless_of_the_bar_interval(tmp_path) -> None:
    """Capacity is about a SESSION's traded value. Aggregating it per bucket
    would answer a different question and shrink it by the bucket count."""
    from data.research.bar_backtester import load_resampled_panels

    _write_minute_lake(tmp_path, "NSE_EQ_A", sessions=3, bars=60, price=100.0)
    closes, notional = load_resampled_panels(["NSE_EQ_A"], minutes=15, lake_root=tmp_path)

    assert len(notional) == 3, "one row per session, not per bucket"
    assert len(closes) == 3 * 4
    # 60 bars x 100 volume x ~100 price, summed over the session.
    assert notional["NSE_EQ_A"].iloc[0] == pytest.approx(60 * 100.0 * 100.18, rel=0.02)


def test_the_loader_holds_one_instrument_at_a_time(tmp_path) -> None:
    """The whole point. `load_bars` returns every frame in one dict -- measured,
    875 names of 1-minute data is ~18.2 GB against ~8.8 GB free. This must stay
    bounded by the panel, not by the lake."""
    import tracemalloc
    from data.research.bar_backtester import load_resampled_panels

    for n in range(12):
        _write_minute_lake(tmp_path, f"NSE_EQ_N{n:02d}", sessions=3, bars=375)

    names = [f"NSE_EQ_N{n:02d}" for n in range(12)]
    tracemalloc.start()
    closes, _ = load_resampled_panels(names, minutes=15, lake_root=tmp_path)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    raw_bars = 12 * 3 * 375
    kept = closes.size
    assert kept == 12 * 3 * 25
    # Peak must be far below what holding all twelve raw frames would need.
    assert peak < raw_bars * 8 * 40, f"peak {peak:,} suggests frames were retained"


def test_an_instrument_below_the_bar_floor_is_dropped(tmp_path) -> None:
    """A name with a handful of prints is not a column, it is noise."""
    from data.research.bar_backtester import load_resampled_panels

    _write_minute_lake(tmp_path, "NSE_EQ_A", sessions=3, bars=60)
    _write_minute_lake(tmp_path, "NSE_EQ_THIN", sessions=1, bars=2)
    closes, _ = load_resampled_panels(["NSE_EQ_A", "NSE_EQ_THIN"], minutes=15,
                                      lake_root=tmp_path, min_bars=50)
    assert list(closes.columns) == ["NSE_EQ_A"]


# ---------------------------------------------------------------------------
# Panel loading: the fast paths must be indistinguishable from the slow one.
# ---------------------------------------------------------------------------


def _write_multi_name_lake(root, names, sessions=3, bars=20, seed=0):
    """A tiny synthetic intraday lake in the layout `load_bars` reads."""
    import numpy as np
    rng = np.random.default_rng(seed)
    for i, name in enumerate(names):
        stamps = []
        for d in range(sessions):
            day = pd.Timestamp("2024-01-01") + pd.Timedelta(days=d)
            t = day + pd.Timedelta(hours=9, minutes=15)
            for _ in range(bars):
                stamps.append(t)
                t += pd.Timedelta(minutes=1)
        index = pd.DatetimeIndex(stamps)
        close = 100.0 + i + np.cumsum(rng.normal(0, 0.2, len(index)))
        frame = pd.DataFrame({
            "ts": index,
            "open": close, "high": close + 0.1, "low": close - 0.1,
            "close": close, "volume": rng.integers(100, 900, len(index)).astype(float),
        })
        directory = root / "intraday_minutes_1" / name
        directory.mkdir(parents=True, exist_ok=True)
        frame.to_json(directory / "part.jsonl", orient="records", lines=True,
                      date_format="iso")


def test_parallel_loading_is_bit_identical_to_serial(tmp_path) -> None:
    """A13 is a PRE-DECLARED study. A loader that returned even a slightly
    different panel would make it a different study than the one declared, so
    this is the test that licenses using `workers > 1` for a declared run."""
    from data.research.bar_backtester import load_resampled_panels

    names = [f"NSE_EQ_N{i:03d}" for i in range(6)]
    _write_multi_name_lake(tmp_path, names)

    serial_c, serial_n = load_resampled_panels(
        names, minutes=5, lake_root=tmp_path, workers=1)
    parallel_c, parallel_n = load_resampled_panels(
        names, minutes=5, lake_root=tmp_path, workers=3)

    pd.testing.assert_frame_equal(serial_c, parallel_c, check_exact=True)
    pd.testing.assert_frame_equal(serial_n, parallel_n, check_exact=True)
    # Column ORDER is part of the panel's identity: pd.DataFrame(dict) takes
    # insertion order, and a permuted panel is a different object to every
    # downstream .iloc even though it holds the same numbers.
    assert list(serial_c.columns) == list(parallel_c.columns)


def test_the_cache_returns_exactly_what_it_stored(tmp_path) -> None:
    from data.research.bar_backtester import load_resampled_panels

    names = [f"NSE_EQ_N{i:03d}" for i in range(4)]
    _write_multi_name_lake(tmp_path, names, seed=3)
    cache = tmp_path / "cache"

    cold_c, cold_n = load_resampled_panels(
        names, minutes=5, lake_root=tmp_path, cache_dir=cache)
    assert list(cache.glob("panel_*.pkl")), "cold run wrote no cache entry"
    warm_c, warm_n = load_resampled_panels(
        names, minutes=5, lake_root=tmp_path, cache_dir=cache)

    pd.testing.assert_frame_equal(cold_c, warm_c, check_exact=True)
    pd.testing.assert_frame_equal(cold_n, warm_n, check_exact=True)


def test_the_cache_invalidates_when_the_lake_changes(tmp_path) -> None:
    """A cache that did not notice a backfill would leave every study reading a
    stale panel with nothing saying so -- the "silently redefined" hazard this
    repo keeps hitting. Keyed on file size and mtime, not the name list."""
    from data.research.bar_backtester import load_resampled_panels, panel_cache_key

    names = [f"NSE_EQ_N{i:03d}" for i in range(3)]
    _write_multi_name_lake(tmp_path, names, sessions=2, seed=5)
    key_args = dict(lake_root=tmp_path, unit="minutes", interval=1,
                    minutes=5, start=None, end=None, min_bars=0)
    before = panel_cache_key(names, **key_args)

    _write_multi_name_lake(tmp_path, names, sessions=4, seed=5)   # a backfill lands
    assert panel_cache_key(names, **key_args) != before

    cache = tmp_path / "cache"
    first, _ = load_resampled_panels(names, minutes=5, lake_root=tmp_path, cache_dir=cache)
    _write_multi_name_lake(tmp_path, names, sessions=6, seed=5)
    second, _ = load_resampled_panels(names, minutes=5, lake_root=tmp_path, cache_dir=cache)
    assert second.shape[0] > first.shape[0], "cache served a stale panel after a backfill"


def test_a_skipped_instrument_is_skipped_identically_on_both_paths(tmp_path) -> None:
    """The two paths must agree on which instruments are ABSENT, not only on the
    values of the ones present."""
    from data.research.bar_backtester import load_resampled_panels

    names = [f"NSE_EQ_N{i:03d}" for i in range(5)]
    _write_multi_name_lake(tmp_path, names, sessions=2, bars=10, seed=9)
    serial_c, _ = load_resampled_panels(
        names, minutes=5, lake_root=tmp_path, workers=1, min_bars=15)
    parallel_c, _ = load_resampled_panels(
        names, minutes=5, lake_root=tmp_path, workers=3, min_bars=15)
    assert list(serial_c.columns) == list(parallel_c.columns)
    pd.testing.assert_frame_equal(serial_c, parallel_c, check_exact=True)


def test_period_returns_assign_each_bar_to_the_rebalance_strictly_before_it() -> None:
    from data.research.bar_backtester import period_returns

    bars = pd.date_range("2026-01-01", periods=6, freq="D")
    pnl = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 6.0], index=bars)
    periods = period_returns(pnl, 100.0, [bars[1], bars[3]])
    # Bars 0-1 predate/are the first rebalance's decision bar: bar 0 is dropped,
    # bar 1's P&L was earned by the book held before it and is dropped with it.
    assert list(periods["start"]) == [bars[1], bars[3]]
    assert list(periods["end"]) == [bars[3], bars[5]]
    assert list(periods["ret"]) == [pytest.approx(0.07), pytest.approx(0.11)]


def test_the_deflation_block_measures_sharpe_and_moments_on_one_series() -> None:
    from data.research.bar_backtester import deflation_block, sample_kurtosis, sample_skewness

    series = np.array([0.02, -0.05, 0.03, 0.01, 0.04, -0.01, 0.02])
    block = deflation_block(series, "test")
    assert block["n"] == 7
    assert block["sharpe_per_observation"] == pytest.approx(series.mean() / series.std(ddof=1))
    assert block["skewness"] == sample_skewness(series)
    assert block["kurtosis"] == sample_kurtosis(series)
    assert deflation_block(np.array([0.01, 0.01, 0.01, 0.01]), "flat") is None


# --------------------------------------------------------------------------
# MFT-202: a parameter-free rebalance rule scores the same walk-forward as continuous
# --------------------------------------------------------------------------


def _rebalance_rule(lookback: int, rebalance: pd.DatetimeIndex, notional: float = 1e5):
    """Hold the best trailing-`lookback` name from each rebalance close to the next.
    No state carries between rebalances and nothing is fit, so a correct walk-
    forward must reproduce the continuous book exactly on every test bar."""
    def signal(frame: pd.DataFrame, _train: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame(np.nan, index=frame.index, columns=frame.columns)
        trailing = frame / frame.shift(lookback) - 1.0
        for day in rebalance:
            if day in frame.index and trailing.loc[day].notna().all():
                out.loc[day] = 0.0
                out.loc[day, trailing.loc[day].idxmax()] = notional
        return out.ffill().fillna(0.0)
    return signal


def test_walk_forward_equals_the_continuous_book_for_a_parameter_free_rule() -> None:
    from data.research.bar_backtester import InstrumentClass, run_backtest, run_purged_walk_forward
    rng = np.random.default_rng(7)
    index = pd.bdate_range("2018-01-01", periods=1500)
    closes = pd.DataFrame(100.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, (1500, 4)), axis=0)),
                          index=index, columns=list("ABCD"))
    rebalance = pd.DatetimeIndex(closes.groupby(closes.index.to_period("M")).tail(1).index)
    lookback, interval = 273, 21
    rule = _rebalance_rule(lookback, rebalance)
    continuous = run_backtest(closes, rule(closes, closes), instrument_class=InstrumentClass.EQUITY_DELIVERY).net_pnl

    def walk_forward(warmup: int, align: bool):
        outcome = run_purged_walk_forward(
            closes, rule, capital=1e5, n_splits=5, holding_bars=21, embargo_bars=5,
            instrument_class=InstrumentClass.EQUITY_DELIVERY, bars_per_year=252,
            warmup_bars=warmup, align_test_starts_to=rebalance if align else None)
        return outcome.test_net_pnl

    fixed = walk_forward(lookback + interval + 5 + 5, align=True)
    assert set(fixed.index) <= set(rebalance.union(closes.index))
    assert fixed.index[0] in rebalance  # each window opens on a decision date
    pd.testing.assert_series_equal(fixed, continuous.loc[fixed.index], check_names=False)
    # The pre-MFT-202 configuration (formation + 5, unaligned) does not.
    legacy = walk_forward(lookback + 5, align=False)
    assert not np.allclose(legacy.to_numpy(), continuous.loc[legacy.index].to_numpy())


def test_aligned_fold_starts_land_on_the_anchors_and_never_move_the_end() -> None:
    from data.research.bar_backtester import purged_walk_forward_splits
    anchors = list(range(0, 1000, 21))
    splits = purged_walk_forward_splits(1000, n_splits=5, holding_bars=21, embargo_bars=5, align_to=anchors)
    assert [s.test_start % 21 for s in splits] == [0] * len(splits)
    assert splits[-1].test_end == 1000
    assert all(a.test_end == b.test_start for a, b in zip(splits, splits[1:]))


def test_a_rebalance_book_deflation_series_is_dated_by_period_start() -> None:
    """MFT-213: the default per-rebalance series is keyed by period start, like the
    long-only excess series, so the block carries dated `periods` for alignment."""
    from data.research.bar_backtester import deflation_block, period_returns
    index = pd.bdate_range("2024-01-01", periods=100)
    pnl = pd.Series(np.sin(np.arange(100)) * 100.0, index=index)
    starts = list(index[::20])
    series = period_returns(pnl, 1e5, starts).set_index("start")["ret"]
    block = deflation_block(series, "net book return per rebalance period, out of sample")
    assert list(block["periods"]) == [str(d.date()) for d in starts]
