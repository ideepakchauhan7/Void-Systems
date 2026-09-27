import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from infrastructure.ops.scripts import session_evidence_pack as packer


def test_archive_is_session_scoped_and_fails_closed(tmp_path: Path) -> None:
    start = time.time() - 5
    end = time.time() + 5
    sources = {}
    for name in ("session_manifest", "metrics", "data_quality", "reconciliation", "clock_sync"):
        path = tmp_path / f"{name}.json"
        path.write_text("{}\n", encoding="utf-8")
        sources[name] = path
    sources["clock_sync"].write_text(json.dumps({
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "measured", "offset_ms": -2.5,
    }), encoding="utf-8")
    log = tmp_path / "engine.out"
    log.write_text("healthy\nAuthorization: Bearer very-secret\n", encoding="utf-8")
    os.utime(sources["data_quality"], (start - 10, start - 10))

    with patch.object(packer, "build_evidence", return_value={"status": "present"}):
        dest, manifest = packer.write_pack(session_id="20260927T091500_1", start=start, end=end,
                                           sources=sources, logs=[log], pack_root=tmp_path / "packs")

    assert manifest["complete"] is False
    assert manifest["evidence"]["data_quality"]["status"] == "outside_session_window"
    assert manifest["evidence"]["clock_sync"]["status"] == "present"
    assert b"very-secret" not in (dest / "logs" / "0_engine.out").read_bytes()
    assert (dest / "manifest.json").is_file()


def test_clock_outside_session_cannot_complete_pack(tmp_path: Path) -> None:
    now = time.time()
    clock = tmp_path / "clock.json"
    clock.write_text(json.dumps({"status": "measured", "offset_ms": 1,
                                 "captured_at_utc": datetime.fromtimestamp(now - 60, timezone.utc).isoformat()}))
    with patch.object(packer, "build_evidence", return_value={"status": "present"}):
        _, manifest = packer.write_pack(session_id="s1", start=now - 5, end=now + 5,
                                        sources={"clock_sync": clock}, logs=[], pack_root=tmp_path / "packs")
    assert manifest["evidence"]["clock_sync"]["status"] == "outside_session_window"


def test_build_provenance_requires_session_start_capture(tmp_path: Path) -> None:
    start = time.time() - 5
    source = tmp_path / "build_provenance.json"
    source.write_text(json.dumps({
        "git_sha": "a" * 40, "git_describe": "v1-1-gaaaaaaa", "dirty": False,
        "cmake_project_version": "1.2.3",
    }), encoding="utf-8")
    record = packer.build_evidence(source, tmp_path / "pack", start, start + 10)
    assert record["status"] == "present"
    assert record["git_sha"] == "a" * 40
    assert record["dirty"] is False
    assert (tmp_path / "pack" / record["path"]).is_file()

    source.write_text('{"git_sha": "a"}')
    assert packer.build_evidence(source, tmp_path / "invalid", start, start + 10)["status"] == "invalid"

    source.write_text(json.dumps({
        "git_sha": "a" * 40, "git_describe": "v1-1-gaaaaaaa", "dirty": False,
        "cmake_project_version": "1.2.3",
    }))
    session = tmp_path / "session.json"
    session.write_text(json.dumps({"engine_commit": "b" * 40}))
    _, manifest = packer.write_pack(
        session_id="mismatch", start=start, end=start + 10,
        sources={"session_manifest": session, "clock_sync": None}, logs=[],
        build_provenance=source, pack_root=tmp_path / "packs",
    )
    assert manifest["evidence"]["build_provenance"]["status"] == "engine_commit_mismatch"


def test_complete_pack_has_measured_clock_and_matching_build(tmp_path: Path) -> None:
    start = time.time() - 5
    end = time.time() + 5
    sha = "a" * 40
    contents = {
        "session_manifest": {"engine_commit": sha},
        "data_quality": {"status": "PARTIAL"},
        "reconciliation": {"reconciliation_status": "paper_local_only"},
        "clock_sync": {"captured_at_utc": datetime.now(timezone.utc).isoformat(),
                       "status": "measured", "offset_ms": 1.5},
    }
    sources = {}
    for name, content in contents.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(content))
        sources[name] = path
    metrics = tmp_path / "metrics.csv"
    metrics.write_text("orders,1\n")
    sources["metrics"] = metrics
    build = tmp_path / "build.json"
    build.write_text(json.dumps({"git_sha": sha, "git_describe": "v1", "dirty": False,
                                 "cmake_project_version": "1.2.3"}))
    log = tmp_path / "system.log"
    log.write_text("session ended\n")

    dest, manifest = packer.write_pack(session_id="complete", start=start, end=end,
                                       sources=sources, logs=[log], build_provenance=build,
                                       pack_root=tmp_path / "packs")
    assert manifest["complete"] is True  # artifact completeness is not a clean-data verdict
    assert manifest["evidence"]["build_provenance"]["git_sha"] == sha
    assert manifest["evidence"]["clock_sync"]["status"] == "present"
    again, repeated = packer.write_pack(session_id="complete", start=start, end=end + 60,
                                        sources={}, logs=[], pack_root=tmp_path / "packs")
    assert again == dest and repeated == manifest


def test_shared_jsonl_logs_are_scoped_and_redacted(tmp_path: Path) -> None:
    start = time.time() - 5
    log = tmp_path / "system.log"
    log.write_text("\n".join(json.dumps(row) for row in (
        {"ts_wall_ns": int((start - 10) * 1e9), "event": "old"},
        {"ts_wall_ns": int((start + 1) * 1e9), "event": "current"},
        {"ts_wall_ns": int((start + 2) * 1e9), "Authorization": "Bearer secret"},
    )) + "\n")
    dest, manifest = packer.write_pack(session_id="scoped", start=start, end=start + 5,
                                       sources={}, logs=[log], scope_jsonl_logs=True,
                                       pack_root=tmp_path / "packs")
    archived = (dest / manifest["evidence"]["logs"][0]["path"]).read_text()
    assert "current" in archived and "old" not in archived and "secret" not in archived
