"""MFT-233 producer on a synthetic panel; test approvals never register a repository cell."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from data.research import forward_ledger as forward
from data.research import forward_producer as producer
from test_forward_ledger import protocol

RULE = {"sizing": "equity_target_weights", "cash_reserve_fraction": .005,
        "params": {"formation_months": 12, "skip_months": 1, "construction": "quintile",
                   "leg": "longonly", "universe_size": 500}}


def panel(drop=(), rescale=None):
    days = pd.bdate_range("2025-06-02", "2027-03-31")
    drift = np.linspace(-.0005, .0015, 30)
    closes = pd.DataFrame(100 * np.exp(np.outer(np.arange(len(days)), drift)), index=days,
                          columns=[f"NSE_EQ_N{i:02d}" for i in range(30)])
    if rescale:
        name, before, factor = rescale  # rescale history before `before` (None: all of it)
        closes.loc[closes.index < pd.Timestamp(before or "2100-01-01"), name] *= factor
    closes = closes.drop(index=pd.DatetimeIndex(drop))
    return lambda rule: (closes, pd.DataFrame(True, index=closes.index, columns=closes.columns))


@pytest.fixture
def cell(tmp_path):
    protocol(tmp_path, calendar="monthly", sizing=RULE)
    holidays = tmp_path / "holidays.json"
    holidays.write_text(json.dumps({"holidays": ["2027-01-26"], "announced_through": "2027-12-31"}))
    return tmp_path, holidays


def night(day):
    return pd.Timestamp(f"{day} 21:00", tz="Asia/Kolkata")


def test_marks_every_official_session_then_decides_after_the_month_end_close(cell):
    out, holidays = cell
    first = producer.run(out, now=night("2027-01-29"), inputs=panel(), holidays=holidays)
    assert first["complete_through"] == "2027-01-29" and first["decision"] == "2027-01-29"
    assert "2027-01-26" not in first["marks"] and len(first["marks"]) == 20
    again = producer.run(out, now=night("2027-01-29"), inputs=panel(), holidays=holidays)
    assert again["marks"] == [] and again["decision"] is None  # idempotent per night
    producer.run(out, now=night("2027-02-01"), inputs=panel(), holidays=holidays)
    completed, daily = forward.replay(out, forward.load_protocol(out))
    decision = next(iter(forward.read_rows(out / "decisions.jsonl", "decision_at").values()))
    assert len(decision["weights"]) == 6 and sum(decision["weights"].values()) == pytest.approx(1.0)
    assert set(decision["weights"]) == {f"NSE_EQ_N{i}" for i in range(24, 30)}  # strongest formation
    assert daily.cost_inr.iloc[-1] > 0 and daily.cash_inr.min() >= 0  # entered at the next close
    assert completed == []


def test_a_missing_bhavcopy_on_an_official_session_fails_closed(cell):
    out, holidays = cell
    producer.run(out, now=night("2027-02-01"), inputs=panel(), holidays=holidays)
    with pytest.raises(ValueError, match="without a published bhavcopy"):
        producer.run(out, now=night("2027-02-03"), inputs=panel(drop=["2027-02-02"]), holidays=holidays)


def test_a_split_back_adjusts_without_a_jump_but_a_corrected_history_stops_the_name(cell):
    out, holidays = cell
    producer.run(out, now=night("2027-02-01"), inputs=panel(), holidays=holidays)
    # A split back-adjusts the whole adjusted history of the name by its factor.
    producer.run(out, now=night("2027-02-02"), inputs=panel(rescale=("NSE_EQ_N29", None, .5)),
                 holidays=holidays)
    marks = list(forward.read_rows(out / "marks.jsonl", "mark_at").values())
    assert marks[-1]["structural_events"] == []
    assert marks[-1]["prices"]["NSE_EQ_N29"] / marks[-2]["prices"]["NSE_EQ_N29"] == pytest.approx(
        np.exp(.0015), rel=1e-9)
    producer.run(out, now=night("2027-02-03"), inputs=panel(rescale=("NSE_EQ_N29", "2027-01-20", .9)),
                 holidays=holidays)
    assert forward.read_rows(out / "marks.jsonl", "mark_at")[
        pd.Timestamp("2027-02-03 15:30", tz="Asia/Kolkata").isoformat()]["structural_events"] == ["NSE_EQ_N29"]


def test_the_holiday_horizon_and_the_approval_both_bind(cell, tmp_path_factory):
    out, holidays = cell
    holidays.write_text(json.dumps({"holidays": [], "announced_through": "2027-01-15"}))
    with pytest.raises(ValueError, match="announced only through"):
        producer.run(out, now=night("2027-01-29"), inputs=panel(), holidays=holidays)
    unapproved = tmp_path_factory.mktemp("unapproved")
    rule, _ = protocol(unapproved, calendar="monthly", sizing=RULE)
    rule["approval"]["approved_at"] = rule["forward_start"]  # signed too late
    (unapproved / "promotion_protocol.json").write_text(json.dumps(rule))
    with pytest.raises(ValueError, match="approval"):
        producer.run(unapproved, now=night("2027-01-29"), inputs=panel(), holidays=holidays)
