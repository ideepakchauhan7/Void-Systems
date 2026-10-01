from __future__ import annotations

import numpy as np
import pytest

import data.research.residual_momentum_study as a2h
from data.research.momentum_signal import SESSIONS_PER_MONTH


@pytest.mark.parametrize("seed", range(5))
def test_residual_score_removes_the_universe_component(seed):
    closes = a2h.synthetic_panel(seed)
    raw = closes.shift(21).iloc[-1] / closes.shift(273).iloc[-1] - 1
    score = a2h.residual_scores(closes, closes.columns, closes.index[-1], 12, 1)
    # HIGHB = LOWB + 1.5 x factor, and the EW universe return is linear in the
    # factor alone, so HIGHB is LOWB plus a pure beta x universe component.
    assert abs(raw["HIGHB"] - raw["LOWB"]) > 0.2          # raw momentum ranks on beta
    assert np.isfinite(score["LOWB"])
    assert score["HIGHB"] == pytest.approx(score["LOWB"], rel=1e-9)   # residual momentum does not


def test_unmeasurable_names_are_discarded_not_clipped():
    closes = a2h.synthetic_panel()
    closes["NEW"] = closes["LOWB"]
    closes.iloc[: -20 * SESSIONS_PER_MONTH, closes.columns.get_loc("NEW")] = np.nan  # <80% coverage
    score = a2h.residual_scores(closes, closes.columns, closes.index[-1], 12, 1)
    assert np.isnan(score["WILD"]) and np.isnan(score["NEW"])
    assert np.isfinite(score["LOWB"])


def test_skipped_month_cannot_move_the_score():
    closes = a2h.synthetic_panel()
    tampered = closes.copy()
    # A different factor per name, so a read of the skip month would move ranks.
    factors = np.random.default_rng(1).uniform(0.3, 3.0, closes.shape[1])
    tampered.iloc[-SESSIONS_PER_MONTH:] *= factors
    before = a2h.residual_scores(closes, closes.columns, closes.index[-1], 12, 1)
    after = a2h.residual_scores(tampered, closes.columns, closes.index[-1], 12, 1)
    assert np.allclose(before, after, equal_nan=True)


@pytest.mark.parametrize("attr, value", [
    ("CELL", (9, 1, "quintile", "longonly")),
    ("CELL", (12, 1, "quintile", "neutral_ish")),
    ("REGRESSION_MONTHS", 24),
    ("MIN_COVERAGE", 0.5),
    ("MAX_ABS_BETA", 5.0),
])
def test_declared_cell_cannot_be_changed_silently(monkeypatch, attr, value):
    assert a2h.declared_cell() == (12, 1, "quintile", "longonly")
    monkeypatch.setattr(a2h, attr, value)
    with pytest.raises(ValueError):
        a2h.declared_cell()


def test_identity_of_the_cell():
    assert a2h.ALPHA_NAME == "a2res_12m1_quintile_longonly"
    assert a2h.STUDY == "A2 cross-sectional momentum, monthly rebalance"
    assert a2h.WARMUP_SESSIONS == 38 * SESSIONS_PER_MONTH + 5  # + one rebalance interval (MFT-202)
