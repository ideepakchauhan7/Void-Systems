#!/usr/bin/env python3
"""AMFI daily NAV history for NSE-listed fund units (MFT-230, A20 ETF discount).

AMFI's NAV history report serves one date per request, each row tagged with the
ISIN in force on that date (MFT-229). A NAV is published the evening of its own
date, so a study may use it from the next session only.

Only rows whose ISIN is listed in the same day's NSE bhavcopy are kept (about 350
of ~11,000 in 2026), one small CSV per day: scheme code, AMFI category header,
scheme name, ISIN, NAV. Fetched for exactly the days the bhavcopy archive holds.
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path
from typing import Iterator

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bhavcopy_backfill import DEFAULT_ROOT as BHAVCOPY_ROOT, USER_AGENT  # noqa: E402
from data.research.bhavcopy_backfill import parse as parse_bhavcopy, raw_path as bhavcopy_path, stored_days  # noqa: E402

DEFAULT_ROOT = Path("research/data/lake/reference/amfi_nav")
URL = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={d}&todt={d}"
FIELDS = ("scheme_code", "category", "name", "isin", "nav")


def day_path(root: Path, day: date) -> Path:
    return root / f"{day:%Y}" / f"nav_{day:%Y%m%d}.csv"


def parse(text: str) -> Iterator[dict]:
    """Rows of AMFI's history report, with the category header each sits under.
    Both ISIN columns (payout/growth and reinvestment) are emitted."""
    category = ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(";")
        if len(parts) == 1:
            if "Schemes" in line:
                category = line
            continue
        if len(parts) != 8 or not parts[0].isdigit():
            continue
        try:
            nav = float(parts[6])
        except ValueError:
            continue
        for isin in {parts[4].strip(), parts[5].strip()}:
            if isin.startswith("INF"):
                yield {"scheme_code": parts[0], "category": category, "name": parts[1].strip(),
                       "isin": isin, "nav": nav}


def fetch_text(day: date, timeout: int = 120, attempts: int = 3) -> str:
    request = urllib.request.Request(URL.format(d=f"{day:%d-%b-%Y}"), headers={"User-Agent": USER_AGENT})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", "replace")
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(5 * (attempt + 1))
    return ""


def listed_isins(day: date) -> set[str]:
    path = bhavcopy_path(BHAVCOPY_ROOT, day)
    return {r["isin"] for r in parse_bhavcopy(path.read_bytes(), day) if r["isin"].startswith("INF")}


def backfill(days: list[date], root: Path = DEFAULT_ROOT, rps: float = 1.0) -> tuple[int, int, list[date]]:
    fetched = cached = 0
    empty: list[date] = []
    for day in days:
        path = day_path(root, day)
        if path.exists():
            cached += 1
            continue
        listed = listed_isins(day)
        try:
            text = fetch_text(day)
        except OSError as exc:  # one dead day must not end a 2,800-day run; a rerun retries it
            print(f"{day}: {type(exc).__name__}: {exc}", flush=True)
            empty.append(day)
            continue
        rows = [r for r in parse(text) if r["isin"] in listed]
        if rows:
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer, FIELDS)
            writer.writeheader()
            writer.writerows(rows)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(buffer.getvalue())
            fetched += 1
        else:
            empty.append(day)
        time.sleep(1.0 / rps)
    return fetched, cached, empty


def load(root: Path, day: date) -> list[dict]:
    path = day_path(root, day)
    if not path.exists():
        return []
    return [dict(r, nav=float(r["nav"])) for r in csv.DictReader(path.open())]


def demo() -> None:
    sample = ("Scheme Code;Scheme Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;"
              "Net Asset Value;Date\n\nOpen Ended Schemes ( Other ETFs )\n\nNippon\n"
              "115728;GS Nifty BeES;;;INF732E01011;;846.9610;01-Jun-2015\n"
              "1;Bad NAV;;;INF000000001;;N.A.;01-Jun-2015\n")
    rows = list(parse(sample))
    assert rows == [{"scheme_code": "115728", "category": "Open Ended Schemes ( Other ETFs )",
                     "name": "GS Nifty BeES", "isin": "INF732E01011", "nav": 846.961}], rows
    assert URL.format(d=f"{date(2015, 6, 1):%d-%b-%Y}").endswith("frmdt=01-Jun-2015&todt=01-Jun-2015")
    print("amfi_nav_backfill demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2015, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--rps", type=float, default=1.0)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    days = [d for d in stored_days(BHAVCOPY_ROOT) if args.start <= d <= args.end]
    print(f"{len(days)} bhavcopy trading days {days[0]} .. {days[-1]}", flush=True)
    fetched, cached, empty = backfill(days, args.root, args.rps)
    print(f"fetched {fetched}, cached {cached}, empty {len(empty)}: {[str(d) for d in empty[:20]]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
