from __future__ import annotations

import json
import math
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")


def read_json(path: str | Path, default: Any = None) -> Any:
    p = Path(path)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: str | Path, data: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


def append_jsonl(path: str | Path, data: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(data, separators=(",", ":")) + "\n")


def run_command(cmd: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, check=False)
        return proc.returncode, proc.stdout, proc.stderr
    except Exception as exc:
        return 127, "", str(exc)


def pctile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(v for v in values if math.isfinite(v))
    if not values:
        return 0.0
    idx = min(len(values) - 1, max(0, int((len(values) - 1) * p)))
    return values[idx]


def current_ist_hhmm() -> int:
    now = datetime.now(IST)
    return now.hour * 100 + now.minute


def token_from_env() -> str:
    return os.getenv("UPSTOX_ACCESS_TOKEN") or os.getenv("UPSTOX_SANDBOX_ACCESS_TOKEN") or ""
