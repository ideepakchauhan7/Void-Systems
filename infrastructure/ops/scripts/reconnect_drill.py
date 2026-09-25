"""MFT-066 WebSocket reconnect drill.

Run DURING a live-feed paper session. Severs trading_firm's Upstox feed socket with
`sudo ss -K` (you type the sudo password), then watches the engine's own counters
until the feed reconnects and data flows again. Book state (/internal/positions,
/internal/orders, /internal/health) and /metrics are captured either side.

The report lands in intelligence/agents/reports/reconnect_drill/<ts>.json;
upstox_paper_validation.sh sets reconnect_test_passed only when a passing report
falls inside that session's window (and the session metrics agree).

    .venv/bin/python infrastructure/ops/scripts/reconnect_drill.py            # sever + measure
    .venv/bin/python infrastructure/ops/scripts/reconnect_drill.py --dry-run  # show the socket, sever nothing
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPORT_DIR = Path("intelligence/agents/reports/reconnect_drill")
COUNTERS = ("messages", "reconnects", "malformed_messages", "book_gaps", "stale_feed_events", "orders", "fills")


def parse_metrics(text: str) -> dict[str, int]:
    out = {}
    for name in COUNTERS:
        m = re.search(rf"^void_systems_{name}_total\s+(\d+)", text, re.MULTILINE)
        if m:
            out[name] = int(m.group(1))
    return out


def feed_socket(ss_output: str, pid: int) -> tuple[str, str] | None:
    """(local, peer) of the pid's busiest established :443 socket: the market-data websocket.

    `ss -tnpi` prints each socket on one line and its TCP info on the next.
    """
    best, best_rx = None, -1
    lines = ss_output.splitlines()
    for i, line in enumerate(lines):
        cols = line.split()
        if len(cols) < 5 or cols[0] != "ESTAB" or f"pid={pid}," not in line or not cols[4].endswith(":443"):
            continue
        info = lines[i + 1] if i + 1 < len(lines) else ""
        rx = int(m.group(1)) if (m := re.search(r"bytes_received:(\d+)", info)) else 0
        if rx > best_rx:
            best, best_rx = (cols[3], cols[4]), rx
    return best


def verdict(before: dict[str, int], at_reconnect: dict[str, int] | None, after: dict[str, int],
            resume_messages: int) -> dict:
    d = lambda k: after.get(k, 0) - before.get(k, 0)  # noqa: E731
    checks = {
        "reconnect_observed": at_reconnect is not None and d("reconnects") >= 1,
        "feed_resumed": at_reconnect is not None
        and after.get("messages", 0) - at_reconnect.get("messages", 0) >= resume_messages,
        "no_malformed_in_window": d("malformed_messages") == 0,
    }
    return {"passed": all(checks.values()), "checks": checks, "deltas": {k: d(k) for k in COUNTERS}}


def _get(base: str, path: str) -> str:
    with urllib.request.urlopen(base + path, timeout=3) as r:  # GETs need no secret (MFT-085)
        return r.read().decode()


def _state(base: str) -> dict:
    out = {"metrics": parse_metrics(_get(base, "/metrics"))}
    for path in ("/internal/health", "/internal/positions", "/internal/orders"):
        try:
            out[path.rsplit("/", 1)[1]] = json.loads(_get(base, path))
        except Exception as e:  # recorded, not fatal: counters decide the verdict
            out[path.rsplit("/", 1)[1]] = {"error": str(e)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=18081)
    ap.add_argument("--timeout-sec", type=int, default=180, help="wait this long for reconnect + resume")
    ap.add_argument("--resume-messages", type=int, default=100, help="messages after reconnect that count as resumed")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    base = f"http://127.0.0.1:{a.port}"

    pids = subprocess.run(["pgrep", "-x", "trading_firm"], capture_output=True, text=True).stdout.split()
    if len(pids) != 1:
        print(f"need exactly one running trading_firm, found {len(pids)}", file=sys.stderr)
        return 2
    pid = int(pids[0])
    sock = feed_socket(subprocess.run(["ss", "-tnpi"], capture_output=True, text=True).stdout, pid)
    if sock is None:
        print(f"no established :443 socket for trading_firm pid {pid}", file=sys.stderr)
        return 2
    local, peer = sock
    print(f"feed socket: {local} -> {peer} (pid {pid})")
    if a.dry_run:
        return 0

    before = _state(base)
    severed_at = datetime.now(timezone.utc)
    lport, (paddr, pport) = local.rsplit(":", 1)[1], peer.rsplit(":", 1)
    kill = ["sudo", "ss", "-K", "dst", paddr.strip("[]"), "dport", "=", f":{pport}", "sport", "=", f":{lport}"]
    print("severing:", " ".join(kill))
    subprocess.run(kill, check=True)

    at_reconnect, reconnected_at, deadline = None, None, time.monotonic() + a.timeout_sec
    while time.monotonic() < deadline:
        time.sleep(1)
        now = parse_metrics(_get(base, "/metrics"))
        if at_reconnect is None and now.get("reconnects", 0) > before["metrics"].get("reconnects", 0):
            at_reconnect, reconnected_at = now, datetime.now(timezone.utc)
        if at_reconnect and now.get("messages", 0) - at_reconnect.get("messages", 0) >= a.resume_messages:
            break
    after = _state(base)

    report = {
        "drill": "MFT-066 websocket reconnect",
        "pid": pid,
        "feed_socket": {"local": local, "peer": peer},
        "severed_at": severed_at.isoformat(),
        "reconnect_seen_at": reconnected_at.isoformat() if reconnected_at else None,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        **verdict(before["metrics"], at_reconnect, after["metrics"], a.resume_messages),
        "before": before,
        "after": after,
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"{severed_at:%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{'PASSED' if report['passed'] else 'FAILED'} {report['checks']} -> {path}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
