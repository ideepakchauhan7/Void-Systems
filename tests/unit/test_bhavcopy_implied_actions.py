from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.bhavcopy_implied_actions import (
    ACTION_LIKE_MOVE,
    adjusted_closes,
    assign_keys,
    detect,
    formation_signal,
    synthetic,
    void_straddlers,
)

NO_CHANGES = pd.DataFrame(columns=["old", "new", "date"])


@pytest.fixture(scope="module")
def det() -> pd.DataFrame:
    return detect(assign_keys(synthetic(), NO_CHANGES))


def events(det: pd.DataFrame, symbol: str) -> pd.DataFrame:
    return det[(det["symbol"] == symbol) & (det["outcome"] != "")]


def test_bonus_one_for_one_is_adjusted_by_half(det):
    hit = events(det, "S01")
    assert list(hit["outcome"]) == ["adjust"]
    assert hit["factor"].iloc[0] == pytest.approx(0.5)


def test_split_ten_to_two_is_adjusted_by_a_fifth(det):
    hit = events(det, "S02")
    assert list(hit["outcome"]) == ["adjust"]
    assert hit["factor"].iloc[0] == pytest.approx(0.2)


def test_adjusted_series_is_continuous_across_both(det):
    closes, _ = adjusted_closes(det)
    for name in ("S01", "S02"):
        assert abs(closes[name].pct_change(fill_method=None).iloc[60]) < 0.05


def test_crash_that_trades_through_is_flagged_not_adjusted(det):
    hit = events(det, "S03")
    assert list(hit["outcome"]) == ["flag"]
    assert hit["factor"].isna().all()
    assert hit["ret"].isna().all()          # a flagged day carries no return


def test_market_wide_fall_triggers_nothing(det):
    day = sorted(det["date"].unique())[90]
    assert (det.loc[det["date"] == day, "outcome"] == "").all()


def test_trading_gap_does_not_split_identity(det):
    rows = det[det["symbol"] == "S04"]
    assert rows["key"].nunique() == 1
    assert (rows["outcome"] == "").all()


def test_shallow_bonus_and_same_size_crash_are_never_adjusted(det):
    # Run 3 calibration found no confirmation precise enough to adjust a
    # 0.75-0.909 factor (best in-sample precision 0.67 in the universe), so a
    # confirmed 1:4 bonus passes unadjusted -- and so must a -20% fall on
    # crash volume, the error that matters.
    for name in ("S05", "S06"):
        rows = det[det["symbol"] == name]
        assert (rows["outcome"] != "adjust").all(), name
        assert rows["factor"].isna().all(), name


def test_symbol_change_folds_old_rows_forward_and_leaves_reuse_alone():
    frame = pd.DataFrame({
        "date": pd.to_datetime(["2010-01-04", "2010-01-05", "2010-01-06", "2012-01-02"]),
        "symbol": ["OLDCO", "NEWCO", "NEWCO", "OLDCO"], "isin": "",
        "open": 10.0, "close": 10.0, "volume": 100.0,
    })
    changes = pd.DataFrame({"old": ["OLDCO"], "new": ["NEWCO"], "date": [pd.Timestamp("2010-01-05")]})
    keys = assign_keys(frame, changes).set_index("date")["key"]
    assert keys.loc["2010-01-04"] == keys.loc["2010-01-06"] == "NEWCO"
    assert keys.loc["2012-01-02"] == "OLDCO"   # the ticker reused after the rename


def test_flag_voids_only_the_windows_that_contain_it():
    days = pd.bdate_range("2020-01-01", periods=700)
    closes = pd.DataFrame({"A": np.linspace(100, 200, 700)}, index=days)
    flags = pd.DataFrame({"A": 0.0}, index=days)
    flags.iloc[300, 0] = -0.3                  # one flagged day, session 300
    signal, low, high = formation_signal(closes, flags)
    flagged = (high["A"] > low["A"]).to_numpy()
    # the jump into session 300 sits in the 12-1 window (t-272 .. t-21) of the
    # rebalances at sessions 321..572 only
    assert np.flatnonzero(flagged).tolist() == list(range(321, 573))
    clean = ~flagged[273:]                     # unflagged windows: range collapses to the value
    assert np.allclose(signal["A"].to_numpy()[273:][clean], low["A"].to_numpy()[273:][clean])


def test_straddle_voiding_drops_only_names_that_could_cross_the_boundary():
    names = [f"N{i}" for i in range(10)]
    signal = pd.Series(np.arange(10) / 10.0, index=names)   # top quintile: N8, N9
    low, high = signal.copy(), signal.copy()
    low["N9"] = 0.0                            # a real-looking fall could put N9 out
    high["N0"] = 0.05                          # a small flag far below: cannot reach
    high["N1"] = np.expm1(ACTION_LIKE_MOVE)    # an action-like flag: could be anything
    out = void_straddlers(signal, low, high)
    assert np.isnan(out["N9"]) and np.isnan(out["N1"])
    assert out["N0"] == pytest.approx(0.0) and out["N8"] == pytest.approx(0.8)
