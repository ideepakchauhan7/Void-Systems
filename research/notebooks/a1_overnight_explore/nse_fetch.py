"""A1 exploration: fetch NSE board meetings and corporate announcements, 2015-09 -> 2023-12.

Resumable: one JSON file per window under research/data/lake/reference/<feed>/raw/; an
existing file is skipped. Reuses earnings_calendar.Client (cookie-warmed, ~0.5 req/s) and
re-warms it after an error. Exploration support only -- no study reads these files.

    PYTHONPATH=research .venv/bin/python research/notebooks/a1_overnight_explore/nse_fetch.py [--workers N]
"""
import argparse
import json
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from data.research.earnings_calendar import Client

START, END = date(2015, 9, 1), date(2023, 12, 31)   # exploration default; --start/--end override
ROOT = Path("research/data/lake/reference")
FEEDS = {
    # board meetings are filed days ahead, so weekly windows stay small
    "nse_board_meetings": (7, "https://www.nseindia.com/api/corporate-board-meetings?index=equities"
                              "&from_date={f}&to_date={t}"),
    # ~120 announcements a day: one day per request so no window can hit a row cap
    "nse_announcements": (1, "https://www.nseindia.com/api/corporate-announcements?index=equities"
                             "&from_date={f}&to_date={t}"),
}


def windows(step: int, start: date = START, end: date = END):
    day = start
    while day <= end:
        last = min(day + timedelta(days=step - 1), end)
        yield day, last
        day = last + timedelta(days=1)


BLOCKED = threading.Event()   # set on HTTP 403/429: NSE is pushing back, so every worker stops


def worker(name: str, todo: list, out: Path, url: str, counter: dict, lock: threading.Lock) -> None:
    client = Client(rps=0.5)
    for f, t in todo:
        if BLOCKED.is_set():
            return
        path = out / f"{f:%Y%m%d}_{t:%Y%m%d}.json"
        for attempt in range(3):
            try:
                rows = client.get_json(url.format(f=f"{f:%d-%m-%Y}", t=f"{t:%d-%m-%Y}"))
                path.write_text(json.dumps(rows))
                break
            except Exception as exc:  # NSE drops cookies and throttles; back off, re-warm
                print(f"  [{name}] {path.name} attempt {attempt + 1}: {type(exc).__name__} {str(exc)[:80]}", flush=True)
                if getattr(exc, "code", None) in (403, 429):
                    BLOCKED.set()
                    print(f"  [{name}] HTTP {exc.code}: stopping all workers", flush=True)
                    return
                time.sleep(10 * (attempt + 1))
                client = Client(rps=0.5)
        else:
            with lock:
                counter["failed"] += 1
        with lock:
            counter["done"] += 1
            if counter["done"] % 100 == 0:
                print(f"  {counter['done']}/{counter['total']} done, {counter['failed']} failed", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--feed", choices=sorted(FEEDS), action="append", help="default: every feed")
    ap.add_argument("--start", type=date.fromisoformat, default=START)
    ap.add_argument("--end", type=date.fromisoformat, default=END)
    args = ap.parse_args()
    for feed, (step, url) in FEEDS.items():
        if args.feed and feed not in args.feed:
            continue
        out = ROOT / feed / "raw"
        out.mkdir(parents=True, exist_ok=True)
        todo = [(f, t) for f, t in windows(step, args.start, args.end) if not (out / f"{f:%Y%m%d}_{t:%Y%m%d}.json").exists()]
        print(f"{feed}: {len(todo)} windows to fetch with {args.workers} worker(s)", flush=True)
        if not todo:
            continue
        counter, lock = {"done": 0, "failed": 0, "total": len(todo)}, threading.Lock()
        threads = [threading.Thread(target=worker, args=(f"w{i}", todo[i::args.workers], out, url, counter, lock))
                   for i in range(args.workers)]
        for i, th in enumerate(threads):
            th.start()
            time.sleep(5)                    # stagger the cookie warm-ups
        for th in threads:
            th.join()
        state = "STOPPED: NSE blocked (403/429)" if BLOCKED.is_set() else "finished"
        print(f"{feed}: {state}, {counter['done']} done, {counter['failed']} windows failed (re-run to retry)", flush=True)
        if BLOCKED.is_set():
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
