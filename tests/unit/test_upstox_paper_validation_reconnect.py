"""MFT-144: upstox_paper_validation.sh must measure reconnect_test_passed, never default it.

Runs the real script with stub binaries: a fake trading_firm writes the metrics
snapshot a session would, so only the manifest logic is under test.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "infrastructure/ops/scripts/upstox_paper_validation.sh"


def _session(tmp_path: Path, reconnects: int, malformed: int, env_override: str | None = None) -> tuple[dict, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "trading_firm").write_text(
        "#!/usr/bin/env bash\n"
        f'printf "messages,10\\norders,1\\nfills,1\\nreconnects,{reconnects}\\nmalformed_messages,{malformed}\\n"'
        ' > "${VOID_SYSTEMS_METRICS_PATH}"\n'
    )
    (bin_dir / "prod_core_tests").write_text("#!/usr/bin/env bash\nexit 0\n")
    for stub in bin_dir.iterdir():
        stub.chmod(0o755)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "stub"],
        check=True,
    )

    env = {k: v for k, v in os.environ.items() if not k.startswith(("UPSTOX_", "VOID_SYSTEMS_"))}
    env.update(
        UPSTOX_ACCESS_TOKEN="stub",
        UPSTOX_WAIT_FOR_MARKET="false",
        UPSTOX_PAPER_SESSIONS="1",
        UPSTOX_PAPER_SESSION_SECONDS="1",
        VOID_SYSTEMS_BIN_DIR=str(bin_dir),
        VOID_SYSTEMS_TEST_DIR=str(repo),
    )
    if env_override is not None:
        env["UPSTOX_RECONNECT_TEST_PASSED"] = env_override
    work = tmp_path / "work"
    work.mkdir()
    run = subprocess.run(["bash", str(SCRIPT)], cwd=work, env=env, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    manifest = work / "runtime/upstox_paper_validation_sessions.jsonl"
    return json.loads(manifest.read_text().strip()), run.stderr


def test_no_reconnect_records_false_even_when_the_operator_exports_true(tmp_path: Path) -> None:
    record, stderr = _session(tmp_path, reconnects=0, malformed=0, env_override="true")
    assert record["reconnect_test_passed"] is False
    assert "ignoring UPSTOX_RECONNECT_TEST_PASSED" in stderr


@pytest.mark.parametrize(("malformed", "expected"), [(0, True), (1, False)])
def test_an_observed_reconnect_passes_only_without_malformed_messages(
    tmp_path: Path, malformed: int, expected: bool
) -> None:
    record, _ = _session(tmp_path, reconnects=2, malformed=malformed)
    assert record["reconnect_test_passed"] is expected
