from __future__ import annotations

import pandas as pd
import json
from pathlib import Path
from unittest.mock import patch

from data.research import momentum_forward_holdout as observer
from data.research.momentum_forward_holdout import complete_forward_decisions, missing_sessions
from datetime import date
import pytest


def test_forward_decisions_exclude_cutoff_and_terminal_partial_month() -> None:
    sessions = pd.DatetimeIndex([
        "2026-09-17", "2026-09-18", "2026-09-30", "2026-10-01", "2026-10-30",
    ])
    decisions = complete_forward_decisions(sessions, pd.Timestamp("2026-09-17"))
    assert decisions.tolist() == [pd.Timestamp("2026-09-30")]


def test_refresh_keeps_recorded_decision_when_panel_advances(tmp_path: Path) -> None:
    (tmp_path / "protocol.json").write_text(json.dumps({
        "promotion_allowed": False, "activation_allowed": False,
        "frozen_source_sha256": {}, "cutoff": "2026-09-17",
        "capital_inr": 5_000_000, "alpha_name": "synthetic_audit",
    }))
    closes = [pd.DataFrame({"SYNTHETIC": [100., 100.]}, index=pd.to_datetime([
        "2026-09-30", "2026-10-01"]))]

    def turnover():
        return closes[0] * 1_000_000

    with patch.object(observer, "load_closes_pit", side_effect=lambda: (closes[0], {})), \
         patch.object(observer, "pit_notional_panel", side_effect=turnover), \
         patch.object(observer, "select_universe", side_effect=lambda panel, _: panel > 0), \
         patch.object(observer, "momentum_positions", side_effect=lambda _, __, dates, ___:
                      pd.DataFrame({"SYNTHETIC": 5_000_000.}, index=dates)), \
         patch.object(observer, "sha256", return_value="synthetic"), \
         patch.object(observer, "confirmed_closed", return_value=True):
        assert observer.run(tmp_path)["new_decisions_recorded"] == 1
        closes[0].loc[pd.Timestamp("2026-10-02")] = 100.
        result = observer.run(tmp_path)

    assert result["new_decisions_recorded"] == 0
    record = json.loads((tmp_path / "decisions.jsonl").read_text().splitlines()[0])
    assert record["panel_latest_date_at_observation"] == "2026-09-30"


def test_a_panel_missing_an_unconfirmed_session_records_nothing(tmp_path: Path) -> None:
    """MFT-237: 2026-09-30 was recorded on a panel lacking 2026-09-29 (MFT-235) and
    changed once the session arrived. 2026-10-02 is an announced holiday, so it passes."""
    sessions = pd.bdate_range("2026-09-18", "2026-10-06").drop(
        pd.to_datetime(["2026-09-29", "2026-10-02"]))
    cutoff = pd.Timestamp("2026-09-17")
    assert missing_sessions(sessions, cutoff, date(2026, 10, 8)) == ["2026-09-29"]
    assert missing_sessions(sessions.union(pd.to_datetime(["2026-09-29"])), cutoff, date(2026, 10, 8)) == []

    (tmp_path / "protocol.json").write_text(json.dumps({
        "promotion_allowed": False, "activation_allowed": False,
        "frozen_source_sha256": {}, "cutoff": "2026-09-17",
        "capital_inr": 5_000_000, "alpha_name": "synthetic_audit",
    }))
    closes = pd.DataFrame({"SYNTHETIC": 100.}, index=sessions)
    with patch.object(observer, "load_closes_pit", return_value=(closes, {})), \
         patch.object(observer, "pit_notional_panel", return_value=closes * 1_000_000), \
         patch.object(observer, "select_universe", side_effect=lambda panel, _: panel > 0), \
         pytest.raises(ValueError, match="2026-09-29"):
        observer.run(tmp_path)
    assert not (tmp_path / "decisions.jsonl").exists()
