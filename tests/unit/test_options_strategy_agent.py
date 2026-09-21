"""MFT-109: OptionsStrategyAgent._greeks() used to be a stub always
returning zero, so abs(net_delta) > max_delta could never be true and
hedge_orders.json was always empty regardless of real options exposure --
a risk-monitoring agent silently monitoring nothing. These tests pin the
real Black-Scholes implementation."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import pytest

from agents.layer6_strategy.options_strategy_agent import KNOWN_UNDERLYINGS, OptionsStrategyAgent
from agents.shared.utils import write_json
from data.research.black_scholes import call_delta, call_price, gamma, put_delta, put_price, theta_call, vega

SPOT = 24_000.0
STRIKE = 24_000.0
VOL = 0.15
YEARS = 30.0 / 365.0


def _expiry_ms(years_from_now: float) -> str:
    return str(int((time.time() + years_from_now * 365.0 * 86400.0) * 1000))


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))

NIFTY_INDEX_ROW = {
    "exchange": "NSE",
    "instrument_key": "NSE_INDEX|Nifty 50",
    "symbol": "NIFTY",
    "type": "INDEX",
    "lot_size": 1,
    "tick_size": 0.05,
    "expiry": "",
    "strike": 0.0,
    "segment": "NSE_INDEX",
    "isin": "",
}

BANKNIFTY_INDEX_ROW = {**NIFTY_INDEX_ROW, "instrument_key": "NSE_INDEX|Nifty Bank", "symbol": "BANKNIFTY"}


def _nifty_option_row(instrument_key: str, strike: float, option_type: str, years: float) -> dict:
    return {
        "exchange": "NSE",
        "instrument_key": instrument_key,
        "symbol": f"NIFTY {int(strike)} {option_type} 27 OCT 26",
        "type": option_type,
        "lot_size": 75,
        "tick_size": 0.05,
        "expiry": _expiry_ms(years),
        "strike": strike,
        "segment": "NSE_FO",
        "isin": "",
    }


def _write_instruments(rows: list[dict]) -> None:
    write_json("void-systems/research/data/reference_data/instruments.json", {"ts_ns": 0, "instruments": rows})


def _agent(monkeypatch, tmp_path: Path) -> OptionsStrategyAgent:
    os.environ["AGENT_TEST_MODE"] = "true"
    monkeypatch.chdir(tmp_path)
    return OptionsStrategyAgent()


def _nifty_health(spot: float) -> dict:
    return {"instruments": {"NSE_INDEX|Nifty 50": {"ltp": spot, "last_price": spot, "mid": spot}}}


# ---------------------------------------------------------------------------
# _greeks(): the real computation
# ---------------------------------------------------------------------------


def test_a_synthetic_option_position_produces_a_nonzero_delta(monkeypatch, tmp_path: Path) -> None:
    """DoD's own acceptance test, the core of it: a synthetic position with
    a known nonzero delta."""
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS)])
    price = call_price(SPOT, STRIKE, YEARS, VOL)
    positions = {"NSE_FO|1": {"qty": 750, "mark_price": price}}  # 10 lots @ 75

    greeks = agent._greeks(positions, _nifty_health(SPOT))

    expected_delta = 750 * call_delta(SPOT, STRIKE, YEARS, VOL)
    assert greeks["net_delta"] == pytest.approx(expected_delta)
    assert greeks["positions_used"] == 1
    assert greeks["positions_skipped"] == 0


def test_a_large_synthetic_position_triggers_a_hedge_order_end_to_end(monkeypatch, tmp_path: Path) -> None:
    """The full DoD sentence: "...triggering a hedge order" -- runs
    run_once() itself, not just _greeks(), against a recording stand-in for
    self.api so no real network call happens."""
    agent = _agent(monkeypatch, tmp_path)
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)  # run_once()'s own real path, not the stub-agent shortcut
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS)])
    price = call_price(SPOT, STRIKE, YEARS, VOL)
    # 50 lots @ 75 = 3750 units; ATM call delta ~0.55 -> net_delta ~2060,
    # comfortably over the 500 default (config.yaml has no max_delta_limit
    # key today, so the agent's own hardcoded default applies).
    positions = {"NSE_FO|1": {"qty": 3750, "mark_price": price}}

    alerts: list[tuple[str, str]] = []

    class _RecordingAPI:
        async def get_positions(self):
            return positions

        async def get_health(self):
            return _nifty_health(SPOT)

        async def reload_config(self):
            return True

    async def fake_alert(message: str, level: str = "INFO") -> None:
        alerts.append((message, level))

    agent.api = _RecordingAPI()  # type: ignore[assignment]
    agent.alert = fake_alert  # type: ignore[method-assign]

    asyncio.run(agent.run_once())

    hedges = _read_json(tmp_path / "void-systems/intelligence/agents/signals/hedge_orders.json")
    assert len(hedges["orders"]) == 1
    assert hedges["orders"][0]["side"] == "SELL"  # positive net delta -> sell futures to hedge
    assert alerts and "hedge required" in alerts[0][0]


def test_no_hedge_when_delta_stays_under_the_limit(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS)])
    price = call_price(SPOT, STRIKE, YEARS, VOL)
    positions = {"NSE_FO|1": {"qty": 75, "mark_price": price}}  # 1 lot -> tiny delta
    greeks = agent._greeks(positions, _nifty_health(SPOT))
    assert abs(greeks["net_delta"]) < 500


def test_put_position_uses_put_delta_not_call_delta(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|2", STRIKE, "PE", YEARS)])
    price = put_price(SPOT, STRIKE, YEARS, VOL)
    positions = {"NSE_FO|2": {"qty": 750, "mark_price": price}}
    greeks = agent._greeks(positions, _nifty_health(SPOT))
    expected_delta = 750 * put_delta(SPOT, STRIKE, YEARS, VOL)
    assert greeks["net_delta"] == pytest.approx(expected_delta)
    assert greeks["net_delta"] < 0  # a long put has negative delta


def test_banknifty_positions_resolve_via_their_own_index_row_not_nifty(monkeypatch, tmp_path: Path) -> None:
    """The generalisation check: KNOWN_UNDERLYINGS is not special-cased to
    NIFTY alone, and a BANKNIFTY position's spot resolves through the
    BANKNIFTY index row (NSE_INDEX|Nifty Bank) rather than accidentally
    reusing whatever NIFTY's own row would have given."""
    agent = _agent(monkeypatch, tmp_path)
    bn_spot = 50_000.0
    bn_strike = 50_000.0
    bn_row = {
        "exchange": "NSE",
        "instrument_key": "NSE_FO|3",
        "symbol": f"BANKNIFTY {int(bn_strike)} CE 27 OCT 26",
        "type": "CE",
        "lot_size": 15,
        "tick_size": 0.05,
        "expiry": _expiry_ms(YEARS),
        "strike": bn_strike,
        "segment": "NSE_FO",
        "isin": "",
    }
    _write_instruments([NIFTY_INDEX_ROW, BANKNIFTY_INDEX_ROW, bn_row])
    price = call_price(bn_spot, bn_strike, YEARS, VOL)
    positions = {"NSE_FO|3": {"qty": 15, "mark_price": price}}
    health = {
        "instruments": {
            "NSE_INDEX|Nifty 50": {"ltp": 1.0},  # deliberately wrong/unused for this position
            "NSE_INDEX|Nifty Bank": {"ltp": bn_spot},
        }
    }
    greeks = agent._greeks(positions, health)
    expected_delta = 15 * call_delta(bn_spot, bn_strike, YEARS, VOL)
    assert greeks["net_delta"] == pytest.approx(expected_delta)
    assert greeks["positions_used"] == 1


def test_gamma_vega_theta_are_populated_not_left_at_the_old_stub_zero(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS)])
    price = call_price(SPOT, STRIKE, YEARS, VOL)
    positions = {"NSE_FO|1": {"qty": 750, "mark_price": price}}
    greeks = agent._greeks(positions, _nifty_health(SPOT))
    assert greeks["net_gamma"] == pytest.approx(750 * gamma(SPOT, STRIKE, YEARS, VOL))
    assert greeks["net_vega"] == pytest.approx(750 * vega(SPOT, STRIKE, YEARS, VOL))
    assert greeks["net_theta"] == pytest.approx(750 * theta_call(SPOT, STRIKE, YEARS, VOL))
    assert greeks["net_theta"] < 0  # long options decay


def test_multiple_positions_net_correctly(monkeypatch, tmp_path: Path) -> None:
    """A long call and a long put at the same strike -- deltas partially
    offset, gamma/vega add (both positive for a long position)."""
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments(
        [
            NIFTY_INDEX_ROW,
            _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS),
            _nifty_option_row("NSE_FO|2", STRIKE, "PE", YEARS),
        ]
    )
    call_p = call_price(SPOT, STRIKE, YEARS, VOL)
    put_p = put_price(SPOT, STRIKE, YEARS, VOL)
    positions = {
        "NSE_FO|1": {"qty": 750, "mark_price": call_p},
        "NSE_FO|2": {"qty": 750, "mark_price": put_p},
    }
    greeks = agent._greeks(positions, _nifty_health(SPOT))
    expected_delta = 750 * (call_delta(SPOT, STRIKE, YEARS, VOL) + put_delta(SPOT, STRIKE, YEARS, VOL))
    assert greeks["net_delta"] == pytest.approx(expected_delta)
    assert greeks["positions_used"] == 2


def test_an_equity_or_futures_position_is_ignored_not_counted_as_skipped(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    equity_row = {
        "exchange": "NSE",
        "instrument_key": "NSE_EQ|INE009A01021",
        "symbol": "INFY",
        "type": "EQ",
        "lot_size": 1,
        "tick_size": 0.05,
        "expiry": "",
        "strike": 0.0,
        "segment": "NSE_EQ",
        "isin": "INE009A01021",
    }
    _write_instruments([equity_row])
    positions = {"NSE_EQ|INE009A01021": {"qty": 100, "mark_price": 1500.0}}
    greeks = agent._greeks(positions, {})
    assert greeks == {"net_delta": 0.0, "net_gamma": 0.0, "net_vega": 0.0, "net_theta": 0.0, "positions_used": 0, "positions_skipped": 0}


def test_a_position_on_an_unsupported_underlying_is_skipped_and_counted(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    reliance_option = {
        "exchange": "NSE",
        "instrument_key": "NSE_FO|99",
        "symbol": "RELIANCE 2500 CE 27 OCT 26",
        "type": "CE",
        "lot_size": 250,
        "tick_size": 0.05,
        "expiry": _expiry_ms(YEARS),
        "strike": 2500.0,
        "segment": "NSE_FO",
        "isin": "",
    }
    _write_instruments([reliance_option])
    positions = {"NSE_FO|99": {"qty": 250, "mark_price": 50.0}}
    greeks = agent._greeks(positions, {})
    assert greeks["net_delta"] == 0.0
    assert greeks["positions_used"] == 0
    assert greeks["positions_skipped"] == 1


def test_a_position_missing_from_the_instrument_master_is_ignored(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([])
    positions = {"NSE_FO|unknown": {"qty": 750, "mark_price": 100.0}}
    greeks = agent._greeks(positions, {})
    assert greeks["positions_used"] == 0
    assert greeks["positions_skipped"] == 0  # not an option we know about at all -- not a Greeks failure


def test_a_position_with_no_resolvable_spot_price_is_skipped(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS)])
    positions = {"NSE_FO|1": {"qty": 750, "mark_price": 100.0}}
    greeks = agent._greeks(positions, {"instruments": {}})  # health has no NIFTY book at all
    assert greeks["positions_used"] == 0
    assert greeks["positions_skipped"] == 1


def test_a_quote_the_model_cannot_reproduce_is_skipped_not_guessed(monkeypatch, tmp_path: Path) -> None:
    """A mark price above what 500% implied vol could produce -- the model
    genuinely cannot back out a volatility, and must say so rather than
    return a wrong delta."""
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS)])
    impossible_price = call_price(SPOT, STRIKE, YEARS, 5.0) * 2.0
    positions = {"NSE_FO|1": {"qty": 750, "mark_price": impossible_price}}
    greeks = agent._greeks(positions, _nifty_health(SPOT))
    assert greeks["positions_used"] == 0
    assert greeks["positions_skipped"] == 1


def test_zero_quantity_positions_are_ignored(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    _write_instruments([NIFTY_INDEX_ROW, _nifty_option_row("NSE_FO|1", STRIKE, "CE", YEARS)])
    positions = {"NSE_FO|1": {"qty": 0, "mark_price": 100.0}}
    greeks = agent._greeks(positions, _nifty_health(SPOT))
    assert greeks["positions_used"] == 0
    assert greeks["positions_skipped"] == 0


def test_no_positions_returns_an_all_zero_result(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    assert agent._greeks({}, {}) == {
        "net_delta": 0.0,
        "net_gamma": 0.0,
        "net_vega": 0.0,
        "net_theta": 0.0,
        "positions_used": 0,
        "positions_skipped": 0,
    }


def test_non_dict_positions_returns_an_all_zero_result_rather_than_raising(monkeypatch, tmp_path: Path) -> None:
    agent = _agent(monkeypatch, tmp_path)
    assert agent._greeks([], {})["net_delta"] == 0.0
    assert agent._greeks(None, {})["net_delta"] == 0.0


# ---------------------------------------------------------------------------
# _underlying_name(): exact match, not substring -- the BANKNIFTY/NIFTY trap
# ---------------------------------------------------------------------------


def test_underlying_name_recognizes_every_known_underlying() -> None:
    for name in KNOWN_UNDERLYINGS:
        assert OptionsStrategyAgent._underlying_name(f"{name} 24000 CE 27 OCT 26") == name


def test_underlying_name_does_not_let_banknifty_match_as_nifty() -> None:
    """The exact bug an in-string search for "NIFTY" would produce:
    "BANKNIFTY" contains "NIFTY" as a substring."""
    assert OptionsStrategyAgent._underlying_name("BANKNIFTY 50000 PE 27 OCT 26") == "BANKNIFTY"
    assert OptionsStrategyAgent._underlying_name("BANKNIFTY 50000 PE 27 OCT 26") != "NIFTY"


def test_underlying_name_returns_none_for_an_unsupported_underlying() -> None:
    assert OptionsStrategyAgent._underlying_name("RELIANCE 2500 CE 27 OCT 26") is None
    assert OptionsStrategyAgent._underlying_name("") is None


# ---------------------------------------------------------------------------
# _years_to_expiry(): epoch-millisecond strings, not date strings
# ---------------------------------------------------------------------------


def test_years_to_expiry_parses_a_future_epoch_millisecond_string() -> None:
    years = OptionsStrategyAgent._years_to_expiry(_expiry_ms(0.5))
    assert years is not None
    assert 0.45 < years < 0.55


def test_years_to_expiry_returns_none_for_a_past_expiry() -> None:
    assert OptionsStrategyAgent._years_to_expiry(_expiry_ms(-0.1)) is None


def test_years_to_expiry_returns_none_for_malformed_input() -> None:
    assert OptionsStrategyAgent._years_to_expiry("") is None
    assert OptionsStrategyAgent._years_to_expiry("not a number") is None
    assert OptionsStrategyAgent._years_to_expiry(None) is None
    assert OptionsStrategyAgent._years_to_expiry("0") is None
