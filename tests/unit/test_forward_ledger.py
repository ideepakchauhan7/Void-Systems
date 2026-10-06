"""Synthetic MFT-182 checks; test approvals never register a repository cell."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from agents.research.alpha_candidate_ranker import forward_assessment, forward_screen, load_evidence, evaluate_gates
from data.research import forward_ledger as forward
from data.research.india_costs import InstrumentClass, one_side


def protocol(tmp_path, calendar="weekly", sizing=None):
    """Weekly books keep the MFT-181 fixed horizon; monthly ones take MFT-203's looks."""
    evidence = {
        "alpha_name": "synthetic_forward", "generated_at": "2026-09-01T00:00:00Z",
        "net_edge_bps": 500, "n_observations": 60, "test_span_years": 5,
        "holding_period_minutes": 375, "capacity_inr": 1_000_000,
        "min_position_inr": 100, "gross_notional": 100_000, "instruments_held": 1,
        "point_in_time_data": True, "study": {"leg": "longonly"},
        "universe_benchmark": {"excess_annual_bps": 100, "t_stat": .1},
        "era_stability": {"early": {"mean_bps": 10, "t_stat": .1},
                          "late": {"mean_bps": 10, "t_stat": .1}},
    }
    backtest = tmp_path / "synthetic_backtest.json"
    backtest.write_text(json.dumps(evidence))
    approval = tmp_path / "synthetic_approval.txt"
    approval.write_text("SYNTHETIC TEST ONLY: no trading authorization")
    source = "research/data/research/momentum_signal.py"
    rule = {
        "schema": "MFT-181/v1", "alpha_name": "synthetic_forward",
        "forward_start": "2027-01-01T00:00:00Z", "activation_allowed": False,
        "capital_inr": 100_000, "leg": "longonly", "book_class": "relative",
        "product": "delivery", "cost_class": "equity_delivery",
        "frozen_rule": {"signal": source, "universe": "synthetic A/B", "sizing": "fixed_capital_target_weights",
                        "rebalance_calendar": calendar, "cost_basis": "next_close_delta_one_order_per_name",
                        "calendar_root": str(tmp_path / "calendars"), **(sizing or {})},
        "frozen_source_sha256": {p: forward.digest(Path(p)) for p in (*forward.COST_SOURCES, source)},
        "backtest": {"path": str(backtest), "sha256": forward.digest(backtest),
                     "deflated_sharpe": {"deflated_probability": .2, "benchmark_sharpe_from_selection_bias": 0.}},
        "gate_power": {"plausible_net_ir": 2., "n_observations": 60,
                       "observations_per_year": 12., "benchmark_sharpe": 0.},
    }
    rule["approval"] = {"name": "Deepak Chauhan", "role": "Head of Trading", "approved_at": "2026-12-31T00:00:00Z",
                        "record": str(approval), "record_sha256": forward.digest(approval),
                        "rule_sha256": forward.rule_hash(rule)}
    (tmp_path / "promotion_protocol.json").write_text(json.dumps(rule))
    return rule, load_evidence(evidence, str(backtest))


def capture(root, kind, when, **values):
    when = pd.Timestamp(when)
    payload = {f"{kind}_at": when.isoformat(), **values}
    if kind == "mark":
        payload.setdefault("structural_events", [])
        dates = {str(when.tz_convert("Asia/Kolkata").date())}
        dates |= {str(forward.timestamp(r["mark_at"]).tz_convert("Asia/Kolkata").date())
                  for r in forward.read_rows(root / "marks.jsonl", "mark_at").values()}
        calendar = root / "calendars" / f"{when.value}.json"
        calendar.parent.mkdir(exist_ok=True)
        calendar.write_text(json.dumps({"sessions": sorted(dates), "complete_through": max(dates),
                                        "published_at": when.isoformat()}))
        payload["calendar"] = {"path": str(calendar), "sha256": forward.digest(calendar)}
    path = root / f"snapshot_{kind}_{when.value}.json"
    path.write_text(json.dumps(payload))
    payload["inputs"] = {str(path): {"sha256": forward.digest(path), "published_at": when.isoformat()}}
    return forward.capture(root, kind, payload, now=when)


def growing_ledger(root, decisions=31, end="2027-08-01", step=1.02, wobble=1.0):
    dates = pd.date_range("2027-01-02", end, periods=decisions, tz="UTC")
    for i, date in enumerate(dates):
        capture(root, "decision", date, weights={"A": .90}, universe=["A", "B"])
        price = 100 * step ** i * (wobble if i % 2 else 1.)
        capture(root, "mark", date + pd.Timedelta(hours=1), prices={"A": price, "B": 100.})
    return dates[-1] + pd.Timedelta(days=1)


def test_forward_screen_does_not_require_backtest_significance_but_missing_honesty_fails(tmp_path):
    _, evidence = protocol(tmp_path)
    gates = evaluate_gates(evidence, {"deflated_probability": .2})
    assert forward_screen(evidence, gates)["passed"]
    evidence.min_position_inr = None
    assert "position_granularity" in forward_screen(evidence, evaluate_gates(evidence, {}))["failed_checks"]
    evidence.era_stability["late"]["mean_bps"] = -1
    assert not forward_screen(evidence, gates)["passed"]


def test_ranker_requires_screen_and_registered_ledger_before_forward_eligibility(tmp_path):
    _, evidence = protocol(tmp_path)
    gates = evaluate_gates(evidence, {"deflated_probability": .2})

    # A backtest that otherwise looks good can only request registration; it
    # cannot infer a forward pass or paper eligibility from backtest gates.
    unregistered = forward_assessment(evidence, gates)
    assert unregistered["status"] == "REGISTRATION_REQUIRED"
    assert unregistered["paper_eligible"] is False
    assert unregistered["orders_emitted"] == 0

    evidence.min_position_inr = None
    blocked = forward_assessment(evidence, evaluate_gates(evidence, {}))
    assert blocked["status"] == "SCREEN_FAILED"
    assert "position_granularity" in blocked["screen"]["failed_checks"]
    assert blocked["paper_eligible"] is False


def test_ranker_missing_protocol_is_observation_only_and_malformed_protocol_blocks(tmp_path):
    _, evidence = protocol(tmp_path)
    gates = evaluate_gates(evidence, {"deflated_probability": .2})
    (tmp_path / "promotion_protocol.json").unlink()

    legacy = forward_assessment(evidence, gates, {"forward_ledger": str(tmp_path)})
    assert legacy["status"] == "ACCUMULATING"
    assert legacy["mode"] == "legacy_observation_only"
    assert legacy["promotion_evidence_complete"] is False
    assert legacy["paper_eligible"] is False

    (tmp_path / "promotion_protocol.json").write_text("{malformed")
    blocked = forward_assessment(evidence, gates, {"forward_ledger": str(tmp_path)})
    assert blocked["status"] == "BLOCKED_FORWARD_EVIDENCE"
    assert blocked["paper_eligible"] is False


def test_next_bar_cost_delta_and_accounting_reconcile(tmp_path):
    rule, _ = protocol(tmp_path)
    capture(tmp_path, "decision", "2027-01-02T12:00:00Z", weights={"A": .9}, universe=["A", "B"])
    # Earlier close cannot earn a return for a decision that has not arrived.
    capture(tmp_path, "mark", "2027-01-02T11:00:00Z", prices={"A": 50., "B": 100.})
    capture(tmp_path, "mark", "2027-01-02T13:00:00Z", prices={"A": 100., "B": 100.})
    capture(tmp_path, "decision", "2027-01-03T12:00:00Z", weights={"A": .9}, universe=["A", "B"])
    capture(tmp_path, "mark", "2027-01-03T13:00:00Z", prices={"A": 110., "B": 100.})
    completed, daily = forward.replay(tmp_path, rule)
    entry = one_side(90_000, False, InstrumentClass.EQUITY_DELIVERY, slippage=18).total
    assert completed[0]["net_return"] == pytest.approx(.09 - entry / 100_000)
    assert completed[0]["benchmark_return"] == pytest.approx(.045)
    assert daily.book.iloc[0] == 0
    assert daily.book.iloc[1] == pytest.approx(-entry / 100_000)
    # Rebalancing sells the INR9,000 drift only, not a whole round trip.
    sale = one_side(9000, True, InstrumentClass.EQUITY_DELIVERY, slippage=1.8).total
    assert daily.cost_inr.iloc[2] == pytest.approx(sale)
    assert daily.equity_inr.iloc[-1] == pytest.approx(100_000 + 9000 - entry - sale)


def test_both_horizons_once_and_ranker_reads_without_judging(tmp_path):
    _, evidence = protocol(tmp_path)
    judgements = tmp_path / "judgements.jsonl"
    now = growing_ledger(tmp_path, decisions=31)
    gates = evaluate_gates(evidence, {"deflated_probability": .2})
    manifest = {"forward_ledger": str(tmp_path)}
    before = forward_assessment(evidence, gates, manifest, judgements=judgements, now=now.to_pydatetime())
    assert before["status"] == "JUDGEMENT_DUE" and not before["paper_eligible"]
    assert not judgements.exists()
    result = forward.assess(tmp_path, judgements=judgements, write=True, now=now)
    assert result["status"] == "PASS" and result["judgement"]["n_decisions"] == 30
    contents = judgements.read_bytes()
    assert forward.assess(tmp_path, judgements=judgements, write=True, now=now)["paper_eligible"]
    assert judgements.read_bytes() == contents
    assert forward_assessment(evidence, gates, manifest, judgements=judgements,
                              now=now.to_pydatetime())["paper_eligible"]


@pytest.mark.parametrize("count,end", [(30, "2027-08-01"), (31, "2027-03-01")])
def test_more_than_enough_profit_cannot_promote_early(tmp_path, count, end):
    protocol(tmp_path)
    now = growing_ledger(tmp_path, decisions=count, end=end)
    assert forward.assess(tmp_path, judgements=tmp_path / "j.jsonl", now=now)["status"] == "ACCUMULATING"


def test_bh_includes_failed_strategies_and_uses_step_up():
    assert forward.bh_passes({"strong": .01, "weak": .04, "loser": .99}) == {"strong"}
    assert forward.bh_passes({"a": .03, "b": .04, "loser": .99}) == set()
    assert forward.bh_passes({"a": .02, "b": .033, "c": .04}) == {"a", "b", "c"}


def test_stop_before_horizon_is_terminal_and_cannot_reregister(tmp_path):
    rule, _ = protocol(tmp_path)
    capture(tmp_path, "decision", "2027-01-02T12:00:00Z", weights={"A": .9}, universe=["A", "B"])
    capture(tmp_path, "mark", "2027-01-02T13:00:00Z", prices={"A": 100., "B": 100.})
    capture(tmp_path, "mark", "2027-01-03T13:00:00Z", prices={"A": 70., "B": 100.})
    judgements = tmp_path / "j.jsonl"
    result = forward.assess(tmp_path, judgements=judgements, write=True, now="2027-01-04T00:00:00Z")
    assert result["status"] == "REJECT" and result["judgement"]["reason"] == "risk_stop"
    rule["forward_start"] = "2027-01-01T01:00:00Z"
    rule["approval"]["rule_sha256"] = forward.rule_hash(rule)
    (tmp_path / "promotion_protocol.json").write_text(json.dumps(rule))
    with pytest.raises(ValueError):
        forward.assess(tmp_path, judgements=judgements, now="2027-01-04T00:00:00Z")


def test_missing_prices_and_changed_snapshots_fail_closed(tmp_path):
    rule, _ = protocol(tmp_path)
    capture(tmp_path, "decision", "2027-01-02T12:00:00Z", weights={"A": .9}, universe=["A", "B"])
    capture(tmp_path, "mark", "2027-01-02T13:00:00Z", prices={"A": 100., "B": 100.})
    capture(tmp_path, "mark", "2027-01-03T13:00:00Z", prices={"B": 100.})
    with pytest.raises(ValueError, match="Unpriced"):
        forward.replay(tmp_path, rule)
    path = next(tmp_path.glob("snapshot_decision_*.json"))
    path.write_text("{}")
    with pytest.raises(ValueError, match="Captured input changed"):
        forward.replay(tmp_path, rule)


def test_late_approval_changed_sources_and_chain_deletion_are_rejected(tmp_path):
    rule, _ = protocol(tmp_path)
    rule["approval"]["approved_at"] = rule["forward_start"]
    (tmp_path / "promotion_protocol.json").write_text(json.dumps(rule))
    with pytest.raises(ValueError, match="late"):
        forward.load_protocol(tmp_path)
    rule["approval"]["approved_at"] = "2026-12-31T00:00:00Z"
    rule["frozen_source_sha256"][forward.COST_SOURCES[0]] = "bad"
    rule["approval"]["rule_sha256"] = forward.rule_hash(rule)
    (tmp_path / "promotion_protocol.json").write_text(json.dumps(rule))
    with pytest.raises(ValueError, match="source changed"):
        forward.load_protocol(tmp_path)
    path = tmp_path / "chain.jsonl"
    for i in range(3):
        forward.append_row(path, {"id": str(i)}, "id")
    path.write_text("\n".join(path.read_text().splitlines()[1:]) + "\n")
    with pytest.raises(ValueError, match="chain is broken"):
        forward.read_rows(path, "id")


def test_legacy_holdout_accumulates_without_qualifying_or_writing(tmp_path):
    _, evidence = protocol(tmp_path)
    (tmp_path / "promotion_protocol.json").unlink()
    result = forward_assessment(evidence, evaluate_gates(evidence, {}), {"forward_ledger": str(tmp_path)})
    assert result["status"] == "ACCUMULATING" and not result["paper_eligible"]
    assert result["mode"] == "legacy_observation_only"


def test_stale_evidence_and_truncated_judgement_anchors_block_ranker(tmp_path):
    _, evidence = protocol(tmp_path)
    now = growing_ledger(tmp_path)
    judgements = tmp_path / "j.jsonl"
    forward.assess(tmp_path, judgements=judgements, write=True, now=now)
    gates = evaluate_gates(evidence, {})
    result = forward_assessment(evidence, gates, {"forward_ledger": str(tmp_path)}, judgements=judgements,
                                now=(now + pd.Timedelta(days=9)).to_pydatetime())
    assert result["status"] == "STALE_FORWARD_EVIDENCE" and not result["paper_eligible"]
    path = tmp_path / "marks.jsonl"
    path.write_text("\n".join(path.read_text().splitlines()[:-1]) + "\n")
    result = forward_assessment(evidence, gates, {"forward_ledger": str(tmp_path)}, judgements=judgements,
                                now=now.to_pydatetime())
    assert result["status"] == "BLOCKED_FORWARD_EVIDENCE"


def test_relative_and_absolute_risk_limits_stop_before_statistical_horizon(tmp_path):
    rule, _ = protocol(tmp_path)
    index = pd.date_range("2027-01-01", periods=2, tz="UTC")
    # No book drawdown or day-loss breach; pure opportunity loss stops a relative book.
    daily = pd.DataFrame({"book": [0., 0.], "universe": [.07, .06]}, index=index)
    assert forward.risk_breach(daily, rule) == index[1]
    rule.update(book_class="absolute", product="intraday", capital_inr=5_000_000)
    daily = pd.DataFrame({"book": [0., -.003], "universe": [0., 0.]}, index=index)
    assert forward.risk_breach(daily, rule) == index[1]


def test_missing_session_and_held_structural_event_are_not_priced_through(tmp_path):
    rule, _ = protocol(tmp_path)
    capture(tmp_path, "decision", "2027-01-02T12:00:00Z", weights={"A": .9}, universe=["A", "B"])
    capture(tmp_path, "mark", "2027-01-02T13:00:00Z", prices={"A": 100., "B": 100.})
    capture(tmp_path, "mark", "2027-01-04T13:00:00Z", prices={"A": 100., "B": 100.}, structural_events=["A"])
    with pytest.raises(ValueError, match="structural event"):
        forward.replay(tmp_path, rule)
    # A fresh independent test book proves the calendar check, rather than
    # merely tripping the earlier structural-event guard.
    rows = forward.read_rows(tmp_path / "marks.jsonl", "mark_at")
    last = next(reversed(rows.values()))
    cal = Path(last["calendar"]["path"])
    calendar = json.loads(cal.read_text())
    calendar["sessions"].insert(1, "2027-01-03")
    cal.write_text(json.dumps(calendar))
    # Re-seal a synthetic ledger fixture to isolate missing-session validation.
    last["calendar"]["sha256"] = forward.digest(cal)
    last["structural_events"] = []
    last.pop("payload_sha256")
    snapshot = Path(next(iter(last["inputs"])))
    snapshot.write_text(json.dumps({k: last[k] for k in ("mark_at", "prices", "calendar", "structural_events")}))
    last["inputs"][str(snapshot)]["sha256"] = forward.digest(snapshot)
    last["payload_sha256"] = forward.payload_hash(last)
    (tmp_path / "marks.jsonl").write_text("\n".join(json.dumps(r) for r in rows.values()) + "\n")
    with pytest.raises(ValueError, match="Missing daily mark"):
        forward.replay(tmp_path, rule)


def test_monthly_book_passes_only_at_the_36_decision_look(tmp_path):
    protocol(tmp_path, "monthly")
    judgements = tmp_path / "j.jsonl"
    # Clears t >= 2.0 at 30 decisions, the old rule's pass, but 24 is not an efficacy look.
    now = growing_ledger(tmp_path, decisions=31, end="2029-08-01", wobble=1.01)
    assert forward.assess(tmp_path, judgements=judgements, now=now)["status"] == "ACCUMULATING"
    for i, date in enumerate(pd.date_range(now, periods=6, freq="30D"), 31):
        capture(tmp_path, "decision", date, weights={"A": .90}, universe=["A", "B"])
        capture(tmp_path, "mark", date + pd.Timedelta(hours=1),
                prices={"A": 100 * 1.02 ** i * (1.01 if i % 2 else 1.), "B": 100.})
    result = forward.assess(tmp_path, judgements=judgements, write=True, now=date + pd.Timedelta(days=1))
    assert result["status"] == "PASS" and result["forward_rule"] == "group_sequential_MFT-203"
    assert result["judgement"]["n_decisions"] == 36 and result["judgement"]["reason"] == "efficacy"
    assert result["judgement"]["t_stat"] >= 2.7


def test_monthly_book_stops_for_futility_at_12_decisions(tmp_path):
    protocol(tmp_path, "monthly")
    now = growing_ledger(tmp_path, decisions=13, end="2028-01-01", step=.995, wobble=1.01)
    result = forward.assess(tmp_path, judgements=tmp_path / "j.jsonl", write=True, now=now)
    assert result["status"] == "REJECT" and result["judgement"]["reason"] == "futility"
    assert result["judgement"]["n_decisions"] == 12 and result["judgement"]["t_stat"] < -1.0


def test_sequential_looks_end_at_60_and_need_the_horizon():
    completed = [{"completed_at": f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}T00:00:00Z"} for i in range(60)]
    early, late = forward.timestamp("2026-01-01T00:00:00Z"), forward.timestamp("2030-01-01T00:00:00Z")
    noise = [.0015 + (-1) ** i * .01 for i in range(60)]  # t 0.9 at 36, 1.16 at 60
    assert forward.sequential_look(noise[:59], completed, early) is None
    assert forward.sequential_look(noise, completed, early)[:2] == (60, "final_look")
    strong = [.02 + v for v in noise]
    assert forward.sequential_look(strong, completed, early)[:2] == (36, "efficacy")
    # Before the six-month horizon no look can pass, however strong.
    assert forward.sequential_look(strong, completed, late)[:2] == (60, "final_look")


EQUITY = {"sizing": "equity_target_weights", "cash_reserve_fraction": .005}


def _drawdown_then_rebalance(root, weight):
    capture(root, "decision", "2027-01-04T12:00:00Z", weights={"A": weight}, universe=["A", "B"])
    capture(root, "mark", "2027-01-05T12:00:00Z", prices={"A": 100., "B": 100.})
    capture(root, "mark", "2027-01-06T12:00:00Z", prices={"A": 85., "B": 100.})
    capture(root, "decision", "2027-01-06T13:00:00Z", weights={"A": weight}, universe=["A", "B"])
    capture(root, "mark", "2027-01-07T12:00:00Z", prices={"A": 85., "B": 100.})


def test_fixed_capital_sizing_breaks_a_delivery_ledger_after_a_loss_beyond_its_reserve(tmp_path):
    rule, _ = protocol(tmp_path, calendar="monthly")
    _drawdown_then_rebalance(tmp_path, .9)
    with pytest.raises(ValueError, match="negative cash"):
        forward.replay(tmp_path, rule)


def test_equity_sizing_rebalances_what_the_book_owns_and_measures_on_that_base(tmp_path):
    rule, _ = protocol(tmp_path, calendar="monthly", sizing=EQUITY)
    _drawdown_then_rebalance(tmp_path, 1.0)
    completed, daily = forward.replay(tmp_path, rule)
    assert daily.cash_inr.min() >= 0
    first = completed[0]
    entry_cost = one_side(100_000 * .995, False, InstrumentClass.EQUITY_DELIVERY,
                          slippage=100_000 * .995 * forward.DEFAULT_SLIPPAGE_BPS / 1e4).total
    assert first["base"] == pytest.approx(100_000 * .995)
    assert first["net_return"] == pytest.approx(-.15 - entry_cost / first["base"])
    assert first["benchmark_return"] == pytest.approx(-.075)  # equal-weight A and B


def test_equity_sizing_must_freeze_its_cash_reserve(tmp_path):
    protocol(tmp_path, sizing={"sizing": "equity_target_weights"})
    with pytest.raises(ValueError, match="cash reserve"):
        forward.load_protocol(tmp_path)
