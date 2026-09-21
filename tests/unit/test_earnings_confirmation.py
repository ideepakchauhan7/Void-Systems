from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.earnings_confirmation_study import (
    CONFIRM_CONSTRUCTION,
    CONFIRM_HOLDING,
    CONFIRM_LEG,
    declared_cell,
    mask_from_first_impossible_print,
)
from data.research.earnings_signal import (
    CONSTRUCTIONS,
    HOLDING_SESSIONS,
    LEGS,
    names_with_impossible_prints,
)

SESSIONS = pd.DatetimeIndex(pd.bdate_range("2024-01-01", periods=200))
NAMES = [f"NSE_EQ_{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXY"]


def panel(seed: int = 3, vol: float = 0.01) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0, vol, size=(len(SESSIONS), len(NAMES)))
    return pd.DataFrame(100.0 * np.exp(np.cumsum(steps, axis=0)),
                        index=SESSIONS, columns=NAMES)


# --------------------------------------------------------------------------
# nothing may be tuned -- enforced, not intended
# --------------------------------------------------------------------------


def test_the_confirmed_cell_is_one_a8_actually_declared() -> None:
    """A configuration invented for the confirmation would be a 13th trial
    wearing a 1st's label. This is the check that makes 'nothing was tuned'
    verifiable rather than asserted."""
    assert CONFIRM_HOLDING in HOLDING_SESSIONS
    assert CONFIRM_CONSTRUCTION in CONSTRUCTIONS
    assert CONFIRM_LEG in LEGS


def test_the_declared_cell_matches_a8s_surviving_label() -> None:
    """Gate 9 moved the candidate from the 21-session hold to the 5-session one:
    the h21 early era reads t = 0.95 and the h5 early era t = 2.10."""
    assert declared_cell(50_000_000.0).label == "a8pead_h5_graded_neutral"


def test_any_declared_hold_can_be_confirmed_but_only_a_declared_one() -> None:
    """The hold is selectable because gate 9 changed which cell is the candidate.
    It stays constrained to the grid A8 actually ran, so a confirmation cannot
    quietly become a new trial."""
    assert declared_cell(50_000_000.0, 21).label == "a8pead_h21_graded_neutral"
    with pytest.raises(ValueError):
        declared_cell(50_000_000.0, 13)


def test_every_reference_row_names_a_declared_hold() -> None:
    """The numbers each run is read against must correspond to cells A8 ran."""
    from data.research.earnings_confirmation_study import A8_REFERENCE

    assert set(A8_REFERENCE) <= set(HOLDING_SESSIONS)
    for row in A8_REFERENCE.values():
        assert {"net_edge_bps", "round_trips", "test_sharpe", "early_t", "late_t"} <= set(row)


def test_an_undeclared_cell_cannot_be_built(monkeypatch) -> None:
    """If someone edits CONFIRM_HOLDING to a value A8 never ran, the module must
    refuse rather than quietly confirm something else."""
    import data.research.earnings_confirmation_study as module

    monkeypatch.setattr(module, "CONFIRM_HOLDING", 13)
    with pytest.raises(ValueError):
        module.declared_cell(50_000_000.0)


# --------------------------------------------------------------------------
# the point-in-time corrupt-name filter
# --------------------------------------------------------------------------


def test_data_before_the_first_bad_print_is_kept() -> None:
    """The whole point of the point-in-time variant: a live desk in 2016 had no
    reason to distrust a series that goes wrong in 2020."""
    closes = panel()
    column = closes.columns.get_loc("NSE_EQ_A")
    closes.iloc[150, column] = 0.0
    masked, affected = mask_from_first_impossible_print(closes)

    assert affected == 1
    assert masked["NSE_EQ_A"].iloc[:150].notna().all()


def test_data_from_the_first_bad_print_onward_is_dropped() -> None:
    closes = panel()
    column = closes.columns.get_loc("NSE_EQ_A")
    closes.iloc[150, column] = 0.0
    masked, _ = mask_from_first_impossible_print(closes)

    assert masked["NSE_EQ_A"].iloc[150:].isna().all()


def test_a_name_is_cut_at_its_FIRST_bad_print_not_its_worst() -> None:
    """A placeholder block starts before it ends; cutting at the largest move
    would leave the leading placeholders in the series."""
    closes = panel()
    column = closes.columns.get_loc("NSE_EQ_B")
    closes.iloc[100:106, column] = 0.15          # the block
    masked, _ = mask_from_first_impossible_print(closes)

    assert masked["NSE_EQ_B"].iloc[:100].notna().all()
    assert masked["NSE_EQ_B"].iloc[100:].isna().all()


def test_a_clean_name_is_untouched() -> None:
    closes = panel(vol=0.005)
    masked, affected = mask_from_first_impossible_print(closes)
    assert affected == 0
    assert masked.notna().all().all()


def test_the_two_filters_flag_the_same_names() -> None:
    """The point-in-time variant must differ from A8's only in WHEN it drops a
    name, never in WHICH names it considers bad -- otherwise the sensitivity
    would be measuring two changes at once."""
    closes = panel()
    closes.iloc[150, closes.columns.get_loc("NSE_EQ_A")] = 0.0
    closes.iloc[100:106, closes.columns.get_loc("NSE_EQ_B")] = 0.15

    _, affected = mask_from_first_impossible_print(closes)
    assert affected == len(names_with_impossible_prints(closes))


def test_the_point_in_time_filter_keeps_strictly_more_data() -> None:
    """It is the looser of the two by construction, which is why it is the
    sensitivity and the strict exclusion remains the default."""
    closes = panel()
    closes.iloc[150, closes.columns.get_loc("NSE_EQ_A")] = 0.0
    masked, _ = mask_from_first_impossible_print(closes)

    strict_cells = closes.drop(columns=["NSE_EQ_A"]).notna().sum().sum()
    assert masked.notna().sum().sum() > strict_cells
