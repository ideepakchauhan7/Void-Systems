from __future__ import annotations

import json
from pathlib import Path

import pytest

from ops.scripts.basket_replay import (action_hits, build_basket, expected_delivery_fees_paise, held_since,
                                      leg_remainders, refuse_on_blocking, score, session_config)

SCOPE = {
    "universe_fingerprint": "fp",
    "instrument_keys": ["NSE_EQ|A", "NSE_EQ|B"],
    "members": [{"pit_column": "NSE_EQ_A", "instrument_key": "NSE_EQ|A"},
                {"pit_column": "NSE_EQ_B", "instrument_key": "NSE_EQ|B"}],
}
ROW = {"decision_date": "2026-09-30", "payload_sha256": "abc",
       "holdings": [{"instrument": "NSE_EQ_A", "target_weight": 0.2},
                    {"instrument": "NSE_EQ_B", "target_weight": 0.2},
                    {"instrument": "NSE_EQ_Z", "target_weight": 0.1}]}
LIMITS = {"portfolio_capital_inr": 5e6, "portfolio_max_drawdown_pct": 25, "portfolio_max_day_loss_pct": 7,
          "portfolio_max_single_order_qty": 50000, "portfolio_max_position_qty": 50000}


def test_basket_normalises_weights_and_lists_out_of_scope_legs() -> None:
    basket = build_basket(ROW, SCOPE, {"NSE_EQ_A": 100.0}, 1_000_000.0)
    by_key = {leg["instrument_key"]: leg for leg in basket["legs"]}
    assert by_key["NSE_EQ|A"]["target_inr"] == pytest.approx(380_000.0)  # 0.95 x 1M x 0.2/0.5
    assert by_key["NSE_EQ|Z"]["target_inr"] == pytest.approx(190_000.0)
    assert [leg["instrument_key"] for leg in basket["out_of_scope"]] == ["NSE_EQ|Z"]
    assert "NSE_EQ|Z" not in basket["scope_keys"]  # the strategy refuses and counts it
    assert by_key["NSE_EQ|A"]["reference_close"] == 100.0


def test_session_config_shares_the_journal_and_refuses_without_limits(tmp_path: Path) -> None:
    basket = build_basket(ROW, SCOPE, {}, 1_000_000.0)
    cfg = session_config({"daily_loss_limit": 15000, **LIMITS}, tmp_path / "basket.json", basket,
                         tmp_path, tmp_path / "sessions" / "s1", {"NSE_EQ|OLD": 10}, 22500, 18081)
    assert cfg["execution_profiles"] == {"basket_replay": "portfolio"}
    assert cfg["active_strategy"] == "basket_replay" and cfg["paper_trade"] is True
    assert cfg["enable_live_execution"] is False
    assert cfg["order_fill_journal_path"] == str(tmp_path / "order_fill_journal.jsonl")
    assert cfg["instrument_keys"] == ["NSE_EQ|A", "NSE_EQ|B", "NSE_EQ|OLD"]  # in-scope legs + held, never Z
    with pytest.raises(SystemExit):
        session_config({}, tmp_path / "b.json", basket, tmp_path, tmp_path / "s", {}, 1, 1)


def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _session(campaign: Path, name: str, basket: dict, *, t0: int, restored: list[dict], orders: list[tuple],
             rejects: list[tuple] = (), locked: bool = False, fee_scale: float = 1.0) -> Path:
    """One finished session. `orders` are (id, symbol, side, qty, price_paise)."""
    run = campaign / "sessions" / name
    logs = run / "logs"
    campaign.mkdir(parents=True, exist_ok=True)
    (campaign / "basket.json").write_text(json.dumps(basket))
    cfg = {"log_dir": str(logs), "metrics_path": str(run / "metrics.csv"),
           "order_fill_journal_path": str(campaign / "order_fill_journal.jsonl"),
           "portfolio_state_path": str(campaign / "state.json"),
           "basket_replay_path": str(campaign / "basket.json"), "portfolio_orders_per_minute": 60}
    run.mkdir(parents=True, exist_ok=True)
    (run / "config.json").write_text(json.dumps(cfg))
    (run / "metrics.csv").write_text("metric,value\nreject_15,0\n")
    (campaign / "state.json").write_text(json.dumps({"locked": locked}))
    _write(logs / "system.log", [{"event": "startup", "ts_wall_ns": t0}]
           + [{"event": "journal_position_restored", **r} for r in restored]
           + [{"event": "shutdown", "ts_wall_ns": t0 + 10**12}])
    _write(logs / "trades.log", [{"event": "order_accepted", "cl_ord_id": i, "symbol": s, "side": side, "qty": q,
                                  "ts_wall_ns": t0 + i * 2 * 10**9} for i, s, side, q, _ in orders])
    _write(logs / "risk.log", [{"event": "order_rejected", "symbol": s, "reason": r} for s, r in rejects])
    journal = campaign / "order_fill_journal.jsonl"
    rows = [json.loads(line) for line in journal.read_text().splitlines()] if journal.exists() else []
    for i, s, side, q, px in orders:
        rows.append({"event": "submit", "client_order_id": i, "symbol": s, "tag": "basket_replay",
                     "ts_wall_ns": t0 + i * 2 * 10**9})
        fill = {"event": "fill", "client_order_id": i, "symbol": s, "side": side, "fill_qty": q,
                "fill_price": px, "product": "DELIVERY", "ts_wall_ns": t0 + i * 2 * 10**9 + 1}
        rows.append(fill)
        rows.append({"event": "pnl_fee", "client_order_id": i, "symbol": s, "product": "DELIVERY",
                     "fee_paise": round(fee_scale * expected_delivery_fees_paise([fill], 20.0)),
                     "ts_wall_ns": t0 + i * 2 * 10**9 + 2})
    _write(journal, rows)
    return run


def _basket() -> dict:
    basket = build_basket(ROW, SCOPE, {"NSE_EQ_A": 100.0, "NSE_EQ_B": 50.0}, 1_000_000.0)
    return basket


def test_a_clean_entry_then_restart_passes_every_criterion(tmp_path: Path) -> None:
    basket = _basket()  # A: Rs 380,000 at Rs 100.10 -> 3,796 shares; B: at Rs 50.05 -> 7,592
    s1 = _session(tmp_path, "20261005_091500", basket, t0=10**18, restored=[],
                  orders=[(1, "NSE_EQ|A", "BUY", 3796, 10010), (2, "NSE_EQ|B", "BUY", 7592, 5005)])
    r1 = score(s1)
    failed = [k for k, v in r1["criteria"].items() if not v["passed"]]
    assert failed == []
    assert r1["clean"] is True
    assert r1["criteria"]["cost_reconciliation"]["delivery_fills"] == 2
    assert r1["end_positions"]["NSE_EQ|A"] == {"qty": 3796, "avg_price_paise": 10010}
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "20261005_091500.json").write_text(json.dumps(r1))

    s2 = _session(tmp_path, "20261006_091500", basket, t0=2 * 10**18, orders=[],
                  restored=[{"symbol": "NSE_EQ|A", "qty": 3796, "product": "DELIVERY", "avg_price_paise": 10010},
                            {"symbol": "NSE_EQ|B", "qty": 7592, "product": "DELIVERY", "avg_price_paise": 5005}])
    r2 = score(s2)
    assert r2["criteria"]["restart_integrity"]["passed"]
    assert r2["criteria"]["every_leg_reaches_riskgate"]["expected"] == 0  # held legs are held
    assert r2["orders"] == 0


def test_each_failure_is_caught(tmp_path: Path) -> None:
    basket = _basket()
    run = _session(tmp_path, "20261005_091500", basket, t0=10**18, restored=[],
                   orders=[(1, "NSE_EQ|A", "BUY", 3700, 10010), (2, "NSE_EQ|A", "BUY", 96, 10010)],
                   rejects=[("NSE_EQ|B", "POSITION_LIMIT")])
    c = score(run)["criteria"]
    assert c["no_unexpected_reject"]["passed"] is False
    assert c["weights_reconcile"]["passed"] is False  # 3,700 is 96 shares short of 3,796
    assert c["order_budget"]["repeat_symbols"] == ["NSE_EQ|A"]
    assert c["every_leg_reaches_riskgate"]["passed"]  # B was rejected: it reached the gate

    silent = _session(tmp_path / "c2", "20261005_091500", basket, t0=10**18, restored=[], orders=[])
    assert score(silent)["criteria"]["every_leg_reaches_riskgate"]["missing"] == ["NSE_EQ|A", "NSE_EQ|B"]

    drill = _session(tmp_path / "c3", "20261005_091500", basket, t0=10**18, restored=[], orders=[],
                     rejects=[("NSE_EQ|A", "KILL_SWITCH"), ("NSE_EQ|B", "PORTFOLIO_RISK_LIMIT")])
    assert score(drill, kill_drill=True)["criteria"]["no_unexpected_reject"]["passed"]
    assert not score(drill)["criteria"]["no_unexpected_reject"]["passed"]

    (tmp_path / "c4" / "reports").mkdir(parents=True)
    (tmp_path / "c4" / "reports" / "20261005_091500.json").write_text(
        json.dumps({"end_positions": {"NSE_EQ|A": {"qty": 3796, "avg_price_paise": 10010}}}))
    moved = _session(tmp_path / "c4", "20261006_091500", basket, t0=10**18, orders=[],
                     restored=[{"symbol": "NSE_EQ|A", "qty": 3796, "product": "DELIVERY", "avg_price_paise": 10013}])
    assert score(moved)["criteria"]["restart_integrity"]["mismatch"] == ["NSE_EQ|A"]


def test_liquidation_must_end_flat_and_locked(tmp_path: Path) -> None:
    basket = _basket()
    run = _session(tmp_path, "20261009_091500", basket, t0=10**18, locked=True, orders=[],
                   restored=[{"symbol": "NSE_EQ|A", "qty": 3796, "product": "DELIVERY", "avg_price_paise": 10010}])
    journal = tmp_path / "order_fill_journal.jsonl"
    with journal.open("a") as fh:
        fh.write(json.dumps({"event": "fill", "client_order_id": 9, "symbol": "NSE_EQ|A", "side": "SELL",
                             "fill_qty": 3796, "fill_price": 10100, "product": "DELIVERY",
                             "ts_wall_ns": 10**18 + 5}) + "\n")
    c = score(run, liquidation=True)["criteria"]
    assert c["weights_reconcile"]["passed"] and c["weights_reconcile"]["open_after_liquidation"] == []
    assert c["portfolio_lock"]["passed"]


@pytest.mark.parametrize(("shares", "ok"), [(3796, True), (3795, True), (3794, False), (3797, True), (3798, False)])
def test_a_leg_may_miss_its_whole_share_target_by_one_share_only(tmp_path: Path, shares: int, ok: bool) -> None:
    run = _session(tmp_path, "20261005_091500", _basket(), t0=10**18, restored=[],
                   orders=[(1, "NSE_EQ|A", "BUY", shares, 10010), (2, "NSE_EQ|B", "BUY", 7592, 5005)])
    assert score(run)["criteria"]["weights_reconcile"]["passed"] is ok


def test_fees_charged_at_intraday_rates_fail_the_cost_check(tmp_path: Path) -> None:
    # Pre-MFT-159 paper charged ~4 bps instead of ~22.7 per round trip; a buy's
    # intraday stack is far less than a quarter of the delivery one.
    run = _session(tmp_path, "20261005_091500", _basket(), t0=10**18, restored=[],
                   orders=[(1, "NSE_EQ|A", "BUY", 3796, 10010)], fee_scale=0.25)
    cost = score(run)["criteria"]["cost_reconciliation"]
    assert cost["passed"] is False and cost["charged_paise"] < cost["expected_paise"]
    near = _session(tmp_path / "near", "20261005_091500", _basket(), t0=10**18, restored=[],
                    orders=[(1, "NSE_EQ|A", "BUY", 3796, 10010)], fee_scale=1.04)
    assert score(near)["criteria"]["cost_reconciliation"]["passed"]  # within the 5% tolerance


def test_delivery_fee_model_matches_the_stack() -> None:
    fill = {"client_order_id": 1, "fill_qty": 3796, "fill_price": 10010, "side": "BUY"}
    fee = expected_delivery_fees_paise([fill], 20.0)
    notional = 3796 * 10010
    # STT 0.1% on a delivery buy dominates; brokerage is Rs 20 + GST once per order.
    assert 0.001 * notional < fee < 0.0015 * notional + 2360


def test_a_basket_over_the_full_d30_limit_subscribes_in_full_mode(tmp_path: Path) -> None:
    """Upstox V3 delivers nothing for a full_d30 subscription above 50 keys (2026-09-28)."""
    many = {"scope_keys": [f"K{i}" for i in range(51)],
            "legs": [{"instrument_key": f"K{i}"} for i in range(51)]}
    few = {"scope_keys": ["K0"], "legs": [{"instrument_key": "K0"}]}
    base = {"upstox_market_data_mode": "full_d30", **LIMITS}
    args = (tmp_path / "b.json",)
    assert session_config(base, *args, many, tmp_path, tmp_path / "s", {}, 1, 1)["upstox_market_data_mode"] == "full"
    assert session_config(base, *args, few, tmp_path, tmp_path / "s", {}, 1, 1)["upstox_market_data_mode"] == "full_d30"


def test_the_basket_is_paced_under_the_fill_limit_and_never_faster(tmp_path: Path) -> None:
    basket = {"scope_keys": ["K0"], "legs": [{"instrument_key": "K0"}]}
    args = (tmp_path / "b.json", basket, tmp_path, tmp_path / "s", {}, 1, 1)
    assert session_config({**LIMITS}, *args)["portfolio_orders_per_minute"] == 40
    assert session_config({"portfolio_orders_per_minute": 20, **LIMITS}, *args)["portfolio_orders_per_minute"] == 20


def test_a_leg_cut_mid_fill_is_topped_up_by_its_own_remainder_once(tmp_path: Path) -> None:
    # 2026-09-28: a pause and restart cut RICOAUTO's 345-share entry at 57; the replay held
    # the 57 for good. The remainder comes from the first order that filled, not today's price.
    def submit(i, qty, t): return {"event": "submit", "client_order_id": i, "symbol": "R", "tag": "basket_replay",
                                   "side": "BUY", "qty": qty, "ts_wall_ns": t}
    def fill(i, qty, t): return {"event": "fill", "client_order_id": i, "symbol": "R", "side": "BUY",
                                 "fill_qty": qty, "product": "DELIVERY", "ts_wall_ns": t}
    rejected_first = submit(9, 400, 0)  # never filled: not the order that sized the leg
    cut = [rejected_first, submit(1, 345, 1), fill(1, 38, 2), fill(1, 19, 3)]
    assert leg_remainders(cut, {"R": 57}) == {"R": 288}
    topped = cut + [submit(1, 288, 4), fill(1, 288, 5)]  # ids restart per process
    assert leg_remainders(topped, {"R": 345}) == {}  # bought: the next restart sends nothing
    assert leg_remainders(cut, {}) == {}  # flat legs take the ordinary full-leg path

    basket = _basket()
    for leg in basket["legs"]:
        leg["top_up_qty"] = 2796 if leg["instrument_key"] == "NSE_EQ|A" else 0
    run = _session(tmp_path, "20261006_091500", basket, t0=10**18, orders=[(1, "NSE_EQ|A", "BUY", 2796, 10010)],
                   restored=[{"symbol": "NSE_EQ|A", "qty": 1000, "product": "DELIVERY", "avg_price_paise": 10010},
                             {"symbol": "NSE_EQ|B", "qty": 7592, "product": "DELIVERY", "avg_price_paise": 5005}])
    c = score(run)["criteria"]
    assert c["every_leg_reaches_riskgate"]["expected"] == 1 and c["every_leg_reaches_riskgate"]["passed"]
    assert c["weights_reconcile"]["passed"], c["weights_reconcile"]  # 2,796 is the remainder, not 3,796
    silent = _session(tmp_path / "c2", "20261006_091500", basket, t0=10**18, orders=[],
                      restored=[{"symbol": "NSE_EQ|A", "qty": 1000, "product": "DELIVERY", "avg_price_paise": 10010}])
    assert score(silent)["criteria"]["every_leg_reaches_riskgate"]["missing"] == ["NSE_EQ|A", "NSE_EQ|B"]


def _ist_ns(day: str) -> int:
    import datetime as dt
    from zoneinfo import ZoneInfo
    return int(dt.datetime.fromisoformat(day + "T10:00").replace(tzinfo=ZoneInfo("Asia/Kolkata")).timestamp() * 1e9)


def test_a_held_name_past_a_bonus_ex_date_refuses_the_session() -> None:
    # MFT-176 / MFT-053: the engine keeps a held lot's pre-bonus qty and price while the feed
    # is raw, so after a 1:1 bonus the name reads as a ~50% loss. The next session must refuse.
    import datetime as dt
    from data.research.corporate_actions import to_actions
    def fill(sym, side, qty, day): return {"event": "fill", "symbol": sym, "side": side, "fill_qty": qty,
                                           "product": "DELIVERY", "ts_wall_ns": _ist_ns(day)}
    journal = [fill("NSE_EQ|INE002A01018", "BUY", 100, "2026-09-28"), fill("NSE_EQ|INE467B01029", "BUY", 50, "2026-09-28"),
               fill("NSE_EQ|INE009A01021", "BUY", 10, "2026-09-01"), fill("NSE_EQ|INE009A01021", "SELL", 10, "2026-09-02")]
    since = held_since(journal)
    assert since == {"NSE_EQ|INE002A01018": dt.date(2026, 9, 28), "NSE_EQ|INE467B01029": dt.date(2026, 9, 28)}  # flat: gone

    def row(isin, sym, ex, subject): return {"isin": isin, "symbol": sym, "exDate": ex, "subject": subject}
    actions = to_actions([
        row("INE002A01018", "RELIANCE", "29-Oct-2026", "Bonus 1:1"),
        row("INE002A01018", "RELIANCE", "27-Sep-2026", "Face Value Split From Rs 10 To Re 1"),  # before entry
        row("INE467B01029", "TCS", "15-Oct-2026", "Interim Dividend - Rs 10 Per Share"),
        row("INE999Z01011", "TCS", "20-Oct-2026", "Face Value Split From Rs 10 To Re 1"),  # re-ISINed: matched by symbol
        row("INE009A01021", "INFY", "10-Oct-2026", "Bonus 1:1"),  # no longer held
    ])
    symbols = {"NSE_EQ|INE467B01029": "TCS"}
    before = action_hits(since, actions, dt.date(2026, 10, 1), symbols)
    assert [(h["symbol"], h["kind"], h["blocking"]) for h in before] == [
        ("TCS", "dividend", False), ("TCS", "split", False), ("RELIANCE", "bonus", False)]
    refuse_on_blocking({"hits": before})  # all upcoming: the session may run

    after = action_hits(since, actions, dt.date(2026, 10, 29), symbols)
    assert [h["symbol"] for h in after if h["blocking"]] == ["TCS", "RELIANCE"]  # a dividend never blocks
    with pytest.raises(SystemExit, match="RELIANCE: bonus ex 2026-10-29"):
        refuse_on_blocking({"hits": after})
    assert action_hits(since, [], dt.date(2026, 10, 29), symbols) == []  # nothing announced: runs


def test_the_desk_terminal_re_judges_a_saved_check_against_today(tmp_path: Path) -> None:
    from ops.monitoring import desk_book
    path = tmp_path / "corporate_actions.json"
    path.write_text(json.dumps({"hits": [{"kind": "bonus", "ex_date": "2026-10-29", "blocking": False},
                                         {"kind": "dividend", "ex_date": "2026-10-01", "blocking": False}]}))
    assert [h["blocking"] for h in desk_book.corporate_actions(path, "2026-10-28")["hits"]] == [False, False]
    assert [h["blocking"] for h in desk_book.corporate_actions(path, "2026-10-29")["hits"]] == [True, False]
    assert desk_book.corporate_actions(tmp_path / "missing.json", "2026-10-29") is None
