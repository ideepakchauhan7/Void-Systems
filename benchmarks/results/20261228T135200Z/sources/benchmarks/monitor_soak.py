"""Read only the private soak heartbeat; never query an operational control API."""
import json
from pathlib import Path
import sys
import time

out = Path(sys.argv[1]).resolve()
heartbeat = out / "soak/heartbeat"
result = out / "soak/result.json"
started = time.monotonic()
with (out / "soak_heartbeat_samples.jsonl").open("a", buffering=1) as log:
    while time.monotonic() - started < 1900:
        wall = time.time_ns()
        stamp = int(heartbeat.read_text().strip()) if heartbeat.exists() else None
        record = {"observed_wall_ns": wall, "heartbeat_wall_ns": stamp,
                  "age_ns": wall - stamp if stamp else None,
                  "completed": result.exists()}
        log.write(json.dumps(record, sort_keys=True) + "\n")
        if result.exists():
            break
        time.sleep(30)
