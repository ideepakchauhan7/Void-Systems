"""MFT-144/MFT-066: reconnect_test_passed is measured, never defaulted.

Runs the real upstox_paper_validation.sh with stub binaries: a fake trading_firm
writes the metrics snapshot a session would (and, optionally, the report
reconnect_drill.py would write mid-session), so only the manifest logic is under test.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "infrastructure/ops/scripts"))
import reconnect_drill  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infrastructure/ops/scripts/upstox_paper_validation.sh"


def _session(
    tmp_path: Path, reconnects: int, malformed: int, env_override: str | None = None, drill: bool | None = None,
    replay_exit: int | None = None, token: str = "stub", extra_env: dict | None = None,
) -> tuple[dict, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "trading_firm").write_text(
        "#!/usr/bin/env bash\n"
        f'printf "messages,10\\norders,1\\nfills,1\\nreconnects,{reconnects}\\nmalformed_messages,{malformed}\\n"'
        ' > "${VOID_SYSTEMS_METRICS_PATH}"\n'
        + (
            ""
            if drill is None
            else "mkdir -p intelligence/agents/reports/reconnect_drill\n"
            f'echo "{{\\"passed\\": {str(drill).lower()}, \\"severed_at\\": \\"$(date -u -Iseconds)\\"}}"'
            " > intelligence/agents/reports/reconnect_drill/stub.json\n"
        )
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
        UPSTOX_ACCESS_TOKEN=token,
        UPSTOX_WAIT_FOR_MARKET="false",
        UPSTOX_PAPER_SESSIONS="1",
        UPSTOX_PAPER_SESSION_SECONDS="1",
        VOID_SYSTEMS_BIN_DIR=str(bin_dir),
        VOID_SYSTEMS_TEST_DIR=str(repo),
    )
    if env_override is not None:
        env["UPSTOX_RECONNECT_TEST_PASSED"] = env_override
    env.update(extra_env or {})
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    (work / ".venv/bin").mkdir(parents=True)
    (work / ".venv/bin/python").symlink_to(sys.executable)  # the script calls .venv/bin/python
    # The per-session evidence helpers the script runs from the repo root. The
    # clock reading is real; the evidence pack is stubbed because this stub
    # session has no DQ or reconciliation artifacts (tested in its own file).
    scripts = work / "infrastructure/ops/scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "clock_sync_evidence.py").symlink_to(ROOT / "infrastructure/ops/scripts/clock_sync_evidence.py")
    (scripts / "session_evidence_pack.py").write_text("import sys\nsys.exit(0)\n")
    if replay_exit is not None:  # MFT-143: a basket_replay session, scored by a stub report
        (work / "sessions/s1").mkdir(parents=True)
        (work / "sessions/s1/config.json").write_text(json.dumps({"active_strategy": "basket_replay"}))
        env["VOID_SYSTEMS_CONFIG"] = str(work / "sessions/s1/config.json")
        stub = work / "infrastructure/ops/scripts/basket_replay.py"
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text(f"import sys\nprint(sys.argv[1:])\nsys.exit({replay_exit})\n")
    run = subprocess.run(["bash", str(SCRIPT)], cwd=work, env=env, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    manifest = work / "runtime/upstox_paper_validation_sessions.jsonl"
    return json.loads(manifest.read_text().strip()), run.stderr


def test_no_reconnect_records_false_even_when_the_operator_exports_true(tmp_path: Path) -> None:
    record, stderr = _session(tmp_path, reconnects=0, malformed=0, env_override="true")
    assert record["reconnect_test_passed"] is False
    assert "ignoring UPSTOX_RECONNECT_TEST_PASSED" in stderr


@pytest.mark.parametrize(
    ("drill", "malformed", "expected"),
    [(True, 0, True), (None, 0, False), (False, 0, False), (True, 1, False)],
)
def test_a_reconnect_passes_only_with_a_passing_drill_and_no_malformed_messages(
    tmp_path: Path, drill: bool | None, malformed: int, expected: bool
) -> None:
    record, _ = _session(tmp_path, reconnects=2, malformed=malformed, drill=drill)
    assert record["reconnect_test_passed"] is expected


SS = """State Recv-Q Send-Q Local Address:Port Peer Address:Port Process
ESTAB 0 0 10.0.0.2:50001 1.2.3.4:443 users:(("trading_firm",pid=77,fd=9))
\t cubic bytes_sent:10 bytes_received:500
ESTAB 0 0 10.0.0.2:50002 5.6.7.8:443 users:(("trading_firm",pid=77,fd=10))
\t cubic bytes_sent:10 bytes_received:90000
ESTAB 0 0 10.0.0.2:50003 5.6.7.8:443 users:(("other",pid=78,fd=3))
\t cubic bytes_received:999999
"""


def test_the_drill_picks_the_engines_busiest_443_socket() -> None:
    assert reconnect_drill.feed_socket(SS, 77) == ("10.0.0.2:50002", "5.6.7.8:443")
    assert reconnect_drill.feed_socket(SS, 99) is None


def test_the_drill_verdict_needs_reconnect_resume_and_no_malformed() -> None:
    before = {"messages": 100, "reconnects": 0, "malformed_messages": 0}
    at = {"messages": 105, "reconnects": 1, "malformed_messages": 0}
    ok = {"messages": 300, "reconnects": 1, "malformed_messages": 0}
    assert reconnect_drill.verdict(before, at, ok, 100)["passed"] is True
    assert reconnect_drill.verdict(before, None, ok, 100)["checks"]["reconnect_observed"] is False
    assert reconnect_drill.verdict(before, at, {**ok, "messages": 150}, 100)["checks"]["feed_resumed"] is False
    assert reconnect_drill.verdict(before, at, {**ok, "malformed_messages": 1}, 100)["passed"] is False


@pytest.mark.parametrize(("replay_exit", "clean"), [(0, True), (1, False)])
def test_a_basket_replay_session_records_its_score(tmp_path: Path, replay_exit: int, clean: bool) -> None:
    record, _ = _session(tmp_path, reconnects=0, malformed=0, replay_exit=replay_exit)
    assert record["basket_replay"] is True
    assert record["basket_replay_clean"] is clean
    assert record["basket_replay_report"].endswith("sessions/s1/basket_replay_report.json")


def test_other_sessions_carry_no_replay_fields(tmp_path: Path) -> None:
    record, _ = _session(tmp_path, reconnects=0, malformed=0)
    assert "basket_replay" not in record


def test_token_validity_is_measured_not_declared(tmp_path: Path) -> None:
    """MFT-067: an unreadable token is false even when the operator declares true."""
    import base64
    import shutil

    def jwt(exp: int) -> str:
        b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
        return f"{b64({'alg': 'HS256'})}.{b64({'exp': exp})}.sig"

    def run(case: str, token: str, declared: str | None = None) -> tuple[dict, str]:
        base = tmp_path / case
        base.mkdir()
        (base / "work/infrastructure/ops/scripts").mkdir(parents=True)
        shutil.copy(ROOT / "infrastructure/ops/scripts/token_validity.py", base / "work/infrastructure/ops/scripts/")
        extra = {"UPSTOX_TOKEN_REFRESH_TEST_PASSED": declared} if declared is not None else {}
        return _session(base, reconnects=0, malformed=0, token=token, extra_env=extra)

    record, stderr = run("declared", "stub", declared="true")
    assert record["token_valid_through_session"] is False and "token_refresh_test_passed" not in record
    assert "ignoring UPSTOX_TOKEN_REFRESH_TEST_PASSED" in stderr
    record, _ = run("valid", jwt(4_102_444_800))  # year 2100
    assert record["token_valid_through_session"] is True
    record, _ = run("expired", jwt(1))
    assert record["token_valid_through_session"] is False
