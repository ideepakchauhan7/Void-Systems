from __future__ import annotations

import hashlib
import json
import re
import secrets
import subprocess
from datetime import datetime, timezone
from pathlib import Path


RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class RunStore:
    def __init__(self, root: Path, run_id: str, repo_root: Path, config_path: Path) -> None:
        if not RUN_ID_RE.fullmatch(run_id):
            raise ValueError("run ID must contain only letters, digits, underscore or hyphen")
        self.path = root / run_id
        self.path.mkdir(parents=True, exist_ok=False)
        try:
            commit = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True,
                text=True, check=False, timeout=2,
            ).stdout.strip()
            dirty_result = subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=normal"],
                cwd=repo_root, capture_output=True, text=True, check=False, timeout=5,
            )
            dirty = bool(dirty_result.stdout) if dirty_result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            commit = ""
            dirty = None
        self.started = {
            "run_id": run_id,
            "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "git_commit": commit or None,
            "git_dirty": dirty,
            "config_sha256": sha256_file(config_path),
        }
        (self.path / "started.json").write_text(json.dumps(self.started, indent=2) + "\n", encoding="utf-8")
        self.event("started", "RUNNING")

    def event(self, name: str, status: str) -> None:
        row = {"ts_utc": datetime.now(timezone.utc).isoformat(), "event": name, "status": status}
        with (self.path / "events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, separators=(",", ":")) + "\n")

    def finish(self, command: tuple[str, ...], payload: dict) -> Path:
        self.event("finished", str(payload["status"]))
        manifest = {**self.started, "command": " ".join(command), "result": payload}
        target = self.path / "manifest.json"
        with target.open("x", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2, sort_keys=True, ensure_ascii=False)
            handle.write("\n")
        return target
