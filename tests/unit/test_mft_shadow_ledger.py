from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from data.research.india_costs import InstrumentClass
from data.research.mft_shadow_ledger import (
    AssetType, Fill, Instrument, Mark, Provenance, Quote, ShadowLedger,
)


UTC = timezone.utc
BASE = datetime(2026, 1, 1, tzinfo=UTC)


def evidence(at=BASE, *, source="fixture"):
    stamp = at.astimezone(UTC)
    return Provenance(source, "fixture-v1", hashlib.sha256(source.encode()).hexdigest(), stamp, stamp)


def quote(bid, ask, observed_at):
    return Quote(bid, ask, observed_at, evidence(observed_at, source="quotes"))


def fill(*args, **kwargs):
    kwargs.setdefault("provenance", evidence(args[4] if len(args) > 4 else kwargs["at"], source="fills"))
    q = kwargs.get("quote")
    if q is not None and q.provenance is None:
        kwargs["quote"] = Quote(q.bid, q.ask, q.observed_at, evidence(q.observed_at, source="quotes"))
    return Fill(*args, **kwargs)


def mark_input(price, quote_data=None, greeks=None, margin_inr=None):
    observed = quote_data.observed_at if quote_data else BASE
    source_time = evidence(observed, source="marks")
    return Mark(price, quote_data, greeks, margin_inr, source_time,
                evidence(observed, source="greeks") if greeks is not None else None,
                evidence(observed, source="margin") if margin_inr is not None else None)


def test_equity_round_trip_reconciles_cash_value_and_costs():
    ledger = ShadowLedger(100_000)
    ledger.add_instrument(Instrument("ABC", AssetType.EQUITY, InstrumentClass.EQUITY_INTRADAY))
    ledger.apply_fill(fill("ABC", "BUY", 10, 100, datetime(2026, 1, 1, tzinfo=UTC), "b"))
    open_mark = ledger.mark({"ABC": mark_input(100)}, at=datetime(2026, 1, 1, 1, tzinfo=UTC))
    assert open_mark["equity_inr"] == pytest.approx(100_000 - open_mark["transaction_costs_inr"])
    ledger.apply_fill(fill("ABC", "SELL", 10, 100, datetime(2026, 1, 1, 2, tzinfo=UTC), "s"))
    close = ledger.mark({}, at=datetime(2026, 1, 1, 3, tzinfo=UTC))
    assert close["market_value_inr"] == 0
    assert close["equity_inr"] == pytest.approx(100_000 - close["transaction_costs_inr"])
    assert close["transaction_costs_inr"] > 0
    assert close["orders_emitted"] == 0


def test_future_uses_dated_contract_and_settles_variation_not_notional():
    ledger = ShadowLedger(100_000)
    expiry = datetime(2026, 3, 26, tzinfo=UTC)
    ledger.add_instrument(Instrument("NIFTY-20260326", AssetType.FUTURE,
                                     InstrumentClass.EQUITY_FUTURES, 25, expiry))
    ledger.apply_fill(fill("NIFTY-20260326", "BUY", 1, 100, datetime(2026, 1, 1, tzinfo=UTC), "b"))
    mark = ledger.mark({"NIFTY-20260326": mark_input(105, margin_inr=20_000)},
                       at=datetime(2026, 1, 1, 1, tzinfo=UTC))
    assert mark["cash_inr"] == pytest.approx(100_000 + 125 - mark["transaction_costs_inr"])
    assert mark["market_value_inr"] == 0
    ledger.apply_fill(fill("NIFTY-20260326", "SELL", 1, 110,
                           datetime(2026, 1, 1, 2, tzinfo=UTC), "s"))
    close = ledger.mark({}, at=datetime(2026, 1, 1, 3, tzinfo=UTC))
    assert close["cash_inr"] == pytest.approx(100_000 + 250 - close["transaction_costs_inr"])
    with pytest.raises(ValueError, match="dated contracts"):
        Instrument("NIFTY-CONT", AssetType.FUTURE, InstrumentClass.EQUITY_FUTURES, 25)


def test_option_needs_executable_quotes_greeks_margin_and_explicit_cash_settlement():
    ledger = ShadowLedger(100_000)
    expiry = datetime(2026, 1, 2, tzinfo=UTC)
    ledger.add_instrument(Instrument("NIFTY-C-100", AssetType.OPTION,
                                     InstrumentClass.EQUITY_OPTIONS, 25, expiry, "cash",
                                     "call", 100, "NIFTY"))
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    opening_quote = quote(9, 10, t0)
    with pytest.raises(ValueError, match="quote evidence"):
        ledger.apply_fill(fill("NIFTY-C-100", "BUY", 1, 10, t0, "b"))
    ledger.apply_fill(fill("NIFTY-C-100", "BUY", 1, 10, t0, "b", quote=opening_quote))
    greeks = {"delta": .5, "gamma": .1, "vega": 2, "theta": -1}
    marked = ledger.mark({"NIFTY-C-100": mark_input(10, quote(9, 10, t0 + timedelta(minutes=1)),
                                                greeks, margin_inr=250)},
                         at=t0 + timedelta(minutes=1))
    assert marked["greeks"]["delta"] == pytest.approx(12.5)
    with pytest.raises(ValueError, match="explicitly cash-settled"):
        ledger.mark({"NIFTY-C-100": mark_input(0, quote(0, 0, expiry), greeks, 0)}, at=expiry)
    ledger.settle_cash_option("NIFTY-C-100", underlying_settlement_price=0, at=expiry,
                              settlement_cost_inr=0, provenance=evidence(expiry, source="settlement"))
    closed = ledger.mark({}, at=expiry + timedelta(minutes=1))
    assert closed["positions"]["default:NIFTY-C-100"] == 0


def test_cash_option_expiry_payout_is_derived_from_contract_terms():
    ledger = ShadowLedger(100_000)
    expiry = datetime(2026, 1, 2, tzinfo=UTC)
    ledger.add_instrument(Instrument("NIFTY-C-100", AssetType.OPTION,
                                     InstrumentClass.EQUITY_OPTIONS, 25, expiry, "cash",
                                     "call", 100, "NIFTY"))
    opened = expiry - timedelta(days=1)
    ledger.apply_fill(fill("NIFTY-C-100", "BUY", 2, 10, opened, "buy",
                            quote=quote(9, 10, opened)))
    ledger.settle_cash_option("NIFTY-C-100", underlying_settlement_price=120, at=expiry,
                              settlement_cost_inr=0,
                              provenance=evidence(expiry, source="settlement"))
    event = ledger.events[-1]
    assert event["intrinsic_value"] == pytest.approx(20)
    assert event["cash_delta_inr"] == pytest.approx(1_000)
    assert ledger.positions[("default", "NIFTY-C-100")].quantity == 0


def test_partial_multi_leg_fills_are_reconciled_but_never_report_complete():
    ledger = ShadowLedger(100_000)
    ledger.add_instrument(Instrument("CALL", AssetType.OPTION, InstrumentClass.EQUITY_OPTIONS,
                                     25, datetime(2026, 3, 1, tzinfo=UTC), "cash",
                                     "call", 100, "NIFTY"))
    ledger.add_instrument(Instrument("PUT", AssetType.OPTION, InstrumentClass.EQUITY_OPTIONS,
                                     25, datetime(2026, 3, 1, tzinfo=UTC), "cash",
                                     "put", 100, "NIFTY"))
    ledger.declare_combo("straddle", {"CALL": 1, "PUT": 1})
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    ledger.apply_fill(fill("CALL", "BUY", 1, 10, t0, "call", "straddle", quote(9, 10, t0)))
    greeks = {"delta": .5, "gamma": .1, "vega": 2, "theta": -1}
    result = ledger.mark({"CALL": mark_input(10, quote(9, 10, t0 + timedelta(minutes=1)), greeks, 100)},
                         at=t0 + timedelta(minutes=1))
    assert result["combo_status"]["straddle"] == "PARTIAL"
    assert result["execution_complete"] is False
    assert result["positions"]["default:CALL"] == 1
    assert result["positions"].get("default:PUT", 0) == 0


def test_multi_leg_completion_requires_exact_declared_quantity_per_leg():
    ledger = ShadowLedger(100_000)
    expiry = datetime(2026, 3, 1, tzinfo=UTC)
    for symbol in ("CALL", "PUT"):
        ledger.add_instrument(Instrument(symbol, AssetType.OPTION, InstrumentClass.EQUITY_OPTIONS,
                                         25, expiry, "cash", "call" if symbol == "CALL" else "put",
                                         100, "NIFTY"))
    ledger.declare_combo("ratio-spread", {"CALL": 2, "PUT": -1})
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    ledger.apply_fill(fill("CALL", "BUY", 1, 10, t0, "call-1", "ratio-spread", quote(9, 10, t0)))
    ledger.apply_fill(fill("CALL", "BUY", .5, 10, t0 + timedelta(seconds=1), "call-2",
                           "ratio-spread", quote(9, 10, t0 + timedelta(seconds=1))))
    with pytest.raises(ValueError, match="exceeds its declared quantity"):
        ledger.apply_fill(fill("CALL", "BUY", 1, 10, t0 + timedelta(seconds=2), "call-over",
                               "ratio-spread", quote(9, 10, t0 + timedelta(seconds=2))))
    greeks = {"delta": .5, "gamma": .1, "vega": 2, "theta": -1}
    quotes = {s: mark_input(10, quote(9, 10, t0 + timedelta(minutes=1)), greeks, 100) for s in ("CALL",)}
    result = ledger.mark(quotes, at=t0 + timedelta(minutes=1))
    assert result["combo_status"]["ratio-spread"] == "PARTIAL"
    assert result["execution_complete"] is False

    # Complete the remaining long quantity and the one-contract short wing.
    ledger.apply_fill(fill("CALL", "BUY", .5, 10, t0 + timedelta(minutes=2), "call-3",
                           "ratio-spread", quote(9, 10, t0 + timedelta(minutes=2))))
    ledger.apply_fill(fill("PUT", "SELL", 1, 9, t0 + timedelta(minutes=2), "put-1",
                           "ratio-spread", quote(9, 10, t0 + timedelta(minutes=2))))
    full = ledger.mark({s: mark_input(10, quote(9, 10, t0 + timedelta(minutes=3)), greeks, 100)
                        for s in ("CALL", "PUT")}, at=t0 + timedelta(minutes=3))
    assert full["combo_status"]["ratio-spread"] == "COMPLETE"
    assert full["execution_complete"] is True
    assert full["positions"]["default:CALL"] == 2
    assert full["positions"]["default:PUT"] == -1


def test_split_dividend_require_source_hash_and_update_shares_and_cash():
    ledger = ShadowLedger(10_000)
    ledger.add_instrument(Instrument("ABC", AssetType.EQUITY, InstrumentClass.EQUITY_DELIVERY))
    ledger.apply_fill(fill("ABC", "BUY", 2, 100, datetime(2026, 1, 1, tzinfo=UTC), "b"))
    ledger.apply_equity_action("ABC", kind="split", value=2, at=datetime(2026, 1, 1, 1, tzinfo=UTC),
                               provenance=evidence(datetime(2026, 1, 1, 1, tzinfo=UTC), source="actions"))
    ledger.apply_equity_action("ABC", kind="dividend", value=3, at=datetime(2026, 1, 1, 2, tzinfo=UTC),
                               provenance=evidence(datetime(2026, 1, 1, 2, tzinfo=UTC), source="actions"))
    result = ledger.mark({"ABC": mark_input(50)}, at=datetime(2026, 1, 1, 3, tzinfo=UTC))
    assert result["positions"]["default:ABC"] == 4
    assert result["cash_inr"] == pytest.approx(10_000 - 200 - result["transaction_costs_inr"] + 12)
    assert result["equity_inr"] == pytest.approx(10_000 - result["transaction_costs_inr"] + 12)


def test_sleeve_attribution_and_partial_delivery_order_dp_charge():
    ledger = ShadowLedger(100_000)
    ledger.add_instrument(Instrument("ABC", AssetType.EQUITY, InstrumentClass.EQUITY_DELIVERY))
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    ledger.apply_fill(fill("ABC", "SELL", 2, 100, t0, "sell-order", sleeve="alpha"))
    first_cost = ledger.cumulative_costs_inr
    ledger.apply_fill(fill("ABC", "SELL", 3, 100, t0 + timedelta(seconds=1),
                           "sell-order", sleeve="alpha"))
    # Rs 20 DP plus GST should accrue once for both partial fills of one order.
    assert ledger.cumulative_costs_inr - first_cost < 1.0
    result = ledger.mark({"ABC": mark_input(100)}, at=t0 + timedelta(minutes=1))
    assert result["positions"]["alpha:ABC"] == -5
    assert result["sleeve_market_values_inr"]["alpha"] == -500
    assert result["sleeve_costs_inr"]["alpha"] == pytest.approx(result["transaction_costs_inr"])


def test_mark_requires_exact_open_positions_and_failed_marks_are_atomic():
    ledger = ShadowLedger(10_000)
    ledger.add_instrument(Instrument("ABC", AssetType.EQUITY, InstrumentClass.EQUITY_INTRADAY))
    ledger.apply_fill(fill("ABC", "BUY", 2, 100, datetime(2026, 1, 1, tzinfo=UTC), "b"))
    before = (ledger.cash_inr, ledger.last_mark_at, dict(ledger.positions))
    with pytest.raises(ValueError, match="Every and only open position"):
        ledger.mark({}, at=datetime(2026, 1, 1, 1, tzinfo=UTC))
    with pytest.raises(ValueError, match="Every and only open position"):
        ledger.mark({"ABC": mark_input(100), "EXTRA": mark_input(1)}, at=datetime(2026, 1, 1, 1, tzinfo=UTC))
    assert (ledger.cash_inr, ledger.last_mark_at, ledger.positions) == before
    result = ledger.mark({"ABC": mark_input(105)}, at=datetime(2026, 1, 1, 1, tzinfo=UTC))
    assert result["equity_inr"] == pytest.approx(result["cash_inr"] + result["market_value_inr"])
    assert result["equity_inr"] == pytest.approx(10_000 + 10 - result["transaction_costs_inr"])


def test_mixed_equity_future_option_snapshot_reconciles_cash_equity_greeks_and_margin():
    ledger = ShadowLedger(100_000)
    ledger.add_instrument(Instrument("ABC", AssetType.EQUITY, InstrumentClass.EQUITY_INTRADAY))
    ledger.add_instrument(Instrument("FUT-MAR", AssetType.FUTURE, InstrumentClass.EQUITY_FUTURES,
                                     25, datetime(2026, 3, 26, tzinfo=UTC)))
    ledger.add_instrument(Instrument("CALL-MAR", AssetType.OPTION, InstrumentClass.EQUITY_OPTIONS,
                                     25, datetime(2026, 3, 26, tzinfo=UTC), "cash",
                                     "call", 100, "ABC"))
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    ledger.apply_fill(fill("ABC", "BUY", 5, 100, t0, "eq", sleeve="cash"))
    ledger.apply_fill(fill("FUT-MAR", "BUY", 1, 100, t0, "fut", sleeve="trend"))
    ledger.apply_fill(fill("CALL-MAR", "BUY", 1, 10, t0, "opt", quote=quote(9, 10, t0), sleeve="hedge"))
    greeks = {"delta": .5, "gamma": .1, "vega": 2, "theta": -1}
    at = t0 + timedelta(minutes=1)
    result = ledger.mark({
        "ABC": mark_input(102),
        "FUT-MAR": mark_input(105, margin_inr=20_000),
        "CALL-MAR": mark_input(12, quote(11, 12, at), greeks, margin_inr=500),
    }, at=at)
    assert result["equity_inr"] == pytest.approx(result["cash_inr"] + result["market_value_inr"])
    assert result["cash_inr"] == pytest.approx(
        100_000 - 500 - 250 + 125 - result["transaction_costs_inr"])
    assert result["market_value_inr"] == pytest.approx(5 * 102 + 1 * 12 * 25)
    assert result["equity_inr"] == pytest.approx(
        100_000 + (102 - 100) * 5 + (105 - 100) * 25 + (12 - 10) * 25
        - result["transaction_costs_inr"])
    assert result["margin_inr"] == 20_500
    assert result["margin_headroom_inr"] == pytest.approx(result["equity_inr"] - 20_500)
    assert result["greeks"]["delta"] == pytest.approx(12.5)
    assert result["margin_feasible"] is True


def test_bad_later_instrument_mark_does_not_partially_settle_future_or_advance_snapshot():
    ledger = ShadowLedger(100_000)
    ledger.add_instrument(Instrument("FUT", AssetType.FUTURE, InstrumentClass.EQUITY_FUTURES,
                                     25, datetime(2026, 3, 26, tzinfo=UTC)))
    ledger.add_instrument(Instrument("OPT", AssetType.OPTION, InstrumentClass.EQUITY_OPTIONS,
                                     25, datetime(2026, 3, 26, tzinfo=UTC), "cash",
                                     "put", 100, "ABC"))
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    ledger.apply_fill(fill("FUT", "BUY", 1, 100, t0, "f"))
    ledger.apply_fill(fill("OPT", "BUY", 1, 10, t0, "o", quote=quote(9, 10, t0)))
    cash_before = ledger.cash_inr
    basis_before = ledger.positions[("default", "FUT")].future_basis
    with pytest.raises(ValueError, match="stale"):
        ledger.mark({
            "FUT": mark_input(110, margin_inr=20_000),
            "OPT": mark_input(11, quote(10, 11, t0), {"delta": .5, "gamma": .1, "vega": 2, "theta": -1}, 250),
        }, at=t0 + timedelta(minutes=2))
    assert ledger.cash_inr == cash_before
    assert ledger.positions[("default", "FUT")].future_basis == basis_before
    assert ledger.last_mark_at is None
    diagnostic = ledger.mark_with_status({
        "FUT": mark_input(110, margin_inr=20_000),
        "OPT": mark_input(11, quote(10, 11, t0),
                          {"delta": .5, "gamma": .1, "vega": 2, "theta": -1}, 250),
    }, at=t0 + timedelta(minutes=2))
    assert diagnostic["status"] == "DIAGNOSTIC"
    assert "stale" in diagnostic["reason"].lower()
    assert ledger.cash_inr == cash_before
    assert ledger.last_mark_at is None


def test_contract_roll_is_close_old_and_open_dated_new_contract_with_reconciled_pnl():
    ledger = ShadowLedger(100_000)
    old_expiry, new_expiry = datetime(2026, 1, 29, tzinfo=UTC), datetime(2026, 2, 26, tzinfo=UTC)
    ledger.add_instrument(Instrument("FUT-JAN", AssetType.FUTURE, InstrumentClass.EQUITY_FUTURES,
                                     25, old_expiry))
    ledger.add_instrument(Instrument("FUT-FEB", AssetType.FUTURE, InstrumentClass.EQUITY_FUTURES,
                                     25, new_expiry))
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    ledger.apply_fill(fill("FUT-JAN", "BUY", 1, 100, t0, "open-jan"))
    ledger.mark({"FUT-JAN": mark_input(105, margin_inr=10_000)}, at=t0 + timedelta(minutes=1))
    ledger.apply_fill(fill("FUT-JAN", "SELL", 1, 110, t0 + timedelta(minutes=2), "close-jan"))
    ledger.apply_fill(fill("FUT-FEB", "BUY", 1, 120, t0 + timedelta(minutes=2), "open-feb"))
    rolled = ledger.mark({"FUT-FEB": mark_input(121, margin_inr=10_000)}, at=t0 + timedelta(minutes=3))
    assert rolled["positions"]["default:FUT-JAN"] == 0
    assert rolled["positions"]["default:FUT-FEB"] == 1
    assert rolled["equity_inr"] == pytest.approx(
        100_000 + (110 - 100) * 25 + (121 - 120) * 25 - rolled["transaction_costs_inr"])


def test_missing_or_stale_fill_provenance_fails_closed():
    ledger = ShadowLedger(10_000)
    ledger.add_instrument(Instrument("ABC", AssetType.EQUITY, InstrumentClass.EQUITY_INTRADAY))
    t0 = BASE
    with pytest.raises(ValueError, match="source and version provenance"):
        ledger.apply_fill(Fill("ABC", "BUY", 1, 10, t0, "missing"))
    stale = evidence(t0 - timedelta(minutes=2), source="fills")
    with pytest.raises(ValueError, match="unavailable or temporally inconsistent"):
        ledger.apply_fill(Fill("ABC", "BUY", 1, 10, t0, "stale", provenance=stale))
    assert ledger.cash_inr == 10_000
    assert not ledger.events


def test_option_quote_without_its_own_source_provenance_is_rejected():
    ledger = ShadowLedger(10_000)
    ledger.add_instrument(Instrument("OPT", AssetType.OPTION, InstrumentClass.EQUITY_OPTIONS,
                                     1, datetime(2026, 3, 1, tzinfo=UTC), "cash",
                                     "call", 10, "ABC"))
    with pytest.raises(ValueError, match="Quote requires source and version provenance"):
        ledger.apply_fill(Fill("OPT", "BUY", 1, 10, BASE, "b",
                               quote=Quote(9, 10, BASE), provenance=evidence(BASE, source="fills")))


def test_audit_export_verifies_provenance_and_detects_tampering(tmp_path):
    ledger = ShadowLedger(10_000)
    ledger.add_instrument(Instrument("ABC", AssetType.EQUITY, InstrumentClass.EQUITY_INTRADAY))
    ledger.apply_fill(fill("ABC", "BUY", 1, 10, BASE, "b"))
    ledger.mark({"ABC": mark_input(11)}, at=BASE + timedelta(minutes=1))
    path = tmp_path / "ledger.json"
    digest = ledger.export_audit(path)
    verified = ShadowLedger.verify_audit(path)
    assert verified["valid"] is True
    assert verified["sha256"] == digest
    assert verified["event_count"] == 2

    artifact = json.loads(path.read_text())
    artifact["payload"]["cash_inr"] += 1
    path.write_text(json.dumps(artifact))
    with pytest.raises(ValueError, match="checksum mismatch"):
        ShadowLedger.verify_audit(path)


def test_derivative_mark_requires_price_greeks_and_margin_provenance():
    ledger = ShadowLedger(10_000)
    expiry = datetime(2026, 3, 1, tzinfo=UTC)
    ledger.add_instrument(Instrument("FUT", AssetType.FUTURE, InstrumentClass.EQUITY_FUTURES,
                                     1, expiry))
    ledger.apply_fill(fill("FUT", "BUY", 1, 10, BASE, "b"))
    with pytest.raises(ValueError, match="Mark requires source and version provenance"):
        ledger.mark({"FUT": Mark(11, margin_inr=100,
                                 margin_provenance=evidence(BASE, source="margin"))},
                    at=BASE + timedelta(minutes=1))
