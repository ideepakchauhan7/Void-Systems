from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from data.research.liquid_universe import (
    UniverseParams,
    build_notional_panel,
    expand_to_panel,
    load_panel,
    membership_report,
    rebalance_dates,
    save_panel,
    select_universe,
    trailing_metrics,
)


def sessions(n: int, start: str = "2020-01-01") -> pd.DatetimeIndex:
    """Weekday-only dates, so month boundaries behave like a trading calendar."""
    return pd.bdate_range(start, periods=n)


def panel(spec: dict[str, float | list[float]], n: int = 300, start: str = "2020-01-01") -> pd.DataFrame:
    index = sessions(n, start)
    data = {}
    for name, value in spec.items():
        data[name] = np.full(n, float(value)) if np.isscalar(value) else np.asarray(value, dtype=float)
    return pd.DataFrame(data, index=index)


# --------------------------------------------------------------------------
# the no-lookahead guarantee
# --------------------------------------------------------------------------


def test_trailing_metrics_never_see_the_current_session() -> None:
    """The window for date t must end at t-1. Today's traded notional is not
    known until today's close."""
    values = [1.0] * 10 + [1_000_000.0] * 10
    notional = panel({"A": values}, n=20)

    # A one-session window makes the property exact: the metric at t is simply
    # the value at t-1, so a spike at t cannot possibly leak into it.
    single, _ = trailing_metrics(notional, lookback_sessions=1)
    assert single["A"].iloc[10] == pytest.approx(1.0)   # spike day, pre-spike value
    assert single["A"].iloc[11] == pytest.approx(1e6)
    assert np.allclose(single["A"].to_numpy()[1:], notional["A"].to_numpy()[:-1])

    median, traded = trailing_metrics(notional, lookback_sessions=3)
    # A 3-window median needs two large values to move, so it lifts at 12 rather
    # than 11 -- the point is only that it never lifts at 10, the spike itself.
    assert median["A"].iloc[10] == pytest.approx(1.0)
    assert median["A"].iloc[11] == pytest.approx(1.0)
    assert median["A"].iloc[12] > 1.0
    assert np.isnan(median["A"].iloc[0])   # nothing precedes the first session
    assert np.isnan(traded["A"].iloc[0])


def test_a_name_that_spikes_on_the_rebalance_day_is_not_selected_that_day() -> None:
    """The headline lookahead risk: a name that becomes liquid exactly at the
    rebalance must not be picked using that day's own volume."""
    n = 90
    quiet = np.full(n, 1.0)
    spiker = np.full(n, 1.0)
    rebalances = rebalance_dates(sessions(n))
    target = rebalances[1]
    index = sessions(n)
    position = index.get_loc(target)
    spiker[position:] = 1e12  # enormous from the rebalance session onward

    notional = pd.DataFrame({"QUIET": quiet, "SPIKE": spiker}, index=index)
    params = UniverseParams(lookback_sessions=5, min_traded_fraction=0.5, target_size=1, buffer_fraction=0.0)
    mask = select_universe(notional, params)

    # At the rebalance itself SPIKE is still judged on its quiet history, so it
    # cannot displace QUIET on a tie broken by column order.
    assert not bool(mask.loc[target, "SPIKE"])
    # By the following rebalance the spike is genuinely in the trailing window.
    assert bool(mask.loc[rebalances[2], "SPIKE"])


# --------------------------------------------------------------------------
# liquidity and trading-frequency filters
# --------------------------------------------------------------------------


def test_a_name_that_rarely_prints_is_excluded_however_large_its_prints() -> None:
    """A microcap that traded three times in size has a flattering median and is
    untradable. This is the filter that keeps the day_coverage tail out."""
    n = 120
    sporadic = np.full(n, np.nan)
    sporadic[::20] = 1e15  # prints once every 20 sessions, enormous each time
    notional = pd.DataFrame(
        {"LIQUID": np.full(n, 1e7), "SPORADIC": sporadic}, index=sessions(n)
    )

    params = UniverseParams(lookback_sessions=40, min_traded_fraction=0.8, target_size=5, buffer_fraction=0.0)
    mask = select_universe(notional, params)
    final = rebalance_dates(notional.index)[-1]

    assert bool(mask.loc[final, "LIQUID"])
    assert not bool(mask.loc[final, "SPORADIC"])


def test_ranking_prefers_the_more_liquid_name() -> None:
    notional = panel({"BIG": 1e9, "MID": 1e7, "SMALL": 1e5}, n=120)
    params = UniverseParams(lookback_sessions=20, min_traded_fraction=0.5, target_size=2, buffer_fraction=0.0)

    mask = select_universe(notional, params)
    final = rebalance_dates(notional.index)[-1]

    assert bool(mask.loc[final, "BIG"])
    assert bool(mask.loc[final, "MID"])
    assert not bool(mask.loc[final, "SMALL"])


def test_a_hard_notional_floor_can_empty_the_universe() -> None:
    notional = panel({"A": 1e5, "B": 2e5}, n=120)
    params = UniverseParams(
        lookback_sessions=20, min_traded_fraction=0.5, target_size=10,
        buffer_fraction=0.0, min_median_notional=1e9,
    )
    assert not select_universe(notional, params).to_numpy().any()


# --------------------------------------------------------------------------
# hysteresis
# --------------------------------------------------------------------------


def test_the_buffer_keeps_an_incumbent_that_slips_just_below_target() -> None:
    """Churn is a round trip paid for no alpha reason, so a name just outside
    the target stays until it falls past target*(1+buffer)."""
    n = 200
    index = sessions(n)
    rebalances = rebalance_dates(index)
    switch = index.get_loc(rebalances[3])

    # A starts liquid then slips to third place; target is 2.
    a = np.full(n, 1e9); a[switch:] = 3e7
    b = np.full(n, 8e8)
    c = np.full(n, 5e7)
    notional = pd.DataFrame({"A": a, "B": b, "C": c}, index=index)

    buffered = select_universe(notional, UniverseParams(
        lookback_sessions=10, min_traded_fraction=0.5, target_size=2, buffer_fraction=1.0))
    strict = select_universe(notional, UniverseParams(
        lookback_sessions=10, min_traded_fraction=0.5, target_size=2, buffer_fraction=0.0))

    later = rebalances[5]
    assert bool(buffered.loc[later, "A"])       # rank 3 <= target*(1+1.0) = 4
    assert not bool(strict.loc[later, "A"])     # rank 3 > 2


def test_buffer_reduces_measured_turnover() -> None:
    rng = np.random.default_rng(3)
    n, names = 400, 30
    index = sessions(n)
    # Notional wanders, so ranks near the cutoff cross back and forth.
    data = {
        f"N{i:02d}": np.exp(np.cumsum(rng.normal(0, 0.15, n)) + rng.normal(15, 1.0))
        for i in range(names)
    }
    notional = pd.DataFrame(data, index=index)

    base = dict(lookback_sessions=20, min_traded_fraction=0.5, target_size=10)
    strict = membership_report(
        select_universe(notional, UniverseParams(**base, buffer_fraction=0.0)), notional)
    buffered = membership_report(
        select_universe(notional, UniverseParams(**base, buffer_fraction=0.5)), notional)

    assert buffered["entries_per_rebalance_mean"] < strict["entries_per_rebalance_mean"]


# --------------------------------------------------------------------------
# shape, alignment, plumbing
# --------------------------------------------------------------------------


def test_membership_is_held_between_rebalances_and_empty_before_the_first() -> None:
    notional = panel({"A": 1e9, "B": 1e8}, n=150)
    mask = select_universe(notional, UniverseParams(lookback_sessions=10, min_traded_fraction=0.5, target_size=1))

    assert mask.shape == notional.shape
    assert mask.index.equals(notional.index)
    first = rebalance_dates(notional.index)[0]
    assert not mask.loc[: first - pd.Timedelta(days=1)].to_numpy().any()
    # Membership is constant between two consecutive rebalances.
    r1, r2 = rebalance_dates(notional.index)[1:3]
    between = mask.loc[r1:r2].iloc[:-1]
    assert between.nunique().max() == 1


def test_expand_to_panel_broadcasts_to_both_rows_of_a_session() -> None:
    mask = pd.DataFrame(
        [[True, False], [False, True]],
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
        columns=["A", "B"],
    )
    panel_index = pd.DatetimeIndex(
        ["2024-01-02 09:15", "2024-01-02 15:30", "2024-01-03 09:15", "2024-01-03 15:30"],
        tz="Asia/Kolkata",
    )

    expanded = expand_to_panel(mask, panel_index)

    assert expanded.index.equals(panel_index)
    assert list(expanded["A"]) == [True, True, False, False]
    assert list(expanded["B"]) == [False, False, True, True]


def test_rebalance_dates_are_the_last_session_of_each_month() -> None:
    index = sessions(70, start="2020-01-01")
    dates = rebalance_dates(index)
    assert len(dates) >= 3
    for date in dates[:-1]:
        following = index[index > date]
        assert following[0].month != date.month


def test_panel_cache_round_trips(tmp_path) -> None:
    notional = panel({"A": 1e9, "B": 1e8}, n=40)
    path = save_panel(notional, tmp_path / "cache.npz")
    restored = load_panel(path)
    pd.testing.assert_frame_equal(restored, notional, check_freq=False)


def test_sparse_dates_are_dropped_from_the_panel(tmp_path) -> None:
    """A date reachable only by a couple of microcaps is a data artifact, not a
    session, and would add a spurious row to every rolling window."""
    root = tmp_path / "intraday_days_1"
    for i in range(25):
        directory = root / f"NSE_EQ_N{i:02d}"
        directory.mkdir(parents=True)
        rows = [{"ts": "2024-01-02T00:00:00+05:30", "close": 10.0, "volume": 100.0}]
        if i < 2:  # only two names print on the second date
            rows.append({"ts": "2024-01-03T00:00:00+05:30", "close": 10.0, "volume": 100.0})
        (directory / "d.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    built = build_notional_panel(tmp_path, min_names_per_date=20)

    assert list(built.index.strftime("%Y-%m-%d")) == ["2024-01-02"]
    assert built.shape[1] == 25


def test_invalid_params_are_rejected() -> None:
    with pytest.raises(ValueError):
        UniverseParams(lookback_sessions=1)
    with pytest.raises(ValueError):
        UniverseParams(min_traded_fraction=1.5)
    with pytest.raises(ValueError):
        UniverseParams(target_size=0)
    with pytest.raises(ValueError):
        UniverseParams(buffer_fraction=-0.1)


# --------------------------------------------------------------------------
# build_notional_panel on intraday data
# --------------------------------------------------------------------------


def _write_bars(root, name: str, bars: list[tuple[str, float, float]]) -> None:
    """bars: (ts, close, volume). One JSONL file, the shape the lake writes."""
    directory = root / name / "date=x"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "bars.jsonl").open("w", encoding="utf-8") as handle:
        for ts, close, volume in bars:
            handle.write(json.dumps({"ts": ts, "close": close, "volume": volume}) + "\n")


def test_a_session_of_minute_bars_sums_rather_than_overwrites(tmp_path) -> None:
    """The defect: `series[row["ts"][:10]] = close * volume` ASSIGNS, so on a
    minute panel all 375 bars of a session overwrite one dict slot and the panel
    holds one arbitrary minute's notional instead of the day's. It is invisible
    on daily data, where there is one bar per date -- and it silently returns a
    plausible, entirely wrong liquidity ranking on minute data."""
    root = tmp_path / "intraday_minutes_1"
    for n in range(20):
        _write_bars(root, f"NSE_EQ_NAME{n:02d}", [
            (f"2024-01-02T{9 + h:02d}:15:00+05:30", 100.0, 10.0) for h in range(6)
        ])
    built = build_notional_panel(tmp_path, unit="minutes", interval=1)
    assert not built.empty
    # 6 bars x 100 x 10 = 6,000 for the session, not 1,000 from a single bar.
    assert built.iloc[0, 0] == pytest.approx(6_000.0)


def test_daily_notional_is_unchanged_by_the_summing_fix(tmp_path) -> None:
    """One bar per session must still give exactly that bar's notional, or the
    fix would silently rescore every recorded daily result."""
    root = tmp_path / "intraday_days_1"
    for n in range(20):
        _write_bars(root, f"NSE_EQ_NAME{n:02d}", [
            ("2024-01-02T00:00:00+05:30", 250.0, 400.0),
            ("2024-01-03T00:00:00+05:30", 250.0, 800.0),
        ])
    built = build_notional_panel(tmp_path, unit="days", interval=1)
    assert built.iloc[0, 0] == pytest.approx(100_000.0)
    assert built.iloc[1, 0] == pytest.approx(200_000.0)


def test_a_parquet_instrument_is_read_not_skipped(tmp_path) -> None:
    """The lake mixes formats -- `write_parquet_or_jsonl` picks by whether the
    WRITING interpreter had an engine, and on the minute lake that left 15,468
    parquet files against 14,061 jsonl. Globbing jsonl only made 505 instruments
    silently absent from the liquidity ranking while their data sat on disk."""
    import pandas as _pd
    root = tmp_path / "intraday_days_1"
    for n in range(20):
        _write_bars(root, f"NSE_EQ_NAME{n:02d}", [("2024-01-02T00:00:00+05:30", 10.0, 10.0)])
    d = root / "NSE_EQ_PARQ" / "date=x"
    d.mkdir(parents=True, exist_ok=True)
    _pd.DataFrame({"ts": ["2024-01-02T00:00:00+05:30"], "close": [200.0],
                   "volume": [300.0]}).to_parquet(d / "bars.parquet", index=False)

    built = build_notional_panel(tmp_path, unit="days", interval=1)
    assert "NSE_EQ_PARQ" in built.columns
    assert built["NSE_EQ_PARQ"].iloc[0] == pytest.approx(60_000.0)


def test_an_unreadable_parquet_raises_rather_than_shortening_a_column(tmp_path) -> None:
    """A corrupt or engine-less parquet must not degrade to a missing column."""
    root = tmp_path / "intraday_days_1"
    for n in range(20):
        _write_bars(root, f"NSE_EQ_NAME{n:02d}", [("2024-01-02T00:00:00+05:30", 10.0, 10.0)])
    d = root / "NSE_EQ_BAD" / "date=x"
    d.mkdir(parents=True, exist_ok=True)
    (d / "bars.parquet").write_bytes(b"not a parquet file")
    with pytest.raises(RuntimeError, match="parquet"):
        build_notional_panel(tmp_path, unit="days", interval=1)
