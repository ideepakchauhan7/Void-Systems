from __future__ import annotations

import pandas as pd
import pytest

from data.research.bhavcopy_implied_actions import adjusted_closes, assign_keys, detect, synthetic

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
        assert abs(closes[name].pct_change().iloc[60]) < 0.05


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
