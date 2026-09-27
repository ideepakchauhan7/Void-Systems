"""Capture a measured, synchronized clock offset for a paper session."""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def _run(*args: str) -> str | None:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def capture_clock_sync() -> dict[str, str | float | None]:
    """Read the host NTP daemon now; never infer an offset from sync status alone."""
    offset_ms = None
    source = None

    if (_run("timedatectl", "show", "-p", "NTPSynchronized", "--value") or "").strip() == "yes":
        status = _run("timedatectl", "timesync-status") or ""
        leap = re.search(r"(?im)^\s*Leap:\s*normal\s*$", status)
        offset = re.search(r"(?im)^\s*Offset:\s*([+-]?\d+(?:\.\d+)?)\s*(ns|us|µs|ms|s)\s*$", status)
        if leap and offset:
            offset_ms = float(offset[1]) * {"ns": 1e-6, "us": 1e-3, "µs": 1e-3, "ms": 1, "s": 1000}[offset[2]]
            source = "timedatectl timesync-status"

    if offset_ms is None:
        status = _run("chronyc", "tracking") or ""
        leap = re.search(r"(?im)^\s*Leap status\s*:\s*Normal\s*$", status)
        offset = re.search(r"(?im)^\s*Last offset\s*:\s*([+-]?\d+(?:\.\d+)?)\s+seconds\s*$", status)
        if leap and offset:
            offset_ms = float(offset[1]) * 1000
            source = "chronyc tracking"

    if offset_ms is not None and not math.isfinite(offset_ms):
        offset_ms = None
        source = None

    return {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "measured" if offset_ms is not None else "unknown",
        "offset_ms": offset_ms,
        "source": source,
        "error": None if offset_ms is not None else "no synchronized NTP offset available",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(capture_clock_sync(), indent=2) + "\n", encoding="utf-8")
