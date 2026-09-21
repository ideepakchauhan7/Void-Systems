from __future__ import annotations

import json
import urllib.error
from pathlib import Path

import pandas as pd
import pytest

from data.research import commodity_backfill as module
from data.research.commodity_backfill import (
    EARLIEST_FROM_DATE,
    SEGMENT_PREFIX,
    UNDERLYINGS,
    fetch_daily,
    live_contracts,
)


def master(rows: list[dict]) -> Path:
    return rows


@pytest.fixture()
def instruments(tmp_path: Path) -> Path:
    path = tmp_path / "instruments.json"
    path.write_text(json.dumps([
        {"segment": "MCX_FO", "type": "FUT", "symbol": "SILVER FUT 04 SEP 26",
         "instrument_key": "MCX_FO|1", "expiry": "1788000000000"},
        {"segment": "MCX_FO", "type": "FUT", "symbol": "SILVER FUT 05 DEC 26",
         "instrument_key": "MCX_FO|2", "expiry": "1796000000000"},
        {"segment": "MCX_FO", "type": "CE", "symbol": "SILVER 100000 CE",
         "instrument_key": "MCX_FO|3", "expiry": "1788000000000"},
        {"segment": "MCX_FO", "type": "FUT", "symbol": "MENTHAOIL FUT 30 SEP 26",
         "instrument_key": "MCX_FO|4", "expiry": "1790000000000"},
        {"segment": "NCD_FO", "type": "FUT", "symbol": "USDINR FUT 28 SEP 26",
         "instrument_key": "NCD_FO|5", "expiry": "1790000000000"},
        {"segment": "NSE_FO", "type": "FUT", "symbol": "NIFTY FUT 24 SEP 26",
         "instrument_key": "NSE_FO|6", "expiry": "1790000000000"},
        {"segment": "MCX_FO", "type": "FUT", "symbol": "GOLD FUT 05 OCT 26",
         "instrument_key": "MCX_FO|7", "expiry": "0"},
    ]), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# resolving contracts from the master
# --------------------------------------------------------------------------


def test_only_declared_underlyings_in_declared_segments_are_taken(instruments: Path) -> None:
    found = live_contracts(instruments)

    assert ("MCX_FO", "SILVER") in found
    assert ("NCD_FO", "USDINR") in found
    # MENTHAOIL is a real MCX future and deliberately not declared; NIFTY is the
    # wrong segment entirely.
    assert ("MCX_FO", "MENTHAOIL") not in found
    assert not any(segment == "NSE_FO" for segment, _ in found)


def test_options_are_excluded(instruments: Path) -> None:
    """A CE row carries the same underlying prefix as the future and would
    otherwise be rolled into the futures series."""
    assert len(live_contracts(instruments)[("MCX_FO", "SILVER")]) == 2


def test_a_contract_with_no_expiry_is_skipped(instruments: Path) -> None:
    """The roll is a function of expiry. A contract without one cannot be placed
    in the sequence and must not silently default to the epoch."""
    assert ("MCX_FO", "GOLD") not in live_contracts(instruments)


def test_contracts_come_back_in_expiry_order(instruments: Path) -> None:
    """`select_active_contract` walks the list expecting ascending expiry."""
    expiries = [e for e, _, _ in live_contracts(instruments)[("MCX_FO", "SILVER")]]
    assert expiries == sorted(expiries)


# --------------------------------------------------------------------------
# the failure mode that mattered: expired contracts 400
# --------------------------------------------------------------------------


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", code, "boom", {}, None)


def test_a_400_returns_empty_rather_than_aborting_the_underlying(monkeypatch) -> None:
    """The public endpoint refuses contracts that have already expired, which is
    the norm for the older half of a stale instrument master. One of those must
    not take down an underlying whose other six contracts are fine."""
    monkeypatch.setattr(module.urllib.request, "urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(_http_error(400)))

    assert fetch_daily("MCX_FO|expired", end="2026-09-01", retries=1, pause=0.0).empty


def test_a_transport_failure_is_raised_after_retries(monkeypatch) -> None:
    """A shorter series caused by a network blip would be a shorter LAKE, and
    nothing downstream would say so. Fail loud instead."""
    monkeypatch.setattr(module.urllib.request, "urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(_http_error(503)))

    with pytest.raises(RuntimeError, match="MCX_FO"):
        fetch_daily("MCX_FO|flaky", end="2026-09-01", retries=2, pause=0.0)


def test_an_empty_candle_list_is_not_an_error(monkeypatch) -> None:
    class Response:
        def read(self): return b'{"data": {"candles": []}}'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(module.json, "load", lambda handle: {"data": {"candles": []}})
    monkeypatch.setattr(module.urllib.request, "urlopen", lambda *a, **k: Response())

    assert fetch_daily("MCX_FO|quiet", end="2026-09-01", retries=1, pause=0.0).empty


def test_bars_come_back_ascending_though_the_api_returns_newest_first(monkeypatch) -> None:
    candles = [
        ["2026-09-01T00:00:00+05:30", 3.0, 3.0, 3.0, 3.0, 30.0, 0],
        ["2026-08-31T00:00:00+05:30", 2.0, 2.0, 2.0, 2.0, 20.0, 0],
        ["2026-08-28T00:00:00+05:30", 1.0, 1.0, 1.0, 1.0, 10.0, 0],
    ]

    class Response:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(module.json, "load", lambda handle: {"data": {"candles": candles}})
    monkeypatch.setattr(module.urllib.request, "urlopen", lambda *a, **k: Response())

    frame = fetch_daily("MCX_FO|x", end="2026-09-01", retries=1, pause=0.0)

    assert list(frame.index) == sorted(frame.index)
    assert frame["close"].tolist() == [1.0, 2.0, 3.0]


# --------------------------------------------------------------------------
# declared constants
# --------------------------------------------------------------------------


def test_the_from_date_floor_is_declared() -> None:
    """The API rejects a from_date much before 2020 on these segments with
    UDAPI1148 regardless of when the contract listed, and a 400 is now silently
    treated as 'expired' -- so an over-eager floor would look like every contract
    having expired."""
    assert EARLIEST_FROM_DATE >= "2020-01-01"


def test_every_declared_segment_has_a_lake_prefix() -> None:
    assert set(UNDERLYINGS) == set(SEGMENT_PREFIX)
