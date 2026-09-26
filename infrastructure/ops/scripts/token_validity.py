#!/usr/bin/env python3
"""MFT-067: was the Upstox token valid through this paper session? Measured, not declared.

True only when both hold:
  * the token's own `exp` claim is after the session's end. Only the claim is read;
    the token is never printed, logged or written;
  * no authentication failure (HTTP 401/403, or Upstox's invalid-token code) inside the
    session: in the structured logs within the session window, and anywhere in the
    session's own engine output. The feed reports the rejection reason ONLY on stdout
    (`[FEED] attempt N error: ...`); system.log records just `feed_disconnect`
    (found by the MFT-067 drill, 2026-09-26).

Prints `true` or `false` for upstox_paper_validation.sh, with the reason on stderr.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path

AUTH_MARKERS = ("HTTP 401", "HTTP 403", "UDAPI100050")  # UDAPI100050: Upstox "Invalid token used to access API"


def token_exp(token: str) -> int | None:
    """The JWT `exp` claim in epoch seconds, or None if the token carries none."""
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        return int(claims["exp"])
    except (ValueError, KeyError, TypeError):
        return None


def auth_failures(log_dir: Path, since_ns: int, until_ns: int, also: list[Path] = ()) -> int:
    count = 0
    for path in also:  # per-session files: every line is inside the session
        if path.is_file():
            count += sum(1 for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()
                         if any(m in line for m in AUTH_MARKERS))
    for name in ("system.log", "errors.log"):
        path = log_dir / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if since_ns <= int(row.get("ts_wall_ns", 0)) <= until_ns and any(m in line for m in AUTH_MARKERS):
                count += 1
    return count


def valid_through_session(token: str, session_start: int, session_end: int, log_dir: Path,
                          also: list[Path] = ()) -> tuple[bool, str]:
    exp = token_exp(token)
    if exp is None:
        return False, "token has no readable exp claim"
    if exp <= session_end:
        return False, f"token expired before the session ended (exp {exp} <= end {session_end})"
    failures = auth_failures(log_dir, session_start * 10**9, session_end * 10**9, also)
    if failures:
        return False, f"{failures} authentication failure(s) logged during the session"
    return True, f"exp {exp} is after the session end {session_end}; no authentication failure logged"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--session-start", type=int, required=True, help="epoch seconds")
    parser.add_argument("--session-end", type=int, required=True, help="epoch seconds")
    parser.add_argument("--log-dir", type=Path, required=True)
    parser.add_argument("--also", type=Path, action="append", default=[],
                        help="a per-session file to scan whole, e.g. the engine's stdout")
    args = parser.parse_args()
    ok, reason = valid_through_session(os.environ.get("UPSTOX_ACCESS_TOKEN", ""), args.session_start,
                                       args.session_end, args.log_dir, args.also)
    print("true" if ok else "false")
    print(f"token_valid_through_session={str(ok).lower()}: {reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
