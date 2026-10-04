"""P2 (2026-10-05): a delta hedge must reduce variance, in every hedged study.

A12 and M1 hedged with the wrong sign for a month (research log 139): the
"hedged" book had MORE variance than the straddle alone and nothing failed.
These tests price straddles on synthetic GBM paths with Black-Scholes at the
realised vol, so a correct hedge removes most of the straddle's variance and a
reversed one adds to it. The book is large so lot rounding (P3) is immaterial
here; the lot helpers are tested on their own below.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from data.research import intraday_straddle_study as intraday
from data.research import straddle_study
from data.research.black_scholes import (
    DEFAULT_RATE,
    call_price,
    lot_quantised_delta,
    put_price,
    whole_lots,
)

VOL = 0.15
LOT = 75
BIG_BOOK = 5_000_000_000.0


def _hedge_checks(straddle_bps: np.ndarray, hedge_bps: np.ndarray) -> None:
    gross = straddle_bps + hedge_bps
    assert np.corrcoef(straddle_bps, hedge_bps)[0, 1] < -0.5
    assert gross.var() < 0.5 * straddle_bps.var()


def _intraday_frames(sessions: int = 40, seed: int = 7) -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(seed)
    step = VOL / math.sqrt(252 * 375)
    spot_parts, rows = [], []
    for day in pd.bdate_range("2025-01-06", periods=sessions):
        stamps = pd.date_range(day + pd.Timedelta("9h15m"), day + pd.Timedelta("15h29m"), freq="1min")
        path = 24_000.0 * np.exp(np.cumsum(rng.normal(-0.5 * step**2, step, len(stamps))))
        spot_parts.append(pd.Series(path, index=stamps))
        expiry = (day + pd.Timedelta(days=3)).strftime("%Y-%m-%d")
        expiry_ts = pd.Timestamp(expiry) + intraday.EXPIRY_CLOSE
        strike = round(float(path[stamps.get_loc(day + pd.Timedelta("11h"))]) / 50.0) * 50.0
        for stamp, level in zip(stamps, path):
            years = (expiry_ts - stamp).total_seconds() / (365.0 * 86400.0)
            for kind, price in (("CE", call_price), ("PE", put_price)):
                rows.append((stamp, expiry, strike, kind, price(level, strike, years, VOL, DEFAULT_RATE),
                             24_000.0, LOT))
    options = pd.DataFrame(rows, columns=["ts", "expiry", "strike", "type", "close", "spot_ref", "lot_size"])
    return options, pd.concat(spot_parts)


def test_intraday_hedge_reduces_variance() -> None:
    options, spot = _intraday_frames()
    trades = intraday.build_session_trades(options, spot, notional=BIG_BOOK)
    assert len(trades) >= 30
    _hedge_checks(np.array([t.straddle_bps for t in trades]), np.array([t.hedge_bps for t in trades]))


def test_daily_hedge_reduces_variance() -> None:
    rng = np.random.default_rng(11)
    step = VOL / math.sqrt(252)
    dates = pd.bdate_range("2023-01-02", periods=1_200)
    spot = pd.Series(24_000.0 * np.exp(np.cumsum(rng.normal(-0.5 * step**2, step, len(dates)))), index=dates)
    straddles = []
    for start in range(0, len(dates) - 6, 6):
        held = dates[start:start + 6]
        expiry = held[-1]
        strike = round(float(spot[held[0]]) / 50.0) * 50.0
        path = tuple(
            (str(d.date()),
             call_price(spot[d], strike, (expiry - d).days / 365.0, VOL, DEFAULT_RATE)
             + put_price(spot[d], strike, (expiry - d).days / 365.0, VOL, DEFAULT_RATE))
            for d in held)
        straddles.append(straddle_study.Straddle(
            expiry=str(expiry.date()), entry_date=str(held[0].date()), exit_date=str(expiry.date()),
            strike=strike, spot_at_entry=float(spot[held[0]]), entry_premium=path[0][1],
            exit_premium=path[-1][1], path=path, lot_size=LOT))
    results = straddle_study.evaluate_hedged(straddles, spot, spot.pct_change(),
                                             gross_notional=BIG_BOOK, slippage_bps=0.0)
    assert len(results) >= 150
    _hedge_checks(results["straddle_bps"].to_numpy(), results["hedge_bps"].to_numpy())


def test_lot_helpers_hold_whole_lots_inside_the_book() -> None:
    assert whole_lots(5_000_000.0, 25_000.0, 75) == 2       # 2.67 lots rounds DOWN
    assert whole_lots(1_000_000.0, 25_000.0, 75) == 0
    assert whole_lots(5_000_000.0, 25_000.0, 0) == 0
    units = 150.0
    for delta in (0.0, 0.1, 0.24, 0.26, -0.3, 0.9):
        held = lot_quantised_delta(delta, units, 75) * units
        assert held % 75 == 0
        assert abs(held - delta * units) <= 37.5
