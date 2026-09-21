from __future__ import annotations

import pandas as pd

from data.research.momentum_forward_holdout import complete_forward_decisions


def test_forward_decisions_exclude_cutoff_and_terminal_partial_month() -> None:
    sessions = pd.DatetimeIndex([
        "2026-09-17", "2026-09-18", "2026-09-30", "2026-10-01", "2026-10-30",
    ])
    decisions = complete_forward_decisions(sessions, pd.Timestamp("2026-09-17"))
    assert decisions.tolist() == [pd.Timestamp("2026-09-30")]
