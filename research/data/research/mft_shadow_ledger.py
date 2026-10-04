"""Fail-closed, research-only shadow accounting for dated MFT instruments.

This is an accounting fixture, not an order simulator, broker interface, or
margin model. Equity cash/action accounting is explicit. Futures require dated
contracts and supplied margin evidence; options require executable quotes,
Greeks, supplied margin, and explicit cash settlement. Unsupported physical
option exercise and implicit continuous-futures rolls are rejected.

Every accounting input requires caller-supplied source/version/hash and
observation/availability timestamps. Audit exports are atomically written,
hash-chained JSON snapshots; their checksum detects corruption but is not a
signature or proof that a source actually supplied the claimed values. Option
cash settlement is derived from a provenance-bound underlying settlement
price and the option right and strike in the registered contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Mapping

from data.research.india_costs import InstrumentClass, costs_for_fills


class AssetType(str, Enum):
    EQUITY = "equity"
    FUTURE = "future"
    OPTION = "option"


def _finite(value: float, label: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be numeric")
    value = float(value)
    if not math.isfinite(value) or (minimum is not None and value < minimum):
        raise ValueError(f"Invalid {label}")
    return value


def _utc(value: datetime, label: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


@dataclass(frozen=True)
class Provenance:
    source: str
    version: str
    sha256: str
    observed_at: datetime
    available_at: datetime


def _provenance(value: Provenance | None, at: datetime, label: str,
                max_age_seconds: float | None = None) -> dict:
    if (value is None or not isinstance(value.source, str) or not value.source.strip()
            or not isinstance(value.version, str) or not value.version.strip()):
        raise ValueError(f"{label} requires source and version provenance")
    if not isinstance(value.sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value.sha256):
        raise ValueError(f"{label} requires a SHA-256 source hash")
    observed, available = _utc(value.observed_at, f"{label} observation time"), _utc(
        value.available_at, f"{label} availability time")
    when = _utc(at, f"{label} event time")
    if (observed > available or available > when
            or (max_age_seconds is not None and (when - observed).total_seconds() > max_age_seconds)):
        raise ValueError(f"{label} evidence is unavailable or temporally inconsistent")
    return {"source": value.source, "version": value.version,
            "sha256": value.sha256.lower(), "observed_at": observed.isoformat(),
            "available_at": available.isoformat()}


@dataclass(frozen=True)
class Instrument:
    symbol: str
    asset_type: AssetType
    cost_class: InstrumentClass
    multiplier: float = 1.0
    expiry: datetime | None = None
    settlement: str | None = None  # options: cash or physical
    option_right: str | None = None  # options: call or put
    strike: float | None = None
    underlying: str | None = None

    def __post_init__(self) -> None:
        if not self.symbol or self.multiplier <= 0 or not math.isfinite(self.multiplier):
            raise ValueError("Instrument needs an identity and positive finite multiplier")
        if self.asset_type is AssetType.EQUITY:
            if self.multiplier != 1.0 or self.expiry is not None:
                raise ValueError("Equities use unit multiplier and have no expiry")
            if self.cost_class not in (InstrumentClass.EQUITY_DELIVERY,
                                       InstrumentClass.EQUITY_INTRADAY,
                                       InstrumentClass.EQUITY_ETF_DELIVERY):
                raise ValueError("Equity instrument has an incompatible cost class")
        elif self.asset_type is AssetType.FUTURE:
            if self.expiry is None:
                raise ValueError("Futures must be dated contracts; continuous symbols are unsupported")
            _utc(self.expiry, "expiry")
            if self.cost_class not in (InstrumentClass.EQUITY_FUTURES,
                                       InstrumentClass.COMMODITY_FUTURES,
                                       InstrumentClass.CURRENCY_FUTURES):
                raise ValueError("Future has an incompatible cost class")
        elif self.asset_type is AssetType.OPTION:
            if self.expiry is None:
                raise ValueError("Options must have an expiry")
            _utc(self.expiry, "expiry")
            if self.settlement != "cash":
                raise ValueError("Physical option exercise is unsupported; cash settlement must be explicit")
            if self.cost_class not in (InstrumentClass.EQUITY_OPTIONS,
                                       InstrumentClass.COMMODITY_OPTIONS,
                                       InstrumentClass.CURRENCY_OPTIONS):
                raise ValueError("Option has an incompatible cost class")
            if self.option_right not in ("call", "put") or not self.underlying:
                raise ValueError("Options require call/put right and underlying")
            if self.strike is None or _finite(self.strike, "option strike", minimum=0) <= 0:
                raise ValueError("Options require a positive strike")
        else:
            raise ValueError("Unsupported asset type")


@dataclass(frozen=True)
class Quote:
    bid: float
    ask: float
    observed_at: datetime
    provenance: Provenance | None = None

    def validate(self, asof: datetime, max_age_seconds: float) -> None:
        bid, ask = _finite(self.bid, "bid", minimum=0), _finite(self.ask, "ask", minimum=0)
        observed, now = _utc(self.observed_at, "quote time"), _utc(asof, "asof")
        if ask < bid or ask <= 0 or observed > now or (now - observed).total_seconds() > max_age_seconds:
            raise ValueError("Crossed, stale, future-dated, or unusable quote")
        evidence = _provenance(self.provenance, now, "Quote", max_age_seconds)
        if datetime.fromisoformat(evidence["observed_at"]) != observed:
            raise ValueError("Quote time must match the provenance observation time")


@dataclass(frozen=True)
class Fill:
    instrument: str
    side: str
    quantity: float
    price: float
    at: datetime
    order_id: str
    combo_id: str | None = None
    quote: Quote | None = None
    slippage_bps: float = 0.0
    sleeve: str = "default"
    provenance: Provenance | None = None


@dataclass(frozen=True)
class Mark:
    price: float
    quote: Quote | None = None
    greeks: Mapping[str, float] | None = None
    margin_inr: float | None = None
    provenance: Provenance | None = None
    greeks_provenance: Provenance | None = None
    margin_provenance: Provenance | None = None


@dataclass
class Position:
    quantity: float = 0.0
    future_basis: float | None = None


@dataclass
class ShadowLedger:
    """Single-currency INR shadow ledger; mutating methods validate before posting."""

    starting_cash_inr: float
    max_quote_age_seconds: float = 60.0
    instruments: dict[str, Instrument] = field(default_factory=dict)
    positions: dict[tuple[str, str], Position] = field(default_factory=dict)
    cash_inr: float = field(init=False)
    cumulative_costs_inr: float = 0.0
    costs_by_sleeve: dict[str, float] = field(default_factory=dict)
    cash_flow_by_sleeve: dict[str, float] = field(default_factory=dict)
    _cost_rows: dict[InstrumentClass, list[tuple[str, str, float]]] = field(default_factory=dict)
    _statutory_costs: dict[InstrumentClass, float] = field(default_factory=dict)
    _order_identity: dict[str, tuple[str, InstrumentClass, str, str]] = field(default_factory=dict)
    margin_inr: float = 0.0
    greeks: dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in ("delta", "gamma", "vega", "theta")})
    combos: dict[str, dict[str, float]] = field(default_factory=dict)
    combo_filled_legs: dict[str, dict[str, float]] = field(default_factory=dict)
    combo_sleeves: dict[str, str] = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    last_mark_at: datetime | None = None
    last_event_at: datetime | None = None

    def __post_init__(self) -> None:
        self.starting_cash_inr = _finite(self.starting_cash_inr, "starting cash", minimum=0)
        if self.starting_cash_inr <= 0:
            raise ValueError("Starting cash must be positive")
        self.max_quote_age_seconds = _finite(self.max_quote_age_seconds, "maximum quote age", minimum=0)
        if self.max_quote_age_seconds <= 0:
            raise ValueError("Maximum quote age must be positive")
        self.cash_inr = self.starting_cash_inr

    def add_instrument(self, instrument: Instrument) -> None:
        if instrument.symbol in self.instruments:
            raise ValueError("Instrument already registered")
        self.instruments[instrument.symbol] = instrument

    @staticmethod
    def _position_key(sleeve: str, symbol: str) -> tuple[str, str]:
        if not sleeve or not symbol:
            raise ValueError("Sleeve and instrument identities are required")
        return sleeve, symbol

    def declare_combo(self, combo_id: str, legs: Mapping[str, float]) -> None:
        expected = {name: _finite(qty, "declared combo quantity") for name, qty in legs.items()}
        if (not combo_id or combo_id in self.combos or not expected
                or not set(expected) <= self.instruments.keys()
                or any(qty == 0 for qty in expected.values())):
            raise ValueError("Combo needs a new id and non-zero signed quantities for registered legs")
        self.combos[combo_id] = expected
        self.combo_filled_legs[combo_id] = {name: 0.0 for name in expected}

    def _combo_status(self, combo_id: str) -> str:
        expected, filled = self.combos[combo_id], self.combo_filled_legs[combo_id]
        return ("COMPLETE" if all(math.isclose(filled[name], qty, rel_tol=0, abs_tol=1e-9)
                                   for name, qty in expected.items()) else "PARTIAL")

    def apply_fill(self, fill: Fill) -> dict:
        if fill.instrument not in self.instruments or not fill.order_id:
            raise ValueError("Fill instrument/order is not registered")
        if not fill.sleeve:
            raise ValueError("Fill must identify its portfolio sleeve")
        if fill.side not in {"BUY", "SELL"}:
            raise ValueError("Fill side must be BUY or SELL")
        qty = _finite(fill.quantity, "fill quantity", minimum=0)
        price = _finite(fill.price, "fill price", minimum=0)
        slip = _finite(fill.slippage_bps, "slippage bps", minimum=0)
        at = _utc(fill.at, "fill time")
        if qty <= 0 or price <= 0 or (self.last_event_at and at < self.last_event_at):
            raise ValueError("Fill needs positive size/price and cannot precede a prior ledger event")
        provenance = _provenance(fill.provenance, at, "Fill", self.max_quote_age_seconds)
        if self.last_mark_at and at <= self.last_mark_at:
            raise ValueError("Fill must follow the latest mark")
        instrument = self.instruments[fill.instrument]
        order_identity = (fill.instrument, instrument.cost_class, fill.side, fill.sleeve)
        if fill.order_id in self._order_identity and self._order_identity[fill.order_id] != order_identity:
            raise ValueError("An order id cannot span instruments, cost classes, or sides")
        if instrument.asset_type is AssetType.OPTION:
            if fill.quote is None:
                raise ValueError("Options fills require executable quote evidence")
            fill.quote.validate(at, self.max_quote_age_seconds)
            # Model an immediately marketable fill; resting-limit queue position is unknown.
            if (fill.side == "BUY" and price < fill.quote.ask) or (fill.side == "SELL" and price > fill.quote.bid):
                raise ValueError("Option fill is better than the displayed executable side")
        if fill.combo_id:
            if fill.combo_id not in self.combos or fill.instrument not in self.combos[fill.combo_id]:
                raise ValueError("Fill does not belong to a declared multi-leg group")
            expected = self.combos[fill.combo_id][fill.instrument]
            filled = self.combo_filled_legs[fill.combo_id][fill.instrument]
            signed_requested = qty if fill.side == "BUY" else -qty
            if fill.combo_id in self.combo_sleeves and self.combo_sleeves[fill.combo_id] != fill.sleeve:
                raise ValueError("A declared combo cannot span portfolio sleeves")
            if signed_requested * expected <= 0 or abs(filled + signed_requested) > abs(expected) + 1e-9:
                raise ValueError("Combo leg fill has the wrong side or exceeds its declared quantity")
        signed = qty if fill.side == "BUY" else -qty
        position_key = self._position_key(fill.sleeve, fill.instrument)
        old = self.positions.get(position_key, Position())
        old_q = old.quantity
        notional = qty * price * instrument.multiplier
        _finite(notional, "fill notional", minimum=0)
        cost_class = instrument.cost_class
        candidate_rows = [*self._cost_rows.get(cost_class, []), (fill.order_id, fill.side, notional)]
        current_statutory = costs_for_fills(candidate_rows, cost_class)["total"]
        statutory_delta = current_statutory - self._statutory_costs.get(cost_class, 0.0)
        cost = statutory_delta + notional * slip / 10_000
        _finite(cost, "fill costs", minimum=0)
        new_q = old_q + signed
        basis = old.future_basis
        if instrument.asset_type is AssetType.FUTURE:
            closed_qty = min(abs(old_q), qty) if old_q * signed < 0 else 0.0
            cash_delta = (closed_qty * (1.0 if old_q > 0 else -1.0)
                          * (price - (basis if basis is not None else price)) * instrument.multiplier)
            if old_q == 0 or old_q * signed > 0:
                basis = ((abs(old_q) * (basis or price) + qty * price) / abs(new_q))
            elif new_q == 0:
                basis = None
            elif old_q * new_q < 0:
                basis = price
        if instrument.asset_type in (AssetType.EQUITY, AssetType.OPTION):
            cash_delta = -signed * price * instrument.multiplier
        _finite(cash_delta, "fill cash flow")
        next_cash = _finite(self.cash_inr + cash_delta - cost, "post-fill cash")
        next_costs = _finite(self.cumulative_costs_inr + cost, "cumulative costs", minimum=0)
        _finite(new_q, "post-fill position")
        if basis is not None:
            _finite(basis, "futures basis", minimum=0)

        # Commit only after every input and derived accounting value is valid.
        self.cash_inr = next_cash
        self.cumulative_costs_inr = next_costs
        self.costs_by_sleeve[fill.sleeve] = self.costs_by_sleeve.get(fill.sleeve, 0.0) + cost
        self.cash_flow_by_sleeve[fill.sleeve] = self.cash_flow_by_sleeve.get(fill.sleeve, 0.0) + cash_delta - cost
        self._cost_rows[cost_class] = candidate_rows
        self._statutory_costs[cost_class] = current_statutory
        self._order_identity[fill.order_id] = order_identity
        old.quantity, old.future_basis = new_q, basis
        self.positions[position_key] = old
        if fill.combo_id:
            self.combo_filled_legs[fill.combo_id][fill.instrument] += signed
            self.combo_sleeves[fill.combo_id] = fill.sleeve
        event = {"type": "fill", "instrument": fill.instrument, "side": fill.side,
                 "quantity": qty, "price": price, "at": at.isoformat(), "order_id": fill.order_id,
                 "combo_id": fill.combo_id, "sleeve": fill.sleeve,
                 "cost_inr": cost, "cash_delta_inr": cash_delta,
                 "provenance": provenance,
                 "quote_provenance": (_provenance(fill.quote.provenance, at, "Quote",
                                                    self.max_quote_age_seconds)
                                      if fill.quote is not None else None)}
        self.events.append(event)
        self.last_event_at = at
        return event

    def apply_equity_action(self, symbol: str, *, kind: str, value: float,
                            at: datetime, provenance: Provenance) -> None:
        if symbol not in self.instruments or self.instruments[symbol].asset_type is not AssetType.EQUITY:
            raise ValueError("Corporate action requires a registered equity")
        value = _finite(value, "action value", minimum=0)
        when = _utc(at, "action time")
        source = _provenance(provenance, when, "Corporate action")
        if self.last_event_at and when < self.last_event_at:
            raise ValueError("Action cannot precede a prior ledger event")
        positions = [p for (sleeve, name), p in self.positions.items() if name == symbol]
        if kind == "split":
            if value <= 0:
                raise ValueError("Split ratio must be positive")
            quantities = [_finite(pos.quantity * value, "post-split position") for pos in positions]
            for pos, quantity in zip(positions, quantities):
                pos.quantity = quantity
        elif kind == "dividend":
            sleeve_cash = {}
            for (sleeve, name), pos in self.positions.items():
                if name == symbol:
                    sleeve_cash[sleeve] = sleeve_cash.get(sleeve, 0.0) + pos.quantity * value
            cash_delta = sum(sleeve_cash.values())
            next_cash = _finite(self.cash_inr + cash_delta, "post-dividend cash")
            next_flows = {sleeve: _finite(self.cash_flow_by_sleeve.get(sleeve, 0.0) + flow,
                                          "post-dividend sleeve cash flow")
                          for sleeve, flow in sleeve_cash.items()}
            self.cash_inr = next_cash
            for sleeve, flow in sleeve_cash.items():
                self.cash_flow_by_sleeve[sleeve] = next_flows[sleeve]
        else:
            raise ValueError("Only explicit equity split and cash dividend events are supported")
        self.events.append({"type": kind, "instrument": symbol, "value": value,
                            "at": when.isoformat(), "provenance": source})
        self.last_event_at = when

    def settle_cash_option(self, symbol: str, *, underlying_settlement_price: float, at: datetime,
                           settlement_cost_inr: float, provenance: Provenance) -> None:
        instrument = self.instruments.get(symbol)
        if instrument is None or instrument.asset_type is not AssetType.OPTION:
            raise ValueError("Settlement requires a registered option")
        if instrument.settlement != "cash":
            raise ValueError("Physical option exercise is unsupported")
        when = _utc(at, "settlement time")
        source = _provenance(provenance, when, "Option settlement")
        if instrument.expiry is None or when < _utc(instrument.expiry, "expiry"):
            raise ValueError("Cannot settle an option before expiry")
        if self.last_event_at and when < self.last_event_at:
            raise ValueError("Settlement cannot precede a prior ledger event")
        underlying_price = _finite(underlying_settlement_price,
                                   "underlying settlement price", minimum=0)
        _provenance(provenance, when, "Option settlement", 24 * 60 * 60)
        cost = _finite(settlement_cost_inr, "settlement cost", minimum=0)
        open_positions = [(key, p) for key, p in self.positions.items() if key[1] == symbol and p.quantity != 0]
        if not open_positions:
            raise ValueError("No option position to settle")
        intrinsic = (max(underlying_price - instrument.strike, 0.0)
                     if instrument.option_right == "call"
                     else max(instrument.strike - underlying_price, 0.0))
        sleeve_cash = {key[0]: pos.quantity * intrinsic * instrument.multiplier
                       for key, pos in open_positions}
        cash_delta = sum(sleeve_cash.values())
        _finite(cash_delta, "option settlement cash flow")
        next_cash = _finite(self.cash_inr + cash_delta - cost, "post-settlement cash")
        next_costs = _finite(self.cumulative_costs_inr + cost, "cumulative costs", minimum=0)
        self.cash_inr = next_cash
        self.cumulative_costs_inr = next_costs
        total_abs_quantity = sum(abs(pos.quantity) for _, pos in open_positions)
        pending_costs = {}
        pending_flows = {}
        for (sleeve, _), pos in open_positions:
            sleeve_cost = cost * abs(pos.quantity) / total_abs_quantity
            pending_costs[sleeve] = _finite(self.costs_by_sleeve.get(sleeve, 0.0) + sleeve_cost,
                                            "settlement costs by sleeve", minimum=0)
            pending_flows[sleeve] = _finite(self.cash_flow_by_sleeve.get(sleeve, 0.0)
                                            + sleeve_cash[sleeve] - sleeve_cost,
                                            "settlement cash flow by sleeve")
        self.costs_by_sleeve.update(pending_costs)
        self.cash_flow_by_sleeve.update(pending_flows)
        for _, pos in open_positions:
            pos.quantity = 0.0
        self.events.append({"type": "cash_option_settlement", "instrument": symbol,
                            "underlying_settlement_price": underlying_price,
                            "intrinsic_value": intrinsic, "cash_delta_inr": cash_delta,
                            "cost_inr": cost, "at": when.isoformat(), "provenance": source})
        self.last_event_at = when

    def mark(self, marks: Mapping[str, Mark], *, at: datetime) -> dict:
        when = _utc(at, "mark time")
        if self.last_mark_at and when <= self.last_mark_at:
            raise ValueError("Marks must be strictly chronological")
        if self.last_event_at and when <= self.last_event_at:
            raise ValueError("Mark must follow all prior ledger events")
        open_symbols = {symbol for (_, symbol), pos in self.positions.items() if pos.quantity != 0}
        if set(marks) != open_symbols:
            raise ValueError("Every and only open position must have a current mark")
        clean: dict[str, Mark] = {}
        new_margin = 0.0
        new_greeks = {k: 0.0 for k in ("delta", "gamma", "vega", "theta")}
        for symbol in sorted(open_symbols):
            inst, mark = self.instruments[symbol], marks[symbol]
            if inst.asset_type is AssetType.FUTURE and inst.expiry is not None and when >= _utc(inst.expiry, "expiry"):
                raise ValueError("Expired future must be explicitly closed or settled before marking")
            if inst.asset_type is AssetType.OPTION and inst.expiry is not None and when >= _utc(inst.expiry, "expiry"):
                raise ValueError("Expired option must be explicitly cash-settled before marking")
            price = _finite(mark.price, "mark price", minimum=0)
            price_provenance = _provenance(mark.provenance, when, "Mark", 24 * 60 * 60)
            if price <= 0 and inst.asset_type is not AssetType.OPTION:
                raise ValueError("Equity/futures marks must be positive")
            if inst.asset_type in (AssetType.OPTION, AssetType.FUTURE):
                if mark.margin_inr is None:
                    raise ValueError("Derivative mark requires externally sourced margin evidence")
                margin_provenance = _provenance(mark.margin_provenance, when, "Margin",
                                                24 * 60 * 60)
                margin = _finite(mark.margin_inr, "margin", minimum=0)
                if inst.asset_type is AssetType.FUTURE and margin <= 0:
                    raise ValueError("Open futures require positive supplied margin")
                new_margin += margin
            if inst.asset_type is AssetType.OPTION:
                if mark.quote is None or mark.greeks is None:
                    raise ValueError("Options marks require executable quote and Greeks evidence")
                mark.quote.validate(when, self.max_quote_age_seconds)
                greeks_provenance = _provenance(mark.greeks_provenance, when, "Greeks",
                                                self.max_quote_age_seconds)
                if price < mark.quote.bid - 1e-9 or price > mark.quote.ask + 1e-9:
                    raise ValueError("Option mark must be supported by its displayed quote")
                if set(mark.greeks) != set(new_greeks):
                    raise ValueError("Option Greeks must include delta, gamma, vega, and theta")
                for key, raw in mark.greeks.items():
                    new_greeks[key] += _finite(raw, f"{key} per-contract Greek") * sum(
                        p.quantity for (_, name), p in self.positions.items() if name == symbol) * inst.multiplier
            clean[symbol] = Mark(price, mark.quote, mark.greeks, mark.margin_inr,
                                 mark.provenance, mark.greeks_provenance, mark.margin_provenance)

        # Future variation cash settlement is posted only after all inputs validate.
        variation = 0.0
        sleeve_variation: dict[str, float] = {}
        for (sleeve, symbol), pos in sorted(self.positions.items()):
            inst = self.instruments[symbol]
            if symbol not in open_symbols:
                continue
            if inst.asset_type is AssetType.FUTURE:
                basis = pos.future_basis
                if basis is None:
                    raise ValueError("Future position has no settlement basis")
                pnl = pos.quantity * inst.multiplier * (clean[symbol].price - basis)
                variation += pnl
                sleeve_variation[sleeve] = sleeve_variation.get(sleeve, 0.0) + pnl
        next_cash = _finite(self.cash_inr + variation, "post-mark cash")
        next_flows = dict(self.cash_flow_by_sleeve)
        for sleeve, pnl in sleeve_variation.items():
            next_flows[sleeve] = _finite(next_flows.get(sleeve, 0.0) + pnl,
                                         "variation cash flow by sleeve")
        sleeve_market_values: dict[str, float] = {}
        for (sleeve, symbol), pos in self.positions.items():
            if symbol in open_symbols and self.instruments[symbol].asset_type in (AssetType.EQUITY, AssetType.OPTION):
                sleeve_market_values[sleeve] = sleeve_market_values.get(sleeve, 0.0) + (
                    pos.quantity * clean[symbol].price * self.instruments[symbol].multiplier)
        market_value = _finite(sum(sleeve_market_values.values()), "portfolio market value")
        equity = _finite(next_cash + market_value, "portfolio equity")
        new_margin = _finite(new_margin, "portfolio margin", minimum=0)
        for greek_name, greek_value in new_greeks.items():
            new_greeks[greek_name] = _finite(greek_value, f"portfolio {greek_name}")
        headroom = _finite(equity - new_margin, "margin headroom")
        for sleeve, value in sleeve_market_values.items():
            _finite(value, f"{sleeve} market value")
        reconstructed_cash = _finite(self.starting_cash_inr + sum(next_flows.values()),
                                     "reconstructed sleeve cash")
        if not math.isclose(next_cash, reconstructed_cash, rel_tol=1e-10, abs_tol=1e-6):
            raise ValueError("Aggregate cash does not reconcile to sleeve cash flows")
        sleeve_equity_change = {sleeve: next_flows.get(sleeve, 0.0)
                                + sleeve_market_values.get(sleeve, 0.0)
                                for sleeve in set(next_flows) | set(sleeve_market_values)}
        if not math.isclose(sum(sleeve_equity_change.values()), equity - self.starting_cash_inr,
                            rel_tol=1e-10, abs_tol=1e-6):
            raise ValueError("Sleeve equity contributions do not reconcile to aggregate equity")
        result = {"at": when.isoformat(), "cash_inr": next_cash, "market_value_inr": market_value,
                  "equity_inr": equity, "variation_margin_inr": variation,
                  "transaction_costs_inr": self.cumulative_costs_inr, "margin_inr": new_margin,
                  "margin_headroom_inr": headroom, "margin_feasible": headroom >= 0,
                  "greeks": dict(new_greeks), "sleeve_market_values_inr": sleeve_market_values,
                  "sleeve_variation_margin_inr": sleeve_variation,
                  "sleeve_costs_inr": dict(self.costs_by_sleeve),
                  "sleeve_cash_flows_inr": dict(next_flows),
                  "sleeve_equity_change_inr": sleeve_equity_change,
                  "positions": {f"{sleeve}:{symbol}": p.quantity
                                                               for (sleeve, symbol), p in self.positions.items()},
                  "combo_status": {c: self._combo_status(c) for c in self.combos},
                  "execution_complete": all(self._combo_status(c) == "COMPLETE" for c in self.combos),
                  "orders_emitted": 0}
        self.cash_inr = next_cash
        self.cash_flow_by_sleeve = next_flows
        for (sleeve, symbol), pos in self.positions.items():
            if symbol in open_symbols and self.instruments[symbol].asset_type is AssetType.FUTURE:
                pos.future_basis = clean[symbol].price
        self.margin_inr, self.greeks = new_margin, new_greeks
        self.last_mark_at = when
        self.events.append({"type": "mark", **result,
                            "inputs": {symbol: {
                                "price": _provenance(marks[symbol].provenance, when, "Mark",
                                                     24 * 60 * 60),
                                "quote": (_provenance(marks[symbol].quote.provenance, when, "Quote",
                                                      self.max_quote_age_seconds)
                                          if marks[symbol].quote else None),
                                "greeks": (_provenance(marks[symbol].greeks_provenance, when, "Greeks",
                                                       self.max_quote_age_seconds)
                                           if marks[symbol].greeks is not None else None),
                                "margin": (_provenance(marks[symbol].margin_provenance, when, "Margin",
                                                       24 * 60 * 60)
                                           if marks[symbol].margin_inr is not None else None),
                            } for symbol in sorted(open_symbols)}})
        self.last_event_at = when
        return result

    def mark_with_status(self, marks: Mapping[str, Mark], *, at: datetime) -> dict:
        """Return an explicit diagnostic result instead of advancing on bad marks."""
        try:
            return {"status": "OK", "result": self.mark(marks, at=at), "reason": None}
        except (TypeError, ValueError, KeyError) as exc:
            return {"status": "DIAGNOSTIC", "result": None,
                    "reason": f"{type(exc).__name__}: {exc}"}

    def export_audit(self, path: str | Path) -> str:
        """Atomically write a checksum-protected snapshot; return its SHA-256.

        The digest is an integrity check, not a signature. Persist its returned
        value in an independently controlled manifest for tamper evidence.
        """
        rows, previous = [], "0" * 64
        for event in self.events:
            row = dict(event)
            row["previous_event_sha256"] = previous
            row["event_sha256"] = hashlib.sha256(_canonical(row)).hexdigest()
            previous = row["event_sha256"]
            rows.append(row)
        payload = {
            "schema_version": 1,
            "currency": "INR",
            "starting_cash_inr": self.starting_cash_inr,
            "cash_inr": self.cash_inr,
            "cumulative_costs_inr": self.cumulative_costs_inr,
            "margin_inr": self.margin_inr,
            "greeks": self.greeks,
            "positions": {f"{sleeve}:{symbol}": {
                "quantity": position.quantity, "future_basis": position.future_basis}
                for (sleeve, symbol), position in sorted(self.positions.items())},
            "instruments": {symbol: {
                "asset_type": instrument.asset_type.value,
                "cost_class": instrument.cost_class.value,
                "multiplier": instrument.multiplier,
                "expiry": instrument.expiry.isoformat() if instrument.expiry else None,
                "settlement": instrument.settlement,
                "option_right": instrument.option_right,
                "strike": instrument.strike,
                "underlying": instrument.underlying,
            } for symbol, instrument in sorted(self.instruments.items())},
            "last_event_at": self.last_event_at.isoformat() if self.last_event_at else None,
            "events": rows,
        }
        artifact = {"payload": payload, "sha256": hashlib.sha256(_canonical(payload)).hexdigest()}
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile("wb", dir=target.parent, prefix=f".{target.name}.",
                                             delete=False) as stream:
                temp_path = Path(stream.name)
                stream.write(_canonical(artifact) + b"\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_path, target)
            temp_path = None
            directory_fd = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        return artifact["sha256"]

    @staticmethod
    def verify_audit(path: str | Path) -> dict:
        """Verify snapshot checksum, event hash chain, and required provenance."""
        try:
            artifact = json.loads(Path(path).read_text(encoding="utf-8"))
            payload = artifact["payload"]
            digest = artifact["sha256"]
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError("Unreadable or malformed audit snapshot") from exc
        if not isinstance(payload, dict):
            raise ValueError("Audit snapshot payload must be an object")
        actual = hashlib.sha256(_canonical(payload)).hexdigest()
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) or digest != actual:
            raise ValueError("Audit snapshot checksum mismatch")
        if payload.get("schema_version") != 1 or payload.get("currency") != "INR":
            raise ValueError("Unsupported audit snapshot schema")

        def evidence_ok(value: object, at: str, label: str) -> None:
            if not isinstance(value, dict) or not all(value.get(k) for k in ("source", "version")):
                raise ValueError(f"Missing {label} provenance")
            if not re.fullmatch(r"[0-9a-f]{64}", str(value.get("sha256", ""))):
                raise ValueError(f"Invalid {label} source hash")
            try:
                observed = _utc(datetime.fromisoformat(value["observed_at"]), f"{label} observed_at")
                available = _utc(datetime.fromisoformat(value["available_at"]), f"{label} available_at")
                event_at = _utc(datetime.fromisoformat(at), f"{label} event time")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid {label} provenance timestamps") from exc
            if observed > available or available > event_at:
                raise ValueError(f"Temporally invalid {label} provenance")

        previous = "0" * 64
        previous_at = None
        events = payload.get("events")
        if not isinstance(events, list):
            raise ValueError("Audit events must be a list")
        for event in events:
            if not isinstance(event, dict):
                raise ValueError("Invalid audit event")
            claimed = event.get("event_sha256")
            event_body = {k: v for k, v in event.items()
                          if k not in {"event_sha256", "previous_event_sha256"}}
            if event.get("previous_event_sha256") != previous or hashlib.sha256(
                    _canonical({**event_body, "previous_event_sha256": previous})).hexdigest() != claimed:
                raise ValueError("Audit event hash-chain mismatch")
            kind, at = event.get("type"), event.get("at")
            try:
                event_time = _utc(datetime.fromisoformat(at), "audit event time")
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid audit event timestamp") from exc
            if previous_at is not None and event_time < previous_at:
                raise ValueError("Audit events are not chronological")
            previous_at = event_time
            if kind in {"fill", "split", "dividend", "cash_option_settlement"}:
                evidence_ok(event.get("provenance"), at, kind)
            if kind == "fill":
                instrument = payload.get("instruments", {}).get(event.get("instrument"), {})
                if not instrument:
                    raise ValueError("Fill references an unregistered instrument")
                if instrument.get("asset_type") == AssetType.OPTION.value:
                    evidence_ok(event.get("quote_provenance"), at, "fill quote")
            if kind == "mark":
                inputs = event.get("inputs")
                if not isinstance(inputs, dict) or not inputs:
                    raise ValueError("Mark event has no input provenance")
                for symbol, row in inputs.items():
                    instrument = payload.get("instruments", {}).get(symbol, {})
                    if not instrument:
                        raise ValueError("Mark references an unregistered instrument")
                    evidence_ok(row.get("price"), at, f"{symbol} price")
                    if row.get("quote") is not None:
                        evidence_ok(row["quote"], at, f"{symbol} quote")
                    if row.get("greeks") is not None:
                        evidence_ok(row["greeks"], at, f"{symbol} Greeks")
                    if row.get("margin") is not None:
                        evidence_ok(row["margin"], at, f"{symbol} margin")
                    asset_type = instrument.get("asset_type")
                    if asset_type == AssetType.OPTION.value and not all(
                            row.get(key) is not None for key in ("quote", "greeks", "margin")):
                        raise ValueError("Option mark is missing quote, Greeks, or margin provenance")
                    if asset_type == AssetType.FUTURE.value and row.get("margin") is None:
                        raise ValueError("Future mark is missing margin provenance")
            previous = claimed
        if events and payload.get("last_event_at") != events[-1].get("at"):
            raise ValueError("Audit snapshot last-event time does not match its event log")
        if not events and payload.get("last_event_at") is not None:
            raise ValueError("Empty audit event log has a last-event timestamp")
        return {"valid": True, "sha256": digest, "event_count": len(events),
                "last_event_sha256": previous}
