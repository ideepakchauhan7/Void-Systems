from __future__ import annotations

import json
from pathlib import Path

from data.research.data_quality_gate import (
    OPS_ONLY,
    PARTIAL,
    RESEARCH_CLEAN,
    audit_session_data,
    quality_allows_alpha,
    write_quality_report,
)


def write_tick(path: Path, symbol: str, capture_ns: int, typ: str = "snapshot") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": typ, "symbol": symbol, "ts_ns": capture_ns, "capture_ns": capture_ns, "ltp": 100.0}) + "\n")


def test_clean_session_allows_alpha(tmp_path: Path) -> None:
    root = tmp_path / "ticks"
    ticks = root / "20260520" / "ticks.jsonl"
    for i in range(11):
        write_tick(ticks, "NSE_EQ|AAA", i * 1_000_000_000)
        write_tick(ticks, "NSE_EQ|BBB", i * 1_000_000_000 + 1000)

    report = audit_session_data(
        "20260520",
        roots=(root,),
        expected_session_seconds=10,
        expected_min_instruments=2,
    )

    assert report["classification"] == RESEARCH_CLEAN
    assert quality_allows_alpha(report) is True


def test_disconnect_session_is_not_research_clean(tmp_path: Path) -> None:
    root = tmp_path / "ticks"
    ticks = root / "20260521" / "ticks.jsonl"
    for i in range(4):
        write_tick(ticks, "NSE_EQ|AAA", i * 1_000_000_000)
    write_tick(ticks, "NSE_EQ|AAA", 5_000_000_000, typ="disconnect")

    report = audit_session_data(
        "20260521",
        roots=(root,),
        expected_session_seconds=10,
        expected_min_instruments=2,
    )

    assert report["classification"] in {OPS_ONLY, PARTIAL}
    assert report["alpha_allowed"] is False
    assert any("disconnect_events" in note for note in report["notes"])


def test_quality_report_writes_report_latest_and_signal(tmp_path: Path) -> None:
    payload = {
        "date": "2026-05-20",
        "date_key": "20260520",
        "classification": OPS_ONLY,
        "alpha_allowed": False,
        "reason": "test",
        "notes": [],
        "metrics": {},
    }

    paths = write_quality_report(
        payload,
        analytics_root=tmp_path / "analytics",
        signal_path=tmp_path / "signals" / "research_data_quality.json",
    )

    assert Path(paths["report"]).exists()
    assert Path(paths["latest"]).exists()
    assert Path(paths["signal"]).exists()
