from __future__ import annotations

import base64
import json
from pathlib import Path

from ops.scripts.token_expiry_drill import evaluate, fake_expired_token
from ops.scripts.token_validity import token_exp, valid_through_session


def _jwt(exp: int) -> str:
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{b64({'alg': 'HS256'})}.{b64({'sub': 'X', 'exp': exp})}.sig"


def _logs(tmp: Path, rows: list[dict]) -> Path:
    (tmp / "logs").mkdir(parents=True, exist_ok=True)
    (tmp / "logs" / "system.log").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return tmp / "logs"


def test_exp_is_read_from_the_claims_only() -> None:
    assert token_exp(_jwt(1_790_000_000)) == 1_790_000_000
    assert token_exp("not-a-jwt") is None
    assert token_exp("a.b.c") is None


def test_valid_only_when_exp_outlives_the_session_and_no_auth_failure(tmp_path: Path) -> None:
    start, end = 1_000, 23_500
    clean = _logs(tmp_path / "clean", [{"ts_wall_ns": 5_000 * 10**9, "event": "upstox_feed_connecting"}])
    assert valid_through_session(_jwt(end + 1), start, end, clean)[0] is True
    assert valid_through_session(_jwt(end), start, end, clean)[0] is False       # dies at the close
    assert valid_through_session("opaque", start, end, clean)[0] is False        # unreadable: fail closed
    refused = _logs(tmp_path / "refused", [{"ts_wall_ns": 5_000 * 10**9, "event": "upstox_feed_error",
                                            "error": "Upstox market-data authorize failed: HTTP 401 UDAPI100050"}])
    assert valid_through_session(_jwt(end + 1), start, end, refused)[0] is False
    out = tmp_path / "session.out"  # the feed's rejection reason is on stdout only
    out.write_text("[FEED] attempt 1 error: Upstox market-data authorize failed: HTTP 401 UDAPI100050\n")
    assert valid_through_session(_jwt(end + 1), start, end, clean)[0] is True
    assert valid_through_session(_jwt(end + 1), start, end, clean, [out])[0] is False
    earlier = _logs(tmp_path / "earlier", [{"ts_wall_ns": 10 * 10**9, "event": "upstox_feed_error",
                                            "error": "HTTP 401"}])                # before this session: not counted
    assert valid_through_session(_jwt(end + 1), start, end, earlier)[0] is True


def test_the_drill_passes_only_when_the_engine_failed_safe(tmp_path: Path) -> None:
    fake = fake_expired_token()
    assert token_exp(fake) == 1  # expired, and made up by the drill
    run = tmp_path / "run"
    _logs(run, [{"ts_wall_ns": 1, "event": "feed_disconnect"}])  # as the real engine logs it
    (run / "engine.out").write_text("[FEED] attempt 1 error: authorize failed: HTTP 401\n")
    (run / "metrics.csv").write_text("metric,value\norders,0\n")
    assert evaluate(run, 0, fake, "REALTOKEN")["passed"] is True
    (run / "engine.out").write_text(f"Authorization: Bearer {fake}\n")               # a leaked token
    leaked = evaluate(run, 0, fake, "REALTOKEN")
    assert leaked["passed"] is False and leaked["checks"]["fake_token_in_no_file"] is False
    (run / "engine.out").write_text("[FEED] attempt 1 error: authorize failed: HTTP 401\n")
    (run / "metrics.csv").write_text("metric,value\norders,3\n")
    assert evaluate(run, 0, fake, "REALTOKEN")["checks"]["no_order_submitted"] is False
    (run / "metrics.csv").write_text("metric,value\norders,0\n")
    assert evaluate(run, -11, fake, "REALTOKEN")["checks"]["engine_exited_without_crash"] is False
