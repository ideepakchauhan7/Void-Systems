from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.futures_series import (
    ContractBars,
    continuous_minute_series,
    continuous_series,
    naive_splice_bias_bps,
    roll_diagnostics,
    select_active_contract,
)


def contract(key: str, expiry: str, dates: list[str], opens: list[float], closes: list[float]) -> ContractBars:
    index = pd.to_datetime(dates)
    bars = pd.DataFrame(
        {"open": opens, "close": closes,
         "high": np.maximum(opens, closes), "low": np.minimum(opens, closes),
         "volume": [1000.0] * len(dates)},
        index=index,
    )
    return ContractBars(instrument_key=key, expiry=pd.Timestamp(expiry), bars=bars)


def two_overlapping_contracts(basis: float = 50.0):
    """Two contracts trading the same underlying over overlapping sessions, the
    far one priced `basis` higher for cost of carry."""
    dates = [f"2025-01-{d:02d}" for d in range(1, 11)]
    near_open = [100.0 + i for i in range(10)]
    near_close = [100.5 + i for i in range(10)]
    far_open = [o + basis for o in near_open]
    far_close = [c + basis for c in near_close]
    near = contract("NEAR", "2025-01-08", dates[:8], near_open[:8], near_close[:8])
    far = contract("FAR", "2025-02-08", dates, far_open, far_close)
    return near, far


# --------------------------------------------------------------------------
# roll selection
# --------------------------------------------------------------------------


def test_the_near_contract_is_held_until_the_buffer_then_the_far_one() -> None:
    near, far = two_overlapping_contracts()
    active = select_active_contract([near, far], roll_buffer_sessions=3)

    assert active.iloc[0] == "NEAR"
    assert active.iloc[-1] == "FAR"
    # Exactly one switch, and it never switches back.
    switches = (active != active.shift()).sum() - 1
    assert switches == 1


def test_a_larger_buffer_rolls_earlier() -> None:
    near, far = two_overlapping_contracts()
    early = select_active_contract([near, far], roll_buffer_sessions=5)
    late = select_active_contract([near, far], roll_buffer_sessions=1)

    first_far_early = list(early).index("FAR")
    first_far_late = list(late).index("FAR")
    assert first_far_early < first_far_late


def test_no_contracts_yields_nothing() -> None:
    assert select_active_contract([]).empty
    assert continuous_series([]).empty


# --------------------------------------------------------------------------
# the roll gap
# --------------------------------------------------------------------------


def test_the_roll_does_not_manufacture_a_return() -> None:
    """The failure this module exists to prevent. Splicing prices end to end
    books the basis as a return on the roll date, with a systematic sign, which
    a directional strategy then reads as a persistent edge."""
    near, far = two_overlapping_contracts(basis=50.0)
    series = continuous_series([near, far], roll_buffer_sessions=3)

    overnight = (series["open"] / series["close"].shift(1) - 1.0).dropna()
    # Every session in the fixture moves by the same small amount; a 50-point
    # basis jump would be an order of magnitude larger than any of them.
    assert overnight.abs().max() < 0.02

    # And the bias that was avoided is reported rather than hidden.
    bias = naive_splice_bias_bps([near, far], roll_buffer_sessions=3)
    assert bias > 1000.0   # ~50 on ~107 is enormous, which is the point


def test_segment_returns_come_from_one_contract() -> None:
    """A1 splits the session into close->open and open->close. On a roll date the
    previous close belongs to the OLD contract, so the overnight return has to be
    taken against the NEW contract's own previous close."""
    near, far = two_overlapping_contracts(basis=50.0)
    series = continuous_series([near, far], roll_buffer_sessions=3)
    active = select_active_contract([near, far], roll_buffer_sessions=3)

    roll_date = series.index[series["roll"].to_numpy()][0]
    position = list(series.index).index(roll_date)

    far_bars = far.bars
    previous_far_close = float(far_bars.loc[far_bars.index < roll_date, "close"].iloc[-1])
    expected_overnight = float(far_bars.loc[roll_date, "open"]) / previous_far_close - 1.0
    actual_overnight = float(series["open"].iloc[position] / series["close"].iloc[position - 1] - 1.0)

    assert actual_overnight == pytest.approx(expected_overnight, abs=1e-12)
    assert active.loc[roll_date] == "FAR"


def test_intraday_return_is_reproduced_exactly() -> None:
    near, far = two_overlapping_contracts()
    series = continuous_series([near, far], roll_buffer_sessions=3)
    active = select_active_contract([near, far], roll_buffer_sessions=3)
    by_key = {"NEAR": near.bars, "FAR": far.bars}

    for date, key in active.items():
        bars = by_key[key]
        expected = float(bars.loc[date, "close"]) / float(bars.loc[date, "open"]) - 1.0
        actual = float(series.loc[date, "close"] / series.loc[date, "open"] - 1.0)
        assert actual == pytest.approx(expected, abs=1e-12)


def test_the_first_session_opens_flat_rather_than_inventing_a_return() -> None:
    near, _ = two_overlapping_contracts()
    series = continuous_series([near], roll_buffer_sessions=0)
    assert series["open"].iloc[0] == pytest.approx(100.0)


# --------------------------------------------------------------------------
# diagnostics
# --------------------------------------------------------------------------


def test_roll_diagnostics_report_what_happened() -> None:
    near, far = two_overlapping_contracts()
    series = continuous_series([near, far], roll_buffer_sessions=3)

    report = roll_diagnostics([near, far], series)

    assert report["contracts"] == 2
    assert report["rolls"] == 1
    assert report["sessions"] == len(series)
    assert len(report["roll_dates"]) == 1


def test_a_single_contract_has_no_roll_and_no_bias() -> None:
    near, _ = two_overlapping_contracts()
    series = continuous_series([near], roll_buffer_sessions=0)
    assert not series["roll"].any()
    assert naive_splice_bias_bps([near], roll_buffer_sessions=0) == 0.0


def test_a_contract_quoted_twice_on_one_session_is_collapsed() -> None:
    """Real expired-contract candles carry duplicate dates. Left alone,
    bars.loc[date, col] returns a Series and every scalar conversion downstream
    fails -- which is exactly how this surfaced, on data the synthetic fixtures
    had no reason to mimic."""
    dates = ["2025-01-01", "2025-01-02", "2025-01-02", "2025-01-03"]
    doubled = contract("DUP", "2025-01-10", dates, [100.0, 101.0, 101.0, 102.0],
                       [100.5, 101.5, 101.5, 102.5])

    assert not doubled.bars.index.has_duplicates
    assert len(doubled.bars) == 3

    series = continuous_series([doubled], roll_buffer_sessions=0)
    assert len(series) == 3
    assert np.isfinite(series["close"].to_numpy()).all()


# --------------------------------------------------------------------------
# minute-native construction
# --------------------------------------------------------------------------


def minute_contract(key: str, expiry: str, sessions: list[str], base: float,
                    bars_per_session: int = 4) -> ContractBars:
    """One contract quoting `bars_per_session` minute bars a session, drifting up
    by one unit per bar so every bar-to-bar return is unambiguous."""
    stamps, opens, closes = [], [], []
    level = base
    for session in sessions:
        start = pd.Timestamp(f"{session} 09:15")
        for i in range(bars_per_session):
            stamps.append(start + pd.Timedelta(minutes=i))
            opens.append(level)
            closes.append(level + 1.0)
            level += 1.0
    index = pd.DatetimeIndex(stamps)
    bars = pd.DataFrame(
        {"open": opens, "close": closes,
         "high": np.maximum(opens, closes), "low": np.minimum(opens, closes),
         "volume": [10.0] * len(stamps)},
        index=index,
    )
    return ContractBars(instrument_key=key, expiry=pd.Timestamp(expiry), bars=bars)


def two_overlapping_minute_contracts(basis: float = 500.0):
    sessions = [f"2025-01-{d:02d}" for d in range(1, 9)]
    near = minute_contract("NEAR", "2025-01-06", sessions[:6], base=100.0)
    far = minute_contract("FAR", "2025-02-06", sessions, base=100.0 + basis)
    return near, far


def proportional_minute_pair(premium: float):
    """Near and far quoting the SAME return stream, the far at a constant
    multiplicative premium. Bar-to-bar returns are then identical in both
    contracts, so any difference in the continuous series is a roll artifact and
    nothing else -- which is exactly what this needs to isolate."""
    sessions = [f"2025-01-{d:02d}" for d in range(1, 9)]
    near = minute_contract("NEAR", "2025-01-06", sessions[:6], base=100.0)
    far_bars = near.bars.reindex(
        minute_contract("FAR", "2025-02-06", sessions, base=100.0).bars.index)
    # Extend the near path over the far's extra sessions by continuing the drift,
    # then scale the whole thing by the premium.
    far_bars = far_bars.ffill()
    tail = far_bars.index[far_bars.isna().any(axis=1)]
    assert tail.empty
    far = ContractBars(instrument_key="FAR", expiry=pd.Timestamp("2025-02-06"),
                       bars=far_bars * premium)
    return near, far


def test_a_minute_roll_invents_no_return_however_large_the_basis() -> None:
    """The whole point of the construction, and the reason a minute version had to
    be written rather than the daily one reused: the size of the basis must leave
    no trace whatsoever in the returns."""
    small = continuous_minute_series(list(proportional_minute_pair(1.01)),
                                     roll_buffer_sessions=2)
    wide = continuous_minute_series(list(proportional_minute_pair(50.0)),
                                    roll_buffer_sessions=2)
    a = small["close"].pct_change().dropna().to_numpy()
    b = wide["close"].pct_change().dropna().to_numpy()
    assert len(a) == len(b) > 0
    assert np.allclose(a, b, atol=1e-12)


def test_the_roll_is_marked_once_not_on_every_bar_of_the_session() -> None:
    """375 roll flags a day would make any roll count meaningless."""
    series = continuous_minute_series(list(two_overlapping_minute_contracts()),
                                      roll_buffer_sessions=2)
    rolls = series.index[series["roll"].to_numpy()]
    assert len(rolls) == 1
    # And it lands on a session's first bar, never mid-session.
    assert rolls[0].time() == pd.Timestamp("2025-01-01 09:15").time()


def test_the_daily_construction_treats_every_minute_as_its_own_session() -> None:
    """Why `continuous_series` cannot simply be pointed at a minute index. It
    decomposes each ROW into an overnight and an intraday segment, so on a minute
    panel it reads one session -- and one overnight gap -- per minute. The fixture
    has 8 calendar sessions; the daily path returns far more rows than that, each
    carrying a fabricated close-to-open segment."""
    near, far = two_overlapping_minute_contracts()
    calendar_sessions = len({t.date() for t in near.bars.index} | {t.date() for t in far.bars.index})
    daily = continuous_series([near, far], roll_buffer_sessions=2)
    assert calendar_sessions == 8
    assert len(daily) > 3 * calendar_sessions


def test_intrabar_shape_survives_the_rescaling() -> None:
    """Levels are synthetic; the bar's own high/low relationship must not be."""
    series = continuous_minute_series(list(two_overlapping_minute_contracts()),
                                      roll_buffer_sessions=2)
    assert (series["high"] >= series["low"] - 1e-9).all()
    assert (series["high"] >= series["close"] - 1e-9).all()
    assert (series["low"] <= series["close"] + 1e-9).all()


def test_oi_change_is_measured_within_one_contract_never_across_a_roll() -> None:
    near, far = two_overlapping_minute_contracts()
    near_bars = near.bars.assign(oi=1_000.0 + np.arange(len(near.bars)))
    # The far contract carries a vastly larger book, so an OI change taken across
    # the roll would show a +1e6 "buildup" that nobody actually traded.
    far_bars = far.bars.assign(oi=1_000_000.0 + 2.0 * np.arange(len(far.bars)))
    series = continuous_minute_series(
        [ContractBars(near.instrument_key, near.expiry, near_bars),
         ContractBars(far.instrument_key, far.expiry, far_bars)],
        roll_buffer_sessions=1)
    rolled = series.index[series["roll"].to_numpy()]
    assert len(rolled) == 1
    assert series.loc[rolled[0], "oi_change"] == pytest.approx(2.0)
    assert series["oi_change"].abs().max() <= 2.0
