#!/usr/bin/env python3
"""NSE quarterly-results announcement dates -- the data A8 (PEAD) needs.

Post-earnings-announcement drift is the strongest hypothesis this desk has not
tested, and the only one that breaks the sample-size wall. A2 died partly because
128 monthly rebalances can never reach MIN_OBSERVATIONS = 100; earnings are an
EVENT, and the event count here is roughly 75,000.

Scoped 2026-09-04. What the endpoint gives, measured rather than assumed:

    2016Q1   1,972 rows    767 lake names    933 distinct events
    2020Q1   3,007 rows    963 lake names  1,813 distinct events
    2024Q1   3,482 rows  1,304 lake names  2,309 distinct events

    broadCastDate  100% populated in every year tested, WITH a timestamp
    isin           100% populated
    exchdisstime   100% in 2016 and 2020, 72% in 2024

`broadCastDate` carrying a time ('23-Mar-2016 17:49:41') is what makes PEAD
tractable: an announcement after the 15:30 close is traded from the NEXT open,
and getting that wrong by one session in a drift study puts the entire event-day
return on the wrong side of the entry. `exchdisstime` is the better field where
present, but it thins out, so `broadCastDate` is the primary.

`isin` joins straight onto the lake's NSE_EQ_<ISIN> directory names, so there is
no symbol-mapping step and no chance of a rename silently dropping a company.

TWO ACCESS DETAILS THAT COST TIME

NSE rejects a bare request. It needs a browser user agent AND cookies from a
prior page visit, so the session is warmed against the site root and the relevant
listing page first. The warm request itself returns 403 and that is fine -- the
cookies are set regardless, which is why the warm-up ignores its own status.

Written directly against the endpoint rather than through one of the community
wrappers, per the repo rule on third-party dependencies.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.request
from dataclasses import asdict, dataclass
from datetime import date, datetime, time as clock, timedelta
from pathlib import Path
from typing import Any, Iterable, Iterator

BASE = "https://www.nseindia.com/api/corporates-financial-results"
WARM_URLS = (
    "https://www.nseindia.com/",
    "https://www.nseindia.com/companies-listing/corporate-filings-financial-results",
)
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0.0.0 Safari/537.36")

# NSE's close. An announcement at or after this is not tradable until the next
# session's open, which is what decides the event day.
SESSION_CLOSE = clock(15, 30)

# The calendar is a working cache, not committed evidence: it is regenerable
# from the endpoint by `python3 -m data.research.earnings_calendar --backfill`,
# which is why it lives beside the candle lake rather than in research/data/universe/.
DEFAULT_CALENDAR_ROOT = Path("research/data/lake/reference/earnings")

# The daily lake starts 2015-09. A quarter of run-up is fetched before it so an
# event that lands in the first weeks still has its pre-event window.
DEFAULT_START = date(2015, 6, 1)


@dataclass(frozen=True)
class Announcement:
    """One company's results filing, reduced to what a drift study needs."""

    isin: str
    symbol: str
    announced_at: datetime
    period_end: str
    consolidated: bool

    @property
    def tradable_from_next_session(self) -> bool:
        """True when the filing landed at or after the close, so the first
        tradable price is the NEXT session's open rather than this one's.

        Getting this wrong by one session puts the whole event-day return on the
        wrong side of the entry, which for a drift study is the difference
        between measuring the drift and measuring the jump.
        """
        return self.announced_at.time() >= SESSION_CLOSE


def parse_announced_at(value: str) -> datetime | None:
    """NSE stamps these as '23-Mar-2016 17:49:41', occasionally without a time."""
    text = (value or "").strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def to_announcements(rows: Iterable[dict[str, Any]]) -> list[Announcement]:
    """Rows to announcements, dropping anything without the fields a study needs.

    A row missing its ISIN or its broadcast timestamp cannot be placed against a
    price series, so it is dropped rather than defaulted -- an event on an unknown
    date is worse than no event.
    """
    out: list[Announcement] = []
    for row in rows:
        isin = str(row.get("isin") or "").strip()
        announced = parse_announced_at(str(row.get("broadCastDate") or ""))
        if not isin or announced is None:
            continue
        out.append(Announcement(
            isin=isin,
            symbol=str(row.get("symbol") or "").strip(),
            announced_at=announced,
            period_end=str(row.get("toDate") or "").strip(),
            consolidated=str(row.get("consolidated") or "").lower().startswith("consolidated"),
        ))
    return out


def deduplicate(announcements: Iterable[Announcement]) -> list[Announcement]:
    """One event per (company, period), keeping the EARLIEST filing.

    A company files standalone and consolidated results for the same quarter, and
    may file a revision later. The market learns the number when the first of them
    is disseminated, so the earliest is the event; keeping the latest would date
    the news after the price had already moved and understate the drift.
    """
    best: dict[tuple[str, str], Announcement] = {}
    for item in announcements:
        key = (item.isin, item.period_end)
        current = best.get(key)
        if current is None or item.announced_at < current.announced_at:
            best[key] = item
    return sorted(best.values(), key=lambda a: (a.announced_at, a.isin))


class Client:
    """Cookie-warmed NSE session. One instance per run; NSE expires them quickly."""

    def __init__(self, *, rps: float = 0.5, timeout: int = 35) -> None:
        self.timeout = timeout
        self.pause = 1.0 / rps if rps > 0 else 0.0
        jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        self._jar = jar
        self._warm()

    def _warm(self) -> None:
        for url in WARM_URLS:
            request = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
            try:
                with self._opener.open(request, timeout=self.timeout) as response:
                    response.read(2000)
            except Exception:
                # The site root answers 403 to a scripted request and sets the
                # cookies anyway. The cookies are the point, not the body.
                pass
            time.sleep(1.5)

    @property
    def cookie_count(self) -> int:
        return len(self._jar)

    def get_json(self, url: str, *, referer: str | None = None) -> list[dict[str, Any]]:
        """One warmed GET against any NSE corporate-filings endpoint.

        The cookie warm-up is endpoint-agnostic -- the site root sets what the
        API checks -- so a second feed reuses this session rather than opening
        its own. `insider_calendar` is the other caller.
        """
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Referer": referer or WARM_URLS[1],
        })
        with self._opener.open(request, timeout=self.timeout) as response:
            payload = json.loads(response.read())
        time.sleep(self.pause)
        return payload if isinstance(payload, list) else list(payload.get("data") or [])

    def results(self, from_date: str, to_date: str, period: str = "Quarterly") -> list[dict[str, Any]]:
        """Raw rows for a window, dates as DD-MM-YYYY."""
        url = (f"{BASE}?index=equities&from_date={from_date}&to_date={to_date}&period={period}")
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Referer": WARM_URLS[1],
        })
        with self._opener.open(request, timeout=self.timeout) as response:
            payload = json.loads(response.read())
        time.sleep(self.pause)
        return payload if isinstance(payload, list) else list(payload.get("data") or [])


# --------------------------------------------------------------------------
# backfill
# --------------------------------------------------------------------------


def quarter_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Calendar quarters covering [start, end].

    Quarterly rather than yearly because the endpoint answers a filing-date
    window and Indian results cluster hard into four reporting seasons; a
    year-wide request returns enough rows to be worth not finding out the limit
    of. Quarters also make a partial backfill resumable at a useful granularity.
    """
    windows: list[tuple[date, date]] = []
    year, quarter = start.year, (start.month - 1) // 3
    while True:
        first = date(year, quarter * 3 + 1, 1)
        following = date(year + (quarter == 3), (quarter + 1) % 4 * 3 + 1, 1)
        last = following - timedelta(days=1)
        if first > end:
            break
        windows.append((max(first, start), min(last, end)))
        year, quarter = year + (quarter == 3), (quarter + 1) % 4
    return windows


def _window_path(root: Path, first: date, last: date) -> Path:
    return root / "raw" / f"results_{first:%Y%m%d}_{last:%Y%m%d}.jsonl"


def backfill(
    windows: Iterable[tuple[date, date]],
    *,
    root: Path = DEFAULT_CALENDAR_ROOT,
    client: Client | None = None,
    refetch: bool = False,
) -> list[Path]:
    """Fetch each window once, cached to its own file so a rerun resumes.

    The client is built lazily: with every window already cached this makes no
    network call at all, which is what lets a study rerun without touching NSE.
    """
    written: list[Path] = []
    for first, last in windows:
        path = _window_path(root, first, last)
        if path.exists() and not refetch:
            written.append(path)
            continue
        if client is None:
            client = Client()
        rows = client.results(f"{first:%d-%m-%Y}", f"{last:%d-%m-%Y}")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".jsonl.tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, default=str) + "\n")
        tmp.replace(path)
        written.append(path)
        print(f"  {first} -> {last}: {len(rows)} rows")
    return written


def _read_rows(root: Path) -> Iterator[dict[str, Any]]:
    for path in sorted((root / "raw").glob("results_*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    yield json.loads(line)


def load_events(root: Path = DEFAULT_CALENDAR_ROOT) -> list[Announcement]:
    """Every cached window, parsed and reduced to one event per company-quarter.

    Deduplication runs over the WHOLE cache rather than per window: a revision
    filed in a later quarter than the original must not become a second event,
    and the earliest dissemination is what dates it.
    """
    return deduplicate(to_announcements(_read_rows(root)))


def write_events(events: Iterable[Announcement], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(asdict(event), default=str) + "\n")
    tmp.replace(path)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_CALENDAR_ROOT)
    parser.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--refetch", action="store_true",
                        help="re-request windows already cached")
    parser.add_argument("--dry-run", action="store_true", help="print the window plan only")
    args = parser.parse_args(argv)

    windows = quarter_windows(args.start, args.end)
    cached = sum(_window_path(args.root, first, last).exists() for first, last in windows)
    print(f"{len(windows)} quarterly windows, {args.start} -> {args.end}, {cached} already cached")
    if args.dry_run:
        for first, last in windows:
            state = "cached" if _window_path(args.root, first, last).exists() else "fetch"
            print(f"  {first} -> {last}  {state}")
        return 0

    backfill(windows, root=args.root, refetch=args.refetch)
    events = load_events(args.root)
    if not events:
        print("no events parsed", file=sys.stderr)
        return 1
    path = write_events(events, args.root / "earnings_events.jsonl")

    after_close = sum(event.tradable_from_next_session for event in events)
    names = {event.isin for event in events}
    print(f"\n{len(events):,} distinct events, {len(names):,} companies, "
          f"{events[0].announced_at.date()} -> {events[-1].announced_at.date()}")
    print(f"{after_close:,} ({after_close / len(events):.0%}) landed at or after the 15:30 close")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
