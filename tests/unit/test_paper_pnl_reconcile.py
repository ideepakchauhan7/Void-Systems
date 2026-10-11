from __future__ import annotations

import json
import sys
from pathlib import Path

from ops.scripts.paper_pnl_reconcile import main, reconcile

ACCEPTED = {"event": "order_accepted", "cl_ord_id": 1, "symbol": "NSE_FO|1", "side": "BUY", "qty": 1, "price_paise": 2321345}
FILL = {"event": "fill", "cl_ord_id": 1, "symbol": "NSE_FO|1", "qty": 1, "price_paise": 2321345}
JOURNAL_FILL = {"event": "fill", "client_order_id": 1, "symbol": "NSE_FO|1", "side": "BUY", "fill_qty": 1, "fill_price": 2321345}


def _session(tmp_path: Path, trades: list[dict], journal: list[dict]) -> Path:
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "trades.log").write_text("".join(json.dumps(r) + "\n" for r in trades), encoding="utf-8")
    pnl = next((r for r in reversed(trades) if r.get("event") == "pnl_update"), {})
    (tmp_path / "logs" / "system.log").write_text(json.dumps({
        "event": "shutdown", "ts_ns": 1_000_000_000_000, "ts_wall_ns": 1790330403504730959,
        "realized_paise": pnl.get("realized_paise", 0), "unrealized_paise": pnl.get("unrealized_paise", 0),
    }) + "\n", encoding="utf-8")
    (tmp_path / "journal.jsonl").write_text("".join(json.dumps(r) + "\n" for r in journal), encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"log_dir": str(tmp_path / "logs"), "order_fill_journal_path": str(tmp_path / "journal.jsonl"),
                                  "market_data_recording_dir": str(tmp_path / "ticks"),
                                  "brokerage_per_executed_order": 20.0}), encoding="utf-8")
    return config


def test_matching_realized_without_a_mark_is_incomplete(tmp_path) -> None:
    # The 2026-09-24 part-2 session: the engine booked -2,514 paise for one BUY then; at the
    # NSE cash charge corrected by MFT-183 (0.00297% -> 0.00307%) the same fill costs -2,516.
    pnl = {"event": "pnl_update", "realized_paise": -2516, "unrealized_paise": 0}
    result = reconcile(_session(tmp_path, [ACCEPTED, FILL, pnl], [JOURNAL_FILL]))
    assert result["status"] == "incomplete" and result["pnl_reconciled"] is True
    assert result["daily_pnl_reconciled"] is False
    assert result["recomputed_realized_paise"] == -2516


def test_engine_pnl_that_disagrees_with_its_own_fills_fails(tmp_path) -> None:
    pnl = {"event": "pnl_update", "realized_paise": -2000, "unrealized_paise": 0}  # fees under-booked
    result = reconcile(_session(tmp_path, [ACCEPTED, FILL, pnl], [JOURNAL_FILL]))
    assert result["pnl_reconciled"] is False and result["fills_match"] is True


def test_a_fill_missing_from_trades_log_fails(tmp_path) -> None:
    pnl = {"event": "pnl_update", "realized_paise": -2516, "unrealized_paise": 0}
    second = dict(JOURNAL_FILL, client_order_id=2)
    result = reconcile(_session(tmp_path, [ACCEPTED, FILL, pnl], [JOURNAL_FILL, second]))
    assert result["pnl_reconciled"] is False and result["only_in_journal"]


def test_fills_without_any_engine_pnl_record_fail(tmp_path) -> None:
    assert reconcile(_session(tmp_path, [ACCEPTED, FILL], [JOURNAL_FILL]))["pnl_reconciled"] is False


def test_missing_inputs_are_an_error_not_a_pass(tmp_path) -> None:
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"log_dir": str(tmp_path / "nope"), "order_fill_journal_path": str(tmp_path / "nope.jsonl")}))
    result = reconcile(config)
    assert result["pnl_reconciled"] is False and "missing input" in result["error"]


def test_a_delivery_fill_is_recomputed_with_the_delivery_stack() -> None:
    # MFT-159: the engine charges a DELIVERY fill equity-delivery rates (STT 0.1% on the buy).
    from ops.scripts.basket_replay import expected_delivery_fees_paise
    from ops.scripts.paper_pnl_reconcile import recompute_realized

    fill = {"id": 1, "symbol": "X", "side": "BUY", "qty": 100, "price": 10010}
    delivery = recompute_realized([dict(fill, product="DELIVERY")], 20.0)
    intraday = recompute_realized([dict(fill, product="UNSET")], 20.0)
    assert intraday - delivery >= 0.001 * 100 * 10010 - 1  # the delivery buy's STT
    expected = expected_delivery_fees_paise(
        [{"client_order_id": 1, "fill_qty": 100, "fill_price": 10010, "side": "BUY"}], 20.0)
    assert abs(-delivery - expected) <= 1


def test_a_campaign_session_reconciles_from_its_restored_lots(tmp_path) -> None:
    # MFT-143: the journal holds an earlier session's buy; this session (startup at t=100)
    # restores 10 @ Rs 100.00 and sells them @ Rs 101.00. Only the sell is this session's.
    from ops.scripts.paper_pnl_reconcile import recompute_realized

    earlier = {"event": "fill", "client_order_id": 1, "symbol": "S", "side": "BUY", "fill_qty": 10,
               "fill_price": 10000, "product": "DELIVERY", "ts_wall_ns": 50}
    sell = {"event": "fill", "client_order_id": 2, "symbol": "S", "side": "SELL", "fill_qty": 10,
            "fill_price": 10100, "product": "DELIVERY", "ts_wall_ns": 150}
    realized = recompute_realized([{"id": 2, "symbol": "S", "side": "SELL", "qty": 10, "price": 10100,
                                    "product": "DELIVERY"}], 20.0, {"S": (10, 10000)})
    assert realized < 1000  # +Rs 10 gross, less the sell's fees
    accepted = {"event": "order_accepted", "cl_ord_id": 2, "symbol": "S", "side": "SELL", "qty": 10, "price_paise": 10100}
    fill = {"event": "fill", "cl_ord_id": 2, "symbol": "S", "qty": 10, "price_paise": 10100}
    pnl = {"event": "pnl_update", "realized_paise": realized, "unrealized_paise": 0}
    config = _session(tmp_path, [accepted, fill, pnl], [earlier, sell])
    (tmp_path / "logs" / "system.log").write_text("".join(json.dumps(r) + "\n" for r in [
        {"event": "startup", "ts_wall_ns": 100},
        {"event": "journal_position_restored", "symbol": "S", "qty": 10, "product": "DELIVERY", "avg_price_paise": 10000},
        {"event": "shutdown", "ts_ns": 10_000_000_000, "ts_wall_ns": 200,
         "realized_paise": realized, "unrealized_paise": 0}]), encoding="utf-8")
    result = reconcile(config)
    assert result["pnl_reconciled"] is True and result["total_pnl_reconciled"] is True
    assert result["status"] == "clean"  # the carried lot was fully closed; no final mark is needed
    assert result["fills_match"] and result["recomputed_realized_paise"] == realized
    assert result["journal_fills"] == 1 and result["restored_positions"] == 1


def test_restart_without_new_fills_reconciles_prior_delivery_fee(tmp_path) -> None:
    earlier = {"event": "fill", "client_order_id": 1, "symbol": "S", "side": "BUY", "fill_qty": 10,
               "fill_price": 10000, "product": "DELIVERY", "ts_wall_ns": 50}
    fee = {"event": "pnl_fee", "symbol": "S", "product": "DELIVERY", "fee_paise": 123,
           "ts_wall_ns": 60}
    config = _session(tmp_path, [], [earlier, fee])
    (tmp_path / "logs" / "system.log").write_text("".join(json.dumps(r) + "\n" for r in [
        {"event": "startup", "ts_wall_ns": 100},
        {"event": "journal_position_restored", "symbol": "S", "qty": 10,
         "product": "DELIVERY", "avg_price_paise": 10000},
        {"event": "shutdown", "ts_ns": 10_000_000_000, "ts_wall_ns": 200,
         "realized_paise": -123, "unrealized_paise": 0}]), encoding="utf-8")
    result = reconcile(config)
    assert result["pnl_reconciled"] is True
    assert result["restored_realized_paise"] == result["recomputed_realized_paise"] == -123
    assert result["journal_fills"] == result["trades_log_fills"] == 0
    assert result["status"] == "incomplete"  # no prior-close mark for the open lot


def test_open_position_daily_mark_and_breach(tmp_path) -> None:
    pnl = {"event": "pnl_update", "realized_paise": -2516, "unrealized_paise": 200}
    config = _session(tmp_path, [ACCEPTED, FILL, pnl], [JOURNAL_FILL])
    ticks = tmp_path / "ticks" / "20260925"
    ticks.mkdir(parents=True)
    tick = {"type": "snapshot", "symbol": "NSE_FO|1", "ts_ns": 999_000_000_000,
            "bids": [[23214.45, 1]], "asks": [[23216.45, 1]]}
    (ticks / "ticks.jsonl").write_text(json.dumps(tick) + "\n", encoding="utf-8")
    clean = reconcile(config)
    assert clean["pnl_reconciled"] and clean["daily_pnl_reconciled"]
    assert clean["recomputed_daily_paise"] == -2316
    (tmp_path / "logs" / "system.log").write_text(json.dumps({
        "event": "shutdown", "ts_ns": 1_000_000_000_000, "ts_wall_ns": 1790330403504730959,
        "realized_paise": -2516, "unrealized_paise": 400}) + "\n", encoding="utf-8")
    breach = reconcile(config)
    assert breach["status"] == "breach" and not breach["daily_pnl_reconciled"]
    tick["ts_ns"] = 1
    (ticks / "ticks.jsonl").write_text(json.dumps(tick) + "\n", encoding="utf-8")
    incomplete = reconcile(config)
    assert incomplete["status"] == "incomplete" and incomplete["daily_pnl_reconciled"] is False
    assert incomplete["recomputed_daily_paise"] is None


def test_daily_breach_writes_a_local_alert(tmp_path, monkeypatch) -> None:
    pnl = {"event": "pnl_update", "realized_paise": -2516, "unrealized_paise": 0}
    config = _session(tmp_path, [ACCEPTED, FILL, pnl], [JOURNAL_FILL])
    ticks = tmp_path / "ticks" / "20260925"
    ticks.mkdir(parents=True)
    (ticks / "ticks.jsonl").write_text(json.dumps({
        "type": "snapshot", "symbol": "NSE_FO|1", "ts_ns": 999_000_000_000,
        "bids": [[23214.45, 1]], "asks": [[23216.45, 1]]}) + "\n", encoding="utf-8")
    alert_path = tmp_path / "alerts.jsonl"
    monkeypatch.setenv("VOID_SYSTEMS_ALERT_LOG", str(alert_path))
    monkeypatch.setattr(sys, "argv", ["paper_pnl_reconcile.py", "--config", str(config)])
    assert main() == 1
    assert json.loads(alert_path.read_text().splitlines()[0])["event"] == "independent_daily_pnl_breach"
