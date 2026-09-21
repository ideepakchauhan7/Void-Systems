from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from data.research.silver_segment_study import (
    DECLARED_INSTRUMENT,
    DECLARED_RULE,
    DECLARED_SEGMENT,
    N_SPLITS,
    measure_segments,
    price_scale,
)
from data.research.overnight_signal import RULES, SEGMENTS


def interleaved(overnight_bps: float, intraday_bps: float, sessions: int = 120) -> pd.DataFrame:
    """An open/close panel with known segment returns, in the alternating shape
    `interleave_open_close` produces: open row then close row, per session."""
    stamps, prices = [], []
    level = 100.0
    day = pd.Timestamp("2025-09-16")
    for i in range(sessions):
        level *= 1.0 + overnight_bps / 10000.0
        stamps.append(day + pd.Timedelta(days=i) + pd.Timedelta(hours=9))
        prices.append(level)
        level *= 1.0 + intraday_bps / 10000.0
        stamps.append(day + pd.Timedelta(days=i) + pd.Timedelta(hours=15))
        prices.append(level)
    return pd.DataFrame({"X": prices}, index=pd.DatetimeIndex(stamps))


# --------------------------------------------------------------------------
# the declared cell must stay a single declared cell
# --------------------------------------------------------------------------


def test_exactly_one_cell_is_declared() -> None:
    """The whole design: ~120 test observations cannot support a grid, and a
    tuple here would silently make it one."""
    for value in (DECLARED_SEGMENT, DECLARED_RULE, DECLARED_INSTRUMENT):
        assert isinstance(value, str)


def test_the_declared_cell_is_one_the_segment_signal_supports() -> None:
    assert DECLARED_SEGMENT in SEGMENTS
    assert DECLARED_RULE in RULES


def test_the_declared_rule_is_parameter_free() -> None:
    """`uncond` has no threshold, lookback or z-score, so nothing can be quietly
    fitted to 236 sessions."""
    assert DECLARED_RULE == "uncond"


def test_fewer_splits_than_the_equity_studies() -> None:
    """236 sessions cannot support the five splits an eleven-year panel does."""
    assert N_SPLITS < 5


# --------------------------------------------------------------------------
# the measurement
# --------------------------------------------------------------------------


def test_the_two_segments_are_separated_correctly() -> None:
    """A return into a morning row is the overnight segment; into an afternoon
    row, the intraday one. Getting this backwards would invert every conclusion."""
    stats = measure_segments(interleaved(overnight_bps=40.0, intraday_bps=-10.0), "X")

    assert stats["overnight"]["mean_bps"] == pytest.approx(40.0, abs=0.1)
    assert stats["intraday"]["mean_bps"] == pytest.approx(-10.0, abs=0.1)


def test_a_constant_series_reports_no_drift_in_either_segment() -> None:
    stats = measure_segments(interleaved(0.0, 0.0), "X")
    assert stats["overnight"]["mean_bps"] == pytest.approx(0.0, abs=1e-6)
    assert stats["intraday"]["mean_bps"] == pytest.approx(0.0, abs=1e-6)


def test_the_interval_brackets_the_mean_and_widens_with_noise() -> None:
    quiet = measure_segments(interleaved(20.0, 0.0), "X")["overnight"]
    low, high = quiet["ci95_bps"]
    assert low <= quiet["mean_bps"] <= high

    rng = np.random.default_rng(3)
    noisy_panel = interleaved(20.0, 0.0)
    noisy_panel["X"] *= np.exp(rng.normal(0.0, 0.02, len(noisy_panel)))
    noisy = measure_segments(noisy_panel, "X")["overnight"]
    assert (noisy["ci95_bps"][1] - noisy["ci95_bps"][0]) > (high - low)


def test_an_absent_instrument_yields_no_sessions_rather_than_raising() -> None:
    assert measure_segments(pd.DataFrame({"X": [1.0, 2.0]}), "MISSING")["sessions"] == 0


def test_the_measurement_emits_no_candidate_fields() -> None:
    """It is a measurement, not a hypothesis, and must not look like evidence."""
    stats = measure_segments(interleaved(20.0, 0.0), "X")
    assert not {"net_edge_bps", "sharpe_ratio", "alpha_name"} & set(stats)


# --------------------------------------------------------------------------
# the synthetic-level trap
# --------------------------------------------------------------------------


def test_the_price_scale_is_read_from_the_sidecar(tmp_path: Path) -> None:
    directory = tmp_path / "intraday_days_1" / "MCX_FUT_X" / "date=continuous"
    directory.mkdir(parents=True)
    (directory / "scale.json").write_text(json.dumps({"price_scale": 1390.0}), encoding="utf-8")

    assert price_scale("MCX_FUT_X", tmp_path) == pytest.approx(1390.0)


def test_a_missing_sidecar_returns_none_rather_than_one(tmp_path: Path) -> None:
    """Defaulting to 1.0 would silently report a capacity wrong by three orders
    of magnitude -- the exact bug this exists to prevent. `capacity_inr` came
    back as INR 544 for a contract whose real capacity is INR 755,507."""
    assert price_scale("MCX_FUT_MISSING", tmp_path) is None


def test_a_corrupt_sidecar_returns_none(tmp_path: Path) -> None:
    directory = tmp_path / "intraday_days_1" / "MCX_FUT_X" / "date=continuous"
    directory.mkdir(parents=True)
    (directory / "scale.json").write_text("not json", encoding="utf-8")
    assert price_scale("MCX_FUT_X", tmp_path) is None
