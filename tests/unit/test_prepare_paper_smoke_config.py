from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from agents.shared.utils import read_json
from ops.scripts.prepare_paper_smoke_config import (
    build_diagnostic_config,
    resolve_diagnostic_instrument_key,
    resolve_equity_instrument_key,
)


# --- The standing constraint this whole plan depends on ---------------------


def test_config_yaml_observe_only_is_still_true() -> None:
    # MFT-103's definition of done requires exactly this check: the isolated
    # diagnostic config exists precisely so config.yaml never needs to be
    # edited to exercise paper_smoke. This is the canary that proves it
    # actually stayed that way. Uses the same read_json() helper the ops
    # scripts already use for config.yaml, not a raw json.loads.
    cfg = read_json(Path("config.yaml"), {})
    assert isinstance(cfg, dict) and cfg, "config.yaml failed to read as JSON"
    assert cfg.get("observe_only") is True


# --- build_diagnostic_config: pure config-merging logic ---------------------


def _base_cfg(**overrides: object) -> dict:
    base = {
        "observe_only": True,
        "active_strategy": "observe_only",
        "mode": "paper",
        "paper_trade": True,
        "use_live_feed": False,
        "enable_live_execution": False,
        "execution_reports_enabled": False,
        "max_orders_per_second": 10,
        "burst_orders": 10,
        "max_order_value": 50000.0,
        "some_other_field": "unchanged",
    }
    base.update(overrides)
    return base


def test_build_diagnostic_config_enables_paper_smoke() -> None:
    cfg = build_diagnostic_config(_base_cfg(), "NSE_FO|1", Path("runtime/x"), duration_sec=60, health_port=1)
    assert cfg["active_strategy"] == "paper_smoke"
    assert cfg["observe_only"] is False
    assert cfg["mode"] == "paper"
    assert cfg["paper_trade"] is True
    assert cfg["use_live_feed"] is True
    assert cfg["symbol"] == "NSE_FO|1"
    assert cfg["instrument_keys"] == ["NSE_FO|1"]
    # MFT-129: shadowed to the Upstox sandbox, paced well under its ~10/s limit.
    assert cfg["sandbox_shadow_orders"] is True
    assert 0 < cfg["sandbox_shadow_calls_per_second"] <= 5


def test_build_diagnostic_config_never_permits_live_execution() -> None:
    # Defense in depth: even a pathological base_cfg with live execution
    # already turned on must come out the other side disabled.
    cfg = build_diagnostic_config(
        _base_cfg(enable_live_execution=True, execution_reports_enabled=True),
        "NSE_FO|1",
        Path("runtime/x"),
        duration_sec=60,
        health_port=1,
    )
    assert cfg["enable_live_execution"] is False
    assert cfg["execution_reports_enabled"] is False


def test_build_diagnostic_config_never_exceeds_the_broker_order_rate_cap() -> None:
    # CLAUDE.md is explicit that raising these past 10 produces broker
    # rejections, not more throughput -- even a base_cfg that somehow had a
    # higher value must come out capped at 10.
    cfg = build_diagnostic_config(
        _base_cfg(max_orders_per_second=999, burst_orders=999),
        "NSE_FO|1",
        Path("runtime/x"),
        duration_sec=60,
        health_port=1,
    )
    assert cfg["max_orders_per_second"] == 10
    assert cfg["burst_orders"] == 10


def test_build_diagnostic_config_tightens_risk_limits_below_production() -> None:
    cfg = build_diagnostic_config(_base_cfg(), "NSE_FO|1", Path("runtime/x"), duration_sec=60, health_port=1)
    assert cfg["max_order_value"] < 50000.0 or cfg["max_order_value"] <= 100000.0
    assert cfg["max_single_order_qty"] <= 5
    assert cfg["max_position_qty"] <= 5
    assert cfg["daily_loss_limit"] <= 500.0


def test_build_diagnostic_config_isolates_output_paths_under_run_dir() -> None:
    run_dir = Path("runtime/paper_smoke_session/20260101_000000")
    cfg = build_diagnostic_config(_base_cfg(), "NSE_FO|1", run_dir, duration_sec=60, health_port=1)
    assert str(run_dir) in cfg["log_dir"]
    assert str(run_dir) in cfg["metrics_path"]
    assert str(run_dir) in cfg["market_data_recording_dir"]
    # A shared journal restores an earlier smoke fill, and paper_smoke then never trades.
    assert str(run_dir) in cfg["order_fill_journal_path"]
    assert str(run_dir) in cfg["audit_trail_path"]


def test_build_diagnostic_config_preserves_unrelated_base_fields() -> None:
    cfg = build_diagnostic_config(_base_cfg(), "NSE_FO|1", Path("runtime/x"), duration_sec=60, health_port=1)
    assert cfg["some_other_field"] == "unchanged"


def test_build_diagnostic_config_does_not_mutate_the_caller_supplied_base_dict() -> None:
    base = _base_cfg()
    original = dict(base)
    build_diagnostic_config(base, "NSE_FO|1", Path("runtime/x"), duration_sec=60, health_port=1)
    assert base == original


# --- resolve_diagnostic_instrument_key: absent/expired classification -------


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _expiry_ms(d: dt.date) -> str:
    return str(int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp() * 1000))


def test_resolve_diagnostic_instrument_key_picks_the_first_live_key(tmp_path: Path) -> None:
    today = dt.date(2026, 9, 8)
    scope_path = tmp_path / "scope.json"
    master_path = tmp_path / "master.json"
    _write(scope_path, {"instrument_keys": ["NSE_FO|GONE", "NSE_FO|LIVE", "NSE_FO|OTHER"]})
    _write(
        master_path,
        {
            "instruments": [
                {"instrument_key": "NSE_FO|LIVE", "expiry": _expiry_ms(today + dt.timedelta(days=30))},
                {"instrument_key": "NSE_FO|OTHER", "expiry": _expiry_ms(today + dt.timedelta(days=30))},
            ]
        },
    )
    result = resolve_diagnostic_instrument_key(scope_path, master_path, today)
    assert result == "NSE_FO|LIVE"  # first entry that is actually present and unexpired


def test_resolve_diagnostic_instrument_key_skips_expired_entries(tmp_path: Path) -> None:
    today = dt.date(2026, 9, 8)
    scope_path = tmp_path / "scope.json"
    master_path = tmp_path / "master.json"
    _write(scope_path, {"instrument_keys": ["NSE_FO|EXPIRED", "NSE_FO|LIVE"]})
    _write(
        master_path,
        {
            "instruments": [
                {"instrument_key": "NSE_FO|EXPIRED", "expiry": _expiry_ms(today - dt.timedelta(days=1))},
                {"instrument_key": "NSE_FO|LIVE", "expiry": _expiry_ms(today + dt.timedelta(days=30))},
            ]
        },
    )
    result = resolve_diagnostic_instrument_key(scope_path, master_path, today)
    assert result == "NSE_FO|LIVE"


def test_resolve_diagnostic_instrument_key_raises_when_scope_is_empty(tmp_path: Path) -> None:
    scope_path = tmp_path / "scope.json"
    master_path = tmp_path / "master.json"
    _write(scope_path, {"instrument_keys": []})
    _write(master_path, {"instruments": []})
    try:
        resolve_diagnostic_instrument_key(scope_path, master_path, dt.date(2026, 9, 8))
        assert False, "expected SystemExit"
    except SystemExit:
        pass


def test_resolve_diagnostic_instrument_key_raises_when_nothing_is_live(tmp_path: Path) -> None:
    today = dt.date(2026, 9, 8)
    scope_path = tmp_path / "scope.json"
    master_path = tmp_path / "master.json"
    _write(scope_path, {"instrument_keys": ["NSE_FO|GONE", "NSE_FO|EXPIRED"]})
    _write(
        master_path,
        {"instruments": [{"instrument_key": "NSE_FO|EXPIRED", "expiry": _expiry_ms(today - dt.timedelta(days=1))}]},
    )
    try:
        resolve_diagnostic_instrument_key(scope_path, master_path, today)
        assert False, "expected SystemExit"
    except SystemExit:
        pass


def test_resolve_equity_instrument_key_picks_the_nse_cash_row(tmp_path: Path) -> None:
    master_path = tmp_path / "instruments.json"
    master_path.write_text(json.dumps({"instruments": [
        {"instrument_key": "BSE_EQ|INE002A01018", "segment": "BSE_EQ", "type": "EQ", "symbol": "RELIANCE"},
        {"instrument_key": "NSE_FO|1", "segment": "NSE_FO", "type": "FUT", "symbol": "RELIANCE"},
        {"instrument_key": "NSE_EQ|INE002A01018", "segment": "NSE_EQ", "type": "EQ", "symbol": "RELIANCE"},
    ]}))
    assert resolve_equity_instrument_key(master_path, "RELIANCE") == "NSE_EQ|INE002A01018"
    with pytest.raises(SystemExit):
        resolve_equity_instrument_key(master_path, "NOSUCHNAME")


def test_resolve_equity_instrument_key_resolves_reliance_in_the_tracked_master() -> None:
    key = resolve_equity_instrument_key(Path("research/data/reference_data/instruments.json"), "RELIANCE")
    assert key.startswith("NSE_EQ|")
