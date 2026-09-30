#!/usr/bin/env python3
"""NSE security-wise delivery position (MFT-195, A19 delivery accumulation).

One file per trading day, `archives/equities/mto/MTO_DDMMYYYY.DAT`, published
after the close of that day, so a value is usable from the next session. It is
not in the bhavcopy archive (neither the old CM nor the UDiFF format carries
delivery). Fetched for exactly the days the bhavcopy archive holds, with that
backfill's own fetch and pacing (MFT-194 probed 2010-01-04 .. 2026-09-29).

Record type 20 rows: sr, symbol, series, traded quantity, deliverable quantity,
delivery %. The file carries no ISIN; `delivery_study` maps symbol to entity
through the same day's bhavcopy.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path
from typing import Iterator

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bhavcopy_backfill import ARCHIVE, DEFAULT_ROOT as BHAVCOPY_ROOT, fetch, stored_days  # noqa: E402

DEFAULT_ROOT = Path("research/data/lake/reference/delivery")


def mto_url(day: date) -> str:
    return f"{ARCHIVE}/archives/equities/mto/MTO_{day:%d%m%Y}.DAT"


def raw_path(root: Path, day: date) -> Path:
    return root / "raw" / f"{day:%Y}" / f"MTO_{day:%d%m%Y}.DAT"


def parse(payload: bytes, series: tuple[str, ...] = ("EQ", "BE", "BZ")) -> Iterator[dict]:
    """Type-20 rows of the given series: symbol, traded and deliverable quantity."""
    for line in payload.decode("latin-1").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 6 or parts[0] != "20" or parts[3] not in series:
            continue
        try:
            traded, delivered = float(parts[4]), float(parts[5])
        except ValueError:
            continue
        yield {"symbol": parts[2], "series": parts[3], "traded": traded, "delivered": delivered}


def backfill(days: list[date], root: Path = DEFAULT_ROOT, rps: float = 2.0) -> tuple[int, int, list[date]]:
    fetched = cached = 0
    missing: list[date] = []
    for day in days:
        path = raw_path(root, day)
        if path.exists():
            cached += 1
            continue
        payload = fetch(mto_url(day))
        if payload and payload.startswith(b"Security Wise Delivery"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            fetched += 1
        else:
            missing.append(day)
        time.sleep(1.0 / rps)
    return fetched, cached, missing


def demo() -> None:
    sample = (b"Security Wise Delivery Position\n10,MTO,04012010,1,1\nRecord Type,Sr No,...\n"
              b"20,1,20MICRONS,EQ,36282,22411,61.77\n20,2,XBOND,GC,20,0,0.00\n")
    rows = list(parse(sample))
    assert rows == [{"symbol": "20MICRONS", "series": "EQ", "traded": 36282.0, "delivered": 22411.0}], rows
    assert mto_url(date(2010, 1, 4)).endswith("/mto/MTO_04012010.DAT")
    print("delivery_backfill demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2015, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--rps", type=float, default=2.0)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    days = [d for d in stored_days(BHAVCOPY_ROOT) if args.start <= d <= args.end]
    print(f"{len(days)} bhavcopy trading days {days[0]} .. {days[-1]}", flush=True)
    fetched, cached, missing = backfill(days, args.root, args.rps)
    print(f"fetched {fetched}, cached {cached}, missing {len(missing)}: {[str(d) for d in missing[:20]]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
