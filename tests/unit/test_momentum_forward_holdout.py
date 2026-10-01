from __future__ import annotations

import pandas as pd
import json
from pathlib import Path
from unittest.mock import patch

from data.research import momentum_forward_holdout as observer
from data.research.momentum_forward_holdout import complete_forward_decisions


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
         patch.object(observer, "sha256", return_value="synthetic"):
        assert observer.run(tmp_path)["new_decisions_recorded"] == 1
        closes[0].loc[pd.Timestamp("2026-10-02")] = 100.
        result = observer.run(tmp_path)

    assert result["new_decisions_recorded"] == 0
    record = json.loads((tmp_path / "decisions.jsonl").read_text().splitlines()[0])
    assert record["panel_latest_date_at_observation"] == "2026-09-30"
