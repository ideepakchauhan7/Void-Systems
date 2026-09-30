from __future__ import annotations

from data.research.india_costs import InstrumentClass, brokerage_for, rates_for
from ops.reconciliation.full_reconcile import cost_summary, gross_pnl_from_fills


def fill(symbol: str, side: str, qty: int, price: float) -> dict:
    return {"symbol": symbol, "side": side, "qty": qty, "price": price}


def test_gross_pnl_simple_long_round_trip() -> None:
    fills = [
        fill("SIM", "BUY", 10, 100.0),
        fill("SIM", "SELL", 10, 105.0),
    ]
    assert gross_pnl_from_fills(fills) == 50.0


def test_gross_pnl_simple_short_round_trip() -> None:
    fills = [
        fill("SIM", "SELL", 5, 100.0),
        fill("SIM", "BUY", 5, 95.0),
    ]
    assert gross_pnl_from_fills(fills) == 25.0


def test_gross_pnl_partial_close_fifo() -> None:
    fills = [
        fill("SIM", "BUY", 10, 100.0),
        fill("SIM", "SELL", 4, 110.0),
        fill("SIM", "SELL", 6, 90.0),
    ]
    # 4 @ (110-100) = 40, 6 @ (90-100) = -60
    assert gross_pnl_from_fills(fills) == -20.0


def test_gross_pnl_unclosed_position_contributes_zero() -> None:
    fills = [fill("SIM", "BUY", 10, 100.0)]
    assert gross_pnl_from_fills(fills) == 0.0


def test_gross_pnl_isolates_by_symbol() -> None:
    fills = [
        fill("A", "BUY", 10, 100.0),
        fill("B", "SELL", 5, 50.0),
        fill("A", "SELL", 10, 101.0),
        fill("B", "BUY", 5, 48.0),
    ]
    # A: 10 @ (101-100) = 10; B: 5 @ (50-48) = 10
    assert gross_pnl_from_fills(fills) == 20.0


def test_gross_pnl_ignores_invalid_rows() -> None:
    fills = [
        fill("SIM", "BUY", 0, 100.0),
        fill("SIM", "BUY", 10, 0.0),
        {"symbol": "SIM", "side": "UNKNOWN", "qty": 10, "price": 100.0},
    ]
    assert gross_pnl_from_fills(fills) == 0.0


# MFT-048: full_reconcile.cost_summary() replaced a call into
# agents.shared.firm_management.transaction_costs(), which hardcoded its own
# rate table -- missing the 2026-04-01 F&O STT hike -- alongside the
# canonical model in void-systems/markets/strategies/costs/india_transaction_costs.h and its
# Python mirror void-systems/research/data/research/india_costs.py. These tests pin cost_summary to
# that canonical model rather than to any rate literal, so the two cannot
# silently drift back apart.


def fill_with_order(order_id: str, symbol: str, side: str, qty: int, price: float) -> dict:
    return {"order_id": order_id, "symbol": symbol, "side": side, "qty": qty, "price": price}


def test_cost_summary_matches_canonical_model_for_a_single_order() -> None:
    # One order, two fills of the same order id -- a buy and its closing sell.
    fills = [
        fill_with_order("O1", "SIM", "BUY", 100, 100.0),
        fill_with_order("O1", "SIM", "SELL", 100, 105.0),
    ]
    result = cost_summary(fills)
    r = rates_for(InstrumentClass.EQUITY_INTRADAY)
    buy_notional = 100 * 100.0
    sell_notional = 100 * 105.0
    expected_stt = sell_notional * r.stt_sell  # equity intraday: buy-side STT is 0
    expected_exchange = (buy_notional + sell_notional) * r.exchange_txn
    expected_sebi = (buy_notional + sell_notional) * r.sebi
    expected_stamp = buy_notional * r.stamp_buy
    # Brokerage is charged ONCE per order on the order's combined notional,
    # not once per fill -- a real broker does not charge its flat fee twice
    # for one order that filled in two pieces.
    expected_brokerage = brokerage_for(buy_notional + sell_notional, r)
    expected_gst = (expected_brokerage + expected_exchange + expected_sebi) * r.gst_rate
    assert result["turnover"] == buy_notional + sell_notional
    assert result["buy_value"] == buy_notional
    assert result["sell_value"] == sell_notional
    assert abs(result["stt"] - expected_stt) < 1e-9
    assert abs(result["exchange"] - expected_exchange) < 1e-9
    assert abs(result["sebi"] - expected_sebi) < 1e-9
    assert abs(result["stamp_duty"] - expected_stamp) < 1e-9
    assert abs(result["brokerage"] - expected_brokerage) < 1e-9
    assert abs(result["gst"] - expected_gst) < 1e-9
    expected_total = expected_brokerage + expected_stt + expected_exchange + expected_sebi + expected_stamp + expected_gst
    assert abs(result["total"] - expected_total) < 1e-9


def test_cost_summary_charges_brokerage_once_per_order_not_per_fill() -> None:
    # The same order filling in three partial pieces must be charged
    # brokerage once, on the order's total notional -- not three times.
    single_fill = cost_summary([fill_with_order("O1", "SIM", "BUY", 300, 100.0)])
    three_partial_fills = cost_summary([
        fill_with_order("O1", "SIM", "BUY", 100, 100.0),
        fill_with_order("O1", "SIM", "BUY", 100, 100.0),
        fill_with_order("O1", "SIM", "BUY", 100, 100.0),
    ])
    assert single_fill["brokerage"] == three_partial_fills["brokerage"]
    # But two DISTINCT orders of the same total notional ARE charged twice.
    two_orders = cost_summary([
        fill_with_order("O1", "SIM", "BUY", 150, 100.0),
        fill_with_order("O2", "SIM", "BUY", 150, 100.0),
    ])
    # Flattrade (MFT-186) charges nil brokerage, so distinct orders cost the same;
    # the once-per-order grouping itself is pinned by india_costs' DP test.
    assert two_orders["brokerage"] == single_fill["brokerage"] == 0.0


def test_cost_summary_falls_back_to_a_synthetic_order_key_when_order_id_is_missing() -> None:
    # full_reconcile._match_key() (used inside cost_summary) falls back to a
    # symbol/side/qty/price composite key when no order id is present. Two
    # fills lacking an order id but with distinct prices are correctly
    # grouped as separate orders; turnover and buy_value always sum per fill
    # regardless of grouping, since only brokerage depends on the order key.
    fills = [
        {"symbol": "SIM", "side": "BUY", "qty": 10, "price": 100.0},
        {"symbol": "SIM", "side": "BUY", "qty": 10, "price": 101.0},
    ]
    result = cost_summary(fills)
    assert result["turnover"] == 2010.0
    assert result["buy_value"] == 2010.0
    r = rates_for(InstrumentClass.EQUITY_INTRADAY)
    # Distinct composite keys (different price) -> charged as two orders.
    expected_brokerage = brokerage_for(1000.0, r) + brokerage_for(1010.0, r)
    assert abs(result["brokerage"] - expected_brokerage) < 1e-9


def test_cost_summary_ignores_invalid_rows() -> None:
    fills = [
        fill_with_order("O1", "SIM", "BUY", 0, 100.0),
        fill_with_order("O2", "SIM", "BUY", 10, 0.0),
        {"order_id": "O3", "symbol": "SIM", "side": "UNKNOWN", "qty": 10, "price": 100.0},
    ]
    result = cost_summary(fills)
    assert result["turnover"] == 0.0
    assert result["total"] == 0.0


def test_cost_summary_costs_a_delivery_fill_at_the_delivery_class() -> None:
    # MFT-051: a DELIVERY fill pays STT on both sides; it must not be costed intraday.
    fills = [fill_with_order("7", "SIM", "BUY", 100, 100.0)]
    intraday = cost_summary(fills)
    delivery = cost_summary(fills, {"7": "DELIVERY"})
    r = rates_for(InstrumentClass.EQUITY_DELIVERY)
    assert abs(delivery["stt"] - 100 * 100.0 * r.stt_buy) < 1e-9
    assert delivery["stt"] > intraday["stt"]


def test_past_session_date_skips_the_broker_and_names_the_report_by_session(tmp_path, monkeypatch) -> None:
    import json

    import ops.reconciliation.full_reconcile as fr

    def broker_must_not_be_called():
        raise AssertionError("broker queried for a past session")

    monkeypatch.setattr(fr, "fetch_broker_fills", broker_must_not_be_called)
    monkeypatch.setattr(fr, "log_agent", lambda *a, **k: None)
    trades = tmp_path / "trades.log"
    trades.write_text(
        json.dumps({"event": "order_accepted", "cl_ord_id": 1, "symbol": "NSE_EQ|X", "side": "BUY", "qty": 10, "price_paise": 10000}) + "\n"
        + json.dumps({"event": "fill", "cl_ord_id": 1, "symbol": "NSE_EQ|X", "qty": 10, "price_paise": 10000}) + "\n"
    )
    journal = tmp_path / "journal.jsonl"
    journal.write_text(json.dumps({"event": "fill", "client_order_id": 1, "product": "DELIVERY"}) + "\n")

    report = fr.reconcile(session_date="20200101", trades_log=trades, journal=journal, reports_dir=tmp_path)

    assert report["path"] == str(tmp_path / "reconciliation_20200101.json")
    assert report["date"] == "2020-01-01"
    assert report["broker_error"] in {"broker_trades_are_today_only", "paper_mode_no_broker_fills_expected"}
    assert report["broker_available"] is False
    assert report["products_from_journal"] == 1
    assert report["total_costs"]["stt"] == cost_summary(
        [fill_with_order("1", "NSE_EQ|X", "BUY", 10, 100.0)], {"1": "DELIVERY"})["stt"]
