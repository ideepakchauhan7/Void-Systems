from __future__ import annotations

import ast
import json
from collections import namedtuple
from datetime import date, datetime, timedelta
from pathlib import Path

from agents.shared.config_manager import ConfigManager
from ops.scripts.pre_market_readiness import (
    IST,
    REPO_ROOT,
    VENV_PYTHON,
    check_previous_day_pnl_reconciliation,
    check_disk_headroom,
    check_instrument_expiry,
    _instrument_status,
    set_previous_day_pnl_reconciled,
)


TODAY = date(2026, 9, 8)
_DiskUsage = namedtuple("_DiskUsage", ["total", "used", "free"])


def test_previous_day_pnl_gate_uses_only_recent_clean_broker_report(tmp_path, monkeypatch) -> None:
    now = datetime(2026, 9, 28, 9, tzinfo=IST)  # Monday: Friday is stale.
    config_path = tmp_path / "config.json"
    config_path.write_text('{"previous_day_pnl_reconciled": true}')
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setattr(ConfigManager, "backup_before_write", lambda self: None)
    assert check_previous_day_pnl_reconciliation(tmp_path, now)["status"] == "BLOCKED"
    assert set_previous_day_pnl_reconciled(config_path, tmp_path, now)["status"] == "BLOCKED"
    assert json.loads(config_path.read_text())["previous_day_pnl_reconciled"] is False

    report = {
        "date": "2026-09-27",
        "generated_at": "2026-09-27T17:00:00+05:30",
        "reconciliation_status": "clean",
        "broker_available": True,
        "paper_mode": False,
        "action_required": False,
        "unmatched_fills": [],
        "field_mismatches": [],
        "total_fills": 2,
        "matched_fills": 2,
        "broker_fills": 2,
    }
    prior = tmp_path / "reconciliation_20260927.json"
    prior.write_text(json.dumps(report))
    assert set_previous_day_pnl_reconciled(config_path, tmp_path, now)["status"] == "PASS"
    assert json.loads(config_path.read_text())["previous_day_pnl_reconciled"] is True

    today = tmp_path / "reconciliation_20260928.json"
    today.write_text(json.dumps({**report, "date": "2026-09-28", "generated_at": now.isoformat(), "reconciliation_status": "discrepancies"}))
    assert set_previous_day_pnl_reconciled(config_path, tmp_path, now)["status"] == "BLOCKED"
    assert json.loads(config_path.read_text())["previous_day_pnl_reconciled"] is False
    today.unlink()

    for change in ({"paper_mode": True}, {"broker_available": False}, {"matched_fills": 1}, {"generated_at": "2026-09-27T17:00:00"}):
        prior.write_text(json.dumps({**report, **change}))
        assert check_previous_day_pnl_reconciliation(tmp_path, now)["status"] == "BLOCKED"
    prior.unlink()
    (tmp_path / "reconciliation_20260925.json").write_text(json.dumps({**report, "date": "2026-09-25"}))
    assert check_previous_day_pnl_reconciliation(tmp_path, now)["status"] == "BLOCKED"


def _gb(value: float) -> int:
    return int(value * 1024 ** 3)


def _row(instrument_key: str, expiry: str = "") -> dict:
    return {"instrument_key": instrument_key, "expiry": expiry}


def _expiry_ms(d: date) -> str:
    # Matches ReferenceDataAgent._normalize_json_row's format: milliseconds
    # since epoch, as a string.
    from datetime import datetime, timezone

    return str(int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000))


# --- _instrument_status: the per-key classifier -----------------------------


def test_instrument_status_valid_no_expiry_field() -> None:
    # Equities and indices carry no expiry and must never fail this check.
    master = {"NSE_EQ|SIM": _row("NSE_EQ|SIM")}
    assert _instrument_status("NSE_EQ|SIM", master, TODAY) == "valid"


def test_instrument_status_valid_future_expiry() -> None:
    future = TODAY + timedelta(days=30)
    master = {"NSE_FO|123": _row("NSE_FO|123", _expiry_ms(future))}
    assert _instrument_status("NSE_FO|123", master, TODAY) == "valid"


def test_instrument_status_expired_present_in_master() -> None:
    # A contract that is PRESENT but past its expiry date.
    past = TODAY - timedelta(days=5)
    master = {"NSE_FO|123": _row("NSE_FO|123", _expiry_ms(past))}
    assert _instrument_status("NSE_FO|123", master, TODAY) == "expired"


def test_instrument_status_absent_from_master() -> None:
    # The real-world case this check exists for: a rolled-off contract does
    # not linger with a past expiry, it disappears from the master entirely.
    # void-systems/docs/mft_readiness/evidence/mft-001-2026-09-08.md: 19 of 23 configured
    # keys hit this path, 0 hit the "expired" path above.
    master: dict[str, dict] = {}
    assert _instrument_status("NSE_FO|66071", master, TODAY) == "absent"


def test_instrument_status_unparsable_expiry_treated_as_valid() -> None:
    # An unparsable expiry is a data-quality issue for a different gate, not
    # grounds to fail a preflight on a false signal.
    master = {"NSE_FO|123": _row("NSE_FO|123", "not-a-timestamp")}
    assert _instrument_status("NSE_FO|123", master, TODAY) == "valid"


def test_instrument_status_expiry_exactly_today_is_valid() -> None:
    # A contract expiring today has not yet expired; only a STRICTLY past
    # date fails. Boundary case.
    master = {"NSE_FO|123": _row("NSE_FO|123", _expiry_ms(TODAY))}
    assert _instrument_status("NSE_FO|123", master, TODAY) == "valid"


# --- check_instrument_expiry: the aggregate preflight check -----------------


def test_check_instrument_expiry_passes_when_all_valid() -> None:
    future = TODAY + timedelta(days=30)
    master_rows = [_row("NSE_EQ|A"), _row("NSE_FO|B", _expiry_ms(future))]
    result = check_instrument_expiry(["NSE_EQ|A", "NSE_FO|B"], master_rows, TODAY)
    assert result["status"] == "PASS"
    assert result["absent_keys"] == []
    assert result["expired_keys"] == []
    assert result["valid_count"] == 2


def test_check_instrument_expiry_fails_on_any_absent_key() -> None:
    master_rows = [_row("NSE_EQ|A")]
    result = check_instrument_expiry(["NSE_EQ|A", "NSE_FO|GHOST"], master_rows, TODAY)
    assert result["status"] == "FAIL"
    assert result["absent_keys"] == ["NSE_FO|GHOST"]
    assert result["expired_keys"] == []


def test_check_instrument_expiry_fails_on_any_expired_key() -> None:
    past = TODAY - timedelta(days=1)
    master_rows = [_row("NSE_EQ|A"), _row("NSE_FO|OLD", _expiry_ms(past))]
    result = check_instrument_expiry(["NSE_EQ|A", "NSE_FO|OLD"], master_rows, TODAY)
    assert result["status"] == "FAIL"
    assert result["expired_keys"] == ["NSE_FO|OLD"]
    assert result["absent_keys"] == []


def test_check_instrument_expiry_treats_absent_and_expired_as_the_same_failure() -> None:
    # This is the specific requirement carried over from MFT-001's evidence:
    # a preflight that only checked expiry dates would have caught 0 of the
    # 23 stale keys in this desk's actual config.yaml, because 19 of them
    # were absent rather than expired-in-place. Both must independently and
    # jointly trip the FAIL status.
    past = TODAY - timedelta(days=1)
    master_rows = [
        _row("NSE_EQ|GOOD"),
        _row("NSE_FO|EXPIRED", _expiry_ms(past)),
    ]
    result = check_instrument_expiry(
        ["NSE_EQ|GOOD", "NSE_FO|EXPIRED", "NSE_FO|GONE"], master_rows, TODAY
    )
    assert result["status"] == "FAIL"
    assert result["valid_count"] == 1
    assert result["expired_keys"] == ["NSE_FO|EXPIRED"]
    assert result["absent_keys"] == ["NSE_FO|GONE"]
    assert result["instrument_count"] == 3


def test_check_instrument_expiry_passes_on_empty_instrument_keys() -> None:
    # An empty instrument_keys list has nothing to fail on here --
    # check_config() already flags emptiness as its own separate issue, so
    # this check must not double-report it as an expiry failure.
    result = check_instrument_expiry([], [_row("NSE_EQ|A")], TODAY)
    assert result["status"] == "PASS"
    assert result["instrument_count"] == 0


def test_check_instrument_expiry_dedupes_master_by_instrument_key() -> None:
    # Malformed or non-dict rows in the master must not crash the check.
    master_rows = [_row("NSE_EQ|A"), {"no_instrument_key": True}, "not-a-dict"]
    result = check_instrument_expiry(["NSE_EQ|A"], master_rows, TODAY)
    assert result["status"] == "PASS"
    assert result["master_row_count"] == 3


# --- check_disk_headroom: MFT-014's disk-headroom preflight check ----------


def test_disk_headroom_passes_with_ample_free_space(tmp_path) -> None:
    fake_usage = lambda path: _DiskUsage(total=_gb(500), used=_gb(100), free=_gb(400))  # noqa: E731
    result = check_disk_headroom(recording_dir=tmp_path, min_free_gb=5.0, disk_usage=fake_usage)
    assert result["status"] == "PASS"
    assert result["free_gb"] == 400.0
    assert result["min_free_gb"] == 5.0


def test_disk_headroom_fails_below_threshold(tmp_path) -> None:
    fake_usage = lambda path: _DiskUsage(total=_gb(500), used=_gb(497), free=_gb(3))  # noqa: E731
    result = check_disk_headroom(recording_dir=tmp_path, min_free_gb=5.0, disk_usage=fake_usage)
    assert result["status"] == "FAIL"
    assert result["free_gb"] == 3.0


def test_disk_headroom_walks_up_to_nearest_existing_ancestor(tmp_path) -> None:
    # The recorder creates its dated subdirectory lazily on the first tick --
    # a fresh session's configured recording_dir need not exist yet, and
    # headroom is a property of the volume, not of a not-yet-created path.
    not_yet_created = tmp_path / "live_ticks" / "20260908_primary"
    seen_paths: list = []

    def fake_usage(path):
        seen_paths.append(path)
        return _DiskUsage(total=_gb(500), used=_gb(100), free=_gb(400))

    result = check_disk_headroom(recording_dir=not_yet_created, min_free_gb=5.0, disk_usage=fake_usage)
    assert result["status"] == "PASS"
    assert result["recording_dir"] == str(not_yet_created)
    assert result["checked_path"] == str(tmp_path)
    assert seen_paths == [tmp_path]


def test_disk_headroom_warns_rather_than_crashes_on_stat_failure(tmp_path) -> None:
    def raising_usage(path):
        raise OSError("permission denied")

    result = check_disk_headroom(recording_dir=tmp_path, min_free_gb=5.0, disk_usage=raising_usage)
    assert result["status"] == "WARN"
    assert "permission denied" in result["reason"]


def test_disk_headroom_env_var_overrides_default_threshold(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("VOID_SYSTEMS_MARKET_DATA_MIN_FREE_GB", "50")
    fake_usage = lambda path: _DiskUsage(total=_gb(500), used=_gb(460), free=_gb(40))  # noqa: E731
    result = check_disk_headroom(recording_dir=tmp_path, disk_usage=fake_usage)
    assert result["min_free_gb"] == 50.0
    assert result["status"] == "FAIL"


def test_disk_headroom_against_the_real_filesystem_and_config_does_not_raise() -> None:
    # No injected fixtures -- reads the real config.yaml's
    # market_data_recording_dir and the real filesystem. The PASS/FAIL
    # verdict depends on whatever machine runs this test, so only the shape
    # and the absence of an exception are asserted here.
    result = check_disk_headroom()
    assert result["status"] in {"PASS", "FAIL", "WARN"}
    assert "recording_dir" in result


# --- Regression: the real repo state this item was written to catch --------


def test_check_instrument_expiry_rejects_a_stale_instrument_key() -> None:
    result = check_instrument_expiry(
        instrument_keys=["NSE_FO|stale-contract"],
        master_rows=[],
    )
    assert result["status"] == "FAIL"
    assert result["absent_count"] + result["expired_count"] > 0


# --- MFT-111: the orchestrator_test subprocess must use .venv/bin/python ---
#
# run_readiness() itself is not called directly here: it also runs
# check_credentials/check_config/check_internal_health/write_report and
# several other real-environment checks with side effects (including
# writing a real void-systems/intelligence/agents/reports/pre_market_readiness_*.json), which is
# disproportionate to unit-test for a one-line interpreter-path fix and
# risks the same kind of accidental repo pollution MFT-107's own test
# caught and fixed. These tests target the fix directly instead.


def test_venv_python_resolves_to_the_venv_under_repo_root() -> None:
    assert VENV_PYTHON == str(REPO_ROOT / ".venv" / "bin" / "python")
    assert Path(VENV_PYTHON).is_absolute()
    assert Path(VENV_PYTHON).parts[-3:] == (".venv", "bin", "python")


def test_repo_root_resolves_to_the_actual_repository_root() -> None:
    # A cheap sanity check that the script resolves the actual checkout root.
    assert (REPO_ROOT / "CMakeLists.txt").exists()
    assert (REPO_ROOT / "infrastructure" / "ops" / "scripts" / "pre_market_readiness.py").exists()


def test_no_bare_python3_string_constant_appears_anywhere_in_the_module() -> None:
    """A direct guard against the fixed defect being silently reintroduced.
    AST-based (walks ast.Constant nodes), not a text search, so a comment
    that mentions "python3" by name -- as this fix's own explanatory
    comment does, to say what was replaced -- cannot trip a false positive.
    The module's own shebang (#!/usr/bin/env python3) is a comment too and
    is likewise invisible to the AST for the same reason; it is a separate,
    legitimate concern (which interpreter parses this file when run
    directly) from the subprocess argv this item is about."""
    source = Path("infrastructure/ops/scripts/pre_market_readiness.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    string_constants = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "python3" not in string_constants
