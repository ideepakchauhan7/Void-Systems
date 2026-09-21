from __future__ import annotations

import gzip
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import run_command


class LogManagementAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("log_management_agent", 24 * 60 * 60, market_hours_only=False)

    async def run_once(self) -> None:
        if os.getenv("AGENT_TEST_MODE") == "true":
            size_bytes = sum(
                p.stat().st_size
                for root in (Path("logs"), Path("void-systems/intelligence/agents/logs"), Path("void-systems/core/logging"))
                if root.exists()
                for p in root.rglob("*")
                if p.is_file()
            )
            self.log("INFO", "log_management_test_mode", total_log_gb=size_bytes / 1024 ** 3)
            return
        now = time.time()
        roots = [Path("logs"), Path("void-systems/intelligence/agents/logs"), Path("void-systems/core/logging")]
        compressed = archived = deleted = 0
        freed = 0
        for root in roots:
            if not root.exists():
                continue
            for path in root.rglob("*.log"):
                if path.stat().st_mtime < now - 86400 and not path.name.endswith(".gz"):
                    gz_path = path.with_suffix(path.suffix + ".gz")
                    with path.open("rb") as src, gzip.open(gz_path, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    freed += path.stat().st_size
                    path.unlink()
                    compressed += 1
            for path in root.rglob("*.gz"):
                age = now - path.stat().st_mtime
                if age > 7 * 86400:
                    archived += self._archive(path)
                if age > 90 * 86400:
                    freed += path.stat().st_size
                    path.unlink(missing_ok=True)
                    deleted += 1
        size_bytes = sum(p.stat().st_size for r in roots if r.exists() for p in r.rglob("*") if p.is_file())
        if size_bytes > 20 * 1024 ** 3:
            await self.alert(f"log directories exceed 20GB: {size_bytes / 1024 ** 3:.2f}GB", "WARNING")
        self.log("INFO", "log_management", files_compressed=compressed, files_archived=archived,
                 files_deleted=deleted, disk_freed_mb=freed / 1024 ** 2, total_log_gb=size_bytes / 1024 ** 3)

    def _archive(self, path: Path) -> int:
        s3_uri = os.getenv("VOID_SYSTEMS_BACKUP_S3_URI", "")
        if s3_uri:
            rc, _, _ = run_command(["aws", "s3", "cp", str(path), f"{s3_uri.rstrip('/')}/{path.name}"], timeout=60)
            return 1 if rc == 0 else 0
        remote = os.getenv("VOID_SYSTEMS_BACKUP_GDRIVE_REMOTE", "")
        if remote:
            rc, _, _ = run_command(["rclone", "copy", str(path), remote], timeout=60)
            return 1 if rc == 0 else 0
        return 0


if __name__ == "__main__":
    run_agent_cli(LogManagementAgent())
