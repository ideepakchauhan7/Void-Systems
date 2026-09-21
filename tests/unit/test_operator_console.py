from __future__ import annotations

import importlib.util
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from agents.shared.operator_console_schemas import normalize_operator_snapshot


ROOT = Path(__file__).resolve().parents[2]


def _load_gateway_module():
    path = ROOT / "apps/operator-console/gateway.py"
    spec = importlib.util.spec_from_file_location("operator_console_gateway", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_normalizer_preserves_authoritative_units_and_marks_missing_fields() -> None:
    received_at = datetime(2026, 9, 20, 4, 30, tzinfo=timezone.utc)
    snapshot = normalize_operator_snapshot(
        health={
            "ok": True,
            "mode": "paper",
            "paper_trade": True,
            "paused": False,
            "risk_locked": False,
            "feed_stale": False,
            "feed_staleness_timeout_ms": 3000,
            "last_tick_timestamp": 1_789_878_600_000_000_000,
            "instruments": {
                "NSE_EQ|RELIANCE": {
                    "bid": 2948.5,
                    "ask": 2951.5,
                    "mid": 2950.0,
                    "last_price": 2950.0,
                    "bid_qty": 100,
                    "ask_qty": 80,
                    "seq": 44,
                }
            },
        },
        positions={
            "positions": {
                "NSE_EQ|RELIANCE": {
                    "qty": -5,
                    "mark_price": 2950.0,
                    "value_paise": 1_475_000,
                }
            }
        },
        pnl={
            "realized_pnl_paise": 125,
            "unrealized_pnl_paise": -25,
            "total_pnl_paise": 100,
            "gross_exposure_paise": 1_475_000,
        },
        risk={"risk_locked": False, "orders": 1, "fills": 0, "rejects": 0},
        orders={
            "orders": [
                {
                    "client_order_id": 7,
                    "symbol": "NSE_EQ|RELIANCE",
                    "side": "SELL",
                    "type": "LIMIT",
                    "status": "OPEN",
                    "qty": 5,
                    "filled_qty": 0,
                    "leaves_qty": 5,
                    "price_paise": 295000,
                }
            ]
        },
        latency={"risk": {"count": 1, "p99_us": 8}},
        received_at=received_at,
    )

    assert snapshot["schema_version"] == "v1"
    assert snapshot["stale"] is False
    assert snapshot["data"]["pnl"]["total_pnl_paise"] == 100
    assert snapshot["data"]["positions"][0]["quantity"] == -5
    assert snapshot["data"]["positions"][0]["unrealized_pnl_paise"] is None
    assert snapshot["data"]["orders"][0]["price_paise"] == 295000
    assert snapshot["data"]["market"][0]["sequence"] == 44
    assert snapshot["data"]["unavailable"] == []


def test_unavailable_backend_fails_closed() -> None:
    snapshot = normalize_operator_snapshot(
        health={}, positions={}, pnl={}, risk={}, orders=[], latency={}
    )
    assert snapshot["stale"] is True
    assert snapshot["as_of"] is None
    assert snapshot["data"]["session"]["engine_state"] == "UNAVAILABLE"
    assert snapshot["data"]["session"]["feed_state"] == "UNAVAILABLE"
    assert set(snapshot["data"]["unavailable"]) == {"positions", "pnl", "risk", "orders", "latency"}


def test_gateway_rejects_commands_and_serves_cached_snapshot(tmp_path: Path) -> None:
    gateway = _load_gateway_module()
    static_root = tmp_path / "dist"
    static_root.mkdir()
    (static_root / "index.html").write_text("<p>console</p>", encoding="utf-8")
    cache = gateway.SnapshotCache()
    fixture = json.loads((ROOT / "apps/operator-console/fixtures/snapshot.json").read_text(encoding="utf-8"))
    cache.replace(fixture)
    server = gateway.OperatorConsoleServer(("127.0.0.1", 0), cache, static_root, "mock", True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base_url + "/api/v1/snapshot", timeout=2) as response:
            payload = json.loads(response.read())
        assert payload["schema_version"] == "v1"
        assert payload["gateway"]["read_only"] is True

        request = urllib.request.Request(base_url + "/internal/pause", data=b"{}", method="POST")
        try:
            urllib.request.urlopen(request, timeout=2)
            raise AssertionError("POST unexpectedly succeeded")
        except urllib.error.HTTPError as exc:
            assert exc.code == 405
            assert json.loads(exc.read())["error"] == "operator console is read-only"
    finally:
        server.shutdown()
        server.server_close()


def test_gateway_accepts_only_uncredentialed_loopback_backend_urls() -> None:
    gateway = _load_gateway_module()
    assert gateway.is_loopback_http_url("http://127.0.0.1:18081") is True
    assert gateway.is_loopback_http_url("http://localhost:18081") is True
    assert gateway.is_loopback_http_url("http://token@127.0.0.1:18081") is False
    assert gateway.is_loopback_http_url("https://127.0.0.1:18081") is False
    assert gateway.is_loopback_http_url("http://example.com:18081") is False
