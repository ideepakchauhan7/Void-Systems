from __future__ import annotations

import json
from pathlib import Path

from data.research.full_universe_batch_recorder import (
    count_tick_file,
    make_batch_config,
    parse_batch_index,
    run_recorder,
)


def test_make_batch_config_locks_execution_and_sets_observe_only() -> None:
    cfg = make_batch_config(
        {"mode": "live", "enable_live_execution": True, "active_strategy": "market_making"},
        {"scope": "all", "batch_index": 1, "batch_count": 2, "instrument_keys": ["NSE_EQ|A", "NSE_EQ|B"]},
        recording_root=Path("recordings/batch_0001"),
        duration_sec=7,
        health_port=18100,
    )
    assert cfg["mode"] == "paper"
    assert cfg["paper_trade"] is True
    assert cfg["enable_live_execution"] is False
    assert cfg["execution_reports_enabled"] is False
    assert cfg["observe_only"] is True
    assert cfg["active_strategy"] == "observe_only"
    assert cfg["instrument_keys"] == ["NSE_EQ|A", "NSE_EQ|B"]
    assert cfg["duration_sec"] == 7


def test_count_tick_file_and_parse_batch_index(tmp_path: Path) -> None:
    ticks = tmp_path / "ticks.jsonl"
    ticks.write_text(
        '{"symbol":"A","type":"snapshot"}\n{"symbol":"B","type":"update"}\n{"symbol":"A","type":"update"}\n',
        encoding="utf-8",
    )
    assert count_tick_file(ticks) == (3, 2)
    assert parse_batch_index(Path("batch_0042.json")) == 42


def test_run_recorder_dry_run_writes_manifest(tmp_path: Path) -> None:
    batch_dir = tmp_path / "batches" / "all"
    batch_dir.mkdir(parents=True)
    (batch_dir / "batch_0001.json").write_text(
        json.dumps({"scope": "all", "batch_index": 1, "batch_count": 1, "instrument_keys": ["NSE_EQ|A"]}),
        encoding="utf-8",
    )
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"mode": "paper", "instrument_keys": []}), encoding="utf-8")
    payload = run_recorder(
        scope="all",
        batch_root=tmp_path / "batches",
        config_path=config,
        build_dir=tmp_path / "missing_build",
        duration_sec=1,
        max_batches=1,
        start_batch=1,
        dry_run=True,
        resume=False,
        health_port_base=18100,
        signal_path=tmp_path / "signals" / "full_universe_batch_recorder.json",
    )
    assert payload["summary"]["batches_processed"] == 1
    assert payload["results"][0]["status"] == "DRY_RUN"
    assert Path(payload["manifest_path"]).exists()
