from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from pathlib import Path

from agents.layer3_data.reference_data_agent import ReferenceDataAgent, _run_cli


def _agent_with_instruments_path(tmp_path: Path) -> ReferenceDataAgent:
    os.environ["AGENT_TEST_MODE"] = "true"
    agent = ReferenceDataAgent()
    # Shadow the class attribute on this instance so tests never touch the
    # real void-systems/research/data/reference_data/instruments.json on disk.
    agent.INSTRUMENTS_PATH = tmp_path / "instruments.json"
    return agent


def _write_master(path: Path, age_hours: float, instrument_count: int = 3) -> None:
    ts_ns = time.time_ns() - int(age_hours * 3600 * 1_000_000_000)
    path.write_text(json.dumps({"ts_ns": ts_ns, "instruments": [{"instrument_key": f"K{i}"} for i in range(instrument_count)]}), encoding="utf-8")


class _RecordingAlerts:
    """Stands in for AgentBase.alert to record calls without touching Telegram."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def __call__(self, message: str, level: str = "INFO") -> None:
        self.calls.append((level, message))


class _RecordingAPI:
    """Stands in for InternalAPIClient to record whether reload_config() was
    called, without touching the network. AGENT_TEST_MODE already makes the
    real client's reload_config() a safe no-op, but it does not record
    whether it was CALLED -- which is the thing MFT-115's tests need to see,
    and which every existing test in this file (all run under
    AGENT_TEST_MODE=true) never reaches, since run_once() short-circuits
    before the reload_config() call entirely under that flag."""

    def __init__(self) -> None:
        self.reload_config_calls = 0

    async def reload_config(self) -> bool:
        self.reload_config_calls += 1
        return True


def test_check_staleness_ok_when_fresh(tmp_path: Path) -> None:
    agent = _agent_with_instruments_path(tmp_path)
    _write_master(agent.INSTRUMENTS_PATH, age_hours=1.0)
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    result = asyncio.run(agent.check_staleness())

    assert result["status"] == "OK"
    assert recorder.calls == []


def test_check_staleness_warns_between_warn_and_critical_thresholds(tmp_path: Path) -> None:
    agent = _agent_with_instruments_path(tmp_path)
    # Default thresholds: warn=30h, critical=72h. 40h sits strictly between them.
    _write_master(agent.INSTRUMENTS_PATH, age_hours=40.0)
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    result = asyncio.run(agent.check_staleness())

    assert result["status"] == "WARNING"
    assert len(recorder.calls) == 1
    level, message = recorder.calls[0]
    assert level == "WARNING"
    assert "40.0h" in message


def test_check_staleness_critical_above_critical_threshold(tmp_path: Path) -> None:
    agent = _agent_with_instruments_path(tmp_path)
    # MFT-001 found the real master stale for ~2,500 hours (3.5 months).
    _write_master(agent.INSTRUMENTS_PATH, age_hours=2500.0)
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    result = asyncio.run(agent.check_staleness())

    assert result["status"] == "CRITICAL"
    assert len(recorder.calls) == 1
    level, message = recorder.calls[0]
    assert level == "CRITICAL"
    assert "2500.0h" in message


def test_check_staleness_critical_when_file_is_missing_entirely(tmp_path: Path) -> None:
    agent = _agent_with_instruments_path(tmp_path)
    assert not agent.INSTRUMENTS_PATH.exists()
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    result = asyncio.run(agent.check_staleness())

    assert result["status"] == "CRITICAL"
    assert result["age_hours"] is None
    assert len(recorder.calls) == 1
    assert recorder.calls[0][0] == "CRITICAL"
    assert "missing entirely" in recorder.calls[0][1]


def test_check_staleness_boundary_is_exclusive_not_inclusive(tmp_path: Path) -> None:
    # Strictly under the warn threshold must NOT alert; strictly over it must.
    # (Testing exactly at the threshold is not meaningfully possible: real
    # wall-clock time advances between writing the fixture and checking it,
    # so "age == threshold" at write time reads as "age > threshold" by the
    # time check_staleness() runs a moment later -- that drift is real time
    # passing, not the boundary logic being wrong.)
    agent = _agent_with_instruments_path(tmp_path)
    _write_master(agent.INSTRUMENTS_PATH, age_hours=agent.warn_age_hours - 0.1)
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    result = asyncio.run(agent.check_staleness())

    assert result["status"] == "OK"
    assert recorder.calls == []


def test_check_staleness_just_over_warn_threshold_warns(tmp_path: Path) -> None:
    agent = _agent_with_instruments_path(tmp_path)
    _write_master(agent.INSTRUMENTS_PATH, age_hours=agent.warn_age_hours + 0.1)
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    result = asyncio.run(agent.check_staleness())

    assert result["status"] == "WARNING"
    assert len(recorder.calls) == 1


def test_check_staleness_falls_back_to_mtime_when_ts_ns_is_absent(tmp_path: Path) -> None:
    # An older-format or corrupt file without ts_ns must still be measurable,
    # not silently treated as infinitely fresh.
    agent = _agent_with_instruments_path(tmp_path)
    agent.INSTRUMENTS_PATH.write_text(json.dumps({"instruments": []}), encoding="utf-8")
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    result = asyncio.run(agent.check_staleness())

    # A file just written has an mtime-based age of ~0 hours -- OK, not a crash.
    assert result["status"] == "OK"
    assert result["age_hours"] is not None
    assert result["age_hours"] < 1.0


def test_run_once_calls_staleness_check_even_in_test_mode(tmp_path: Path) -> None:
    # MFT-005's definition of done requires the alert to fire in a test-mode
    # run, with no network access -- this is the direct proof of that.
    agent = _agent_with_instruments_path(tmp_path)
    _write_master(agent.INSTRUMENTS_PATH, age_hours=2500.0)
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]

    os.environ["AGENT_TEST_MODE"] = "true"
    asyncio.run(agent.run_once())

    assert len(recorder.calls) == 1
    assert recorder.calls[0][0] == "CRITICAL"


def test_run_once_test_mode_performs_no_network_fetch(tmp_path: Path) -> None:
    # The existing safe behaviour (no fetch under AGENT_TEST_MODE) must
    # survive the staleness check being added ahead of it.
    agent = _agent_with_instruments_path(tmp_path)
    _write_master(agent.INSTRUMENTS_PATH, age_hours=1.0, instrument_count=5)
    before = agent.INSTRUMENTS_PATH.read_text(encoding="utf-8")

    os.environ["AGENT_TEST_MODE"] = "true"
    asyncio.run(agent.run_once())

    after = agent.INSTRUMENTS_PATH.read_text(encoding="utf-8")
    assert before == after


# Copilot review on PR #2: _run_cli's real-run (non --test) reporting line
# used to call read_json(...).get("instruments", []) directly, assuming
# read_json always returns a dict. A corrupted or unexpectedly-shaped
# instruments.json (e.g. a bare JSON list, or a file that failed to parse
# and fell back to the {} default only in some paths) would raise
# AttributeError there -- after the actual refresh had already succeeded,
# turning a reporting-only bug into a crash of the whole CLI invocation.
#
# AGENT_TEST_MODE=true is set here (matching every other test in this
# file) so agent.run_once() itself short-circuits with no network fetch --
# it checks the env var directly, independent of args.test/args.run_once
# -- letting this test exercise _run_cli's real-run (else) branch, where
# the buggy reporting line lives, without touching the network.
def test_run_cli_real_mode_reports_zero_instruments_when_master_is_not_a_dict(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    os.environ["AGENT_TEST_MODE"] = "true"
    corrupted_path = tmp_path / "instruments.json"
    corrupted_path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    monkeypatch.setattr(ReferenceDataAgent, "INSTRUMENTS_PATH", corrupted_path)

    rc = asyncio.run(_run_cli(argparse.Namespace(test=False, run_once=True)))

    assert rc == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "OK"
    assert printed["instrument_count"] == 0


def test_run_cli_real_mode_reports_the_real_instrument_count(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    os.environ["AGENT_TEST_MODE"] = "true"
    master_path = tmp_path / "instruments.json"
    _write_master(master_path, age_hours=1.0, instrument_count=7)
    monkeypatch.setattr(ReferenceDataAgent, "INSTRUMENTS_PATH", master_path)

    rc = asyncio.run(_run_cli(argparse.Namespace(test=False, run_once=True)))

    assert rc == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "OK"
    assert printed["instrument_count"] == 7


# ---------------------------------------------------------------------------
# MFT-115: reference_data_agent.py never writes config.yaml -- only
# void-systems/research/data/reference_data/instruments.json -- so its unconditional
# await self.api.reload_config() at the end of every REAL refresh had
# nothing behind it to justify sending POST /internal/config/reload to the
# live engine. Every test above runs under AGENT_TEST_MODE=true, which
# makes run_once() short-circuit before ever reaching that call -- these
# tests deliberately exercise the real-refresh branch instead, with
# AGENT_TEST_MODE unset (via monkeypatch, auto-restored) and URLS emptied
# so no network call is ever attempted. The fix: the call is gone
# entirely, not merely gated, since gating it behind a "did I just write
# config" check would always be false for this agent -- the identical
# defect and fix as regime_detection_agent.py (MFT-107).
# ---------------------------------------------------------------------------


def _agent_for_real_refresh(tmp_path: Path, monkeypatch) -> ReferenceDataAgent:
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    agent = ReferenceDataAgent()
    agent.INSTRUMENTS_PATH = tmp_path / "instruments.json"
    agent.URLS = {}  # no network call for a real (non-test-mode) refresh with nothing to fetch
    agent.api = _RecordingAPI()  # type: ignore[assignment]
    recorder = _RecordingAlerts()
    agent.alert = recorder  # type: ignore[method-assign]
    return agent


def test_real_refresh_never_calls_reload_config(tmp_path: Path, monkeypatch) -> None:
    agent = _agent_for_real_refresh(tmp_path, monkeypatch)

    asyncio.run(agent.run_once())

    assert agent.api.reload_config_calls == 0


def test_real_refresh_still_writes_the_instruments_file(tmp_path: Path, monkeypatch) -> None:
    # The fix must not have collaterally removed the agent's actual output --
    # only the unjustified config reload.
    agent = _agent_for_real_refresh(tmp_path, monkeypatch)

    asyncio.run(agent.run_once())

    assert agent.INSTRUMENTS_PATH.exists()
    written = json.loads(agent.INSTRUMENTS_PATH.read_text(encoding="utf-8"))
    assert written["instruments"] == []
    assert "ts_ns" in written


def test_reload_config_is_never_called_anywhere_in_the_module() -> None:
    """A cheap, direct guard against the call being silently reintroduced --
    walks the module's own AST rather than only observing run_once()'s
    behavior. Checked via the AST, not a text search, because the fix's own
    explanatory comment above the removal site mentions "reload_config" by
    name to say why it was removed -- a plain substring search over the
    source would trip on that comment. Comments are not AST nodes, so the
    walk only ever sees a real attribute access or call. Matches the
    technique MFT-107's own regression test established for the identical
    fix in regime_detection_agent.py."""
    import ast

    source = Path("void-systems/intelligence/agents/layer3_data/reference_data_agent.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    attr_names = {
        node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
    }
    assert "reload_config" not in attr_names
