from __future__ import annotations

import json
from pathlib import Path

from ops.scripts.paper_pnl_reconcile import reconcile

ACCEPTED = {"event": "order_accepted", "cl_ord_id": 1, "symbol": "NSE_FO|1", "side": "BUY", "qty": 1, "price_paise": 2321345}
FILL = {"event": "fill", "cl_ord_id": 1, "symbol": "NSE_FO|1", "qty": 1, "price_paise": 2321345}
JOURNAL_FILL = {"event": "fill", "client_order_id": 1, "symbol": "NSE_FO|1", "side": "BUY", "fill_qty": 1, "fill_price": 2321345}


def _session(tmp_path: Path, trades: list[dict], journal: list[dict]) -> Path:
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "trades.log").write_text("".join(json.dumps(r) + "\n" for r in trades), encoding="utf-8")
    (tmp_path / "journal.jsonl").write_text("".join(json.dumps(r) + "\n" for r in journal), encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"log_dir": str(tmp_path / "logs"), "order_fill_journal_path": str(tmp_path / "journal.jsonl"),
                                  "brokerage_per_executed_order": 20.0}), encoding="utf-8")
    return config


def test_matching_session_reconciles_to_the_paisa(tmp_path) -> None:
    # The 2026-09-24 part-2 session exactly: the engine booked -2,514 paise for one BUY.
    pnl = {"event": "pnl_update", "realized_paise": -2514, "unrealized_paise": 0}
    result = reconcile(_session(tmp_path, [ACCEPTED, FILL, pnl], [JOURNAL_FILL]))
    assert result["pnl_reconciled"] is True and result["recomputed_realized_paise"] == -2514


def test_engine_pnl_that_disagrees_with_its_own_fills_fails(tmp_path) -> None:
    pnl = {"event": "pnl_update", "realized_paise": -2000, "unrealized_paise": 0}  # fees under-booked
    result = reconcile(_session(tmp_path, [ACCEPTED, FILL, pnl], [JOURNAL_FILL]))
    assert result["pnl_reconciled"] is False and result["fills_match"] is True


def test_a_fill_missing_from_trades_log_fails(tmp_path) -> None:
    pnl = {"event": "pnl_update", "realized_paise": -2514, "unrealized_paise": 0}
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
