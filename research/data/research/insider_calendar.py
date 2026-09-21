#!/usr/bin/env python3
"""NSE SEBI-PIT insider disclosures -- the data A15 needs.

A8 (PEAD) is the only thing this programme has produced that reached 8/9, and it
got there because an information event with a DATE gives thousands of separate
decisions where a monthly factor gives seventy. Its confirmation route then died
with NSE's financial-results feed. This is the other free dated-event record on
the same site.

Scoped 2026-09-16 before the family was approved. What the endpoint gives,
measured rather than assumed:

    2016Q1   7,689 rows
    2020Q1   8,072 rows
    2024Q1   4,630 rows
    2026Q1   4,056 rows      389 distinct symbols
    2026 Jun-Sep  0 rows     <- the feed's recent end; see CLIFF below

Roughly 50,000 open-market purchase events over eleven years, the same order as
A8's 67,564, so the sample-size wall that structurally killed A2 is absent here
too.

WHAT MAKES IT USABLE RATHER THAN MERELY PRESENT

`date` is a broadcast timestamp carrying a time ('31-Mar-2020 23:55'), 100%
populated in 2016, 2020 and 2026 alike. A8's entry rule transfers directly: a
disclosure at or after the 15:30 close is not tradable until the next session's
open. Getting that off by one session measures the jump instead of the drift.

`acqMode` separates `Market Purchase` and `Market Sale` from `ESOP`,
`Pledge Creation`, `Inter-se-Transfer`, `Off Market` and the rest. ONLY OPEN
MARKET TRANSACTIONS CARRY INFORMATION -- an ESOP vesting is a payroll event, a
pledge is a financing one, and an inter-se transfer moves shares between related
parties at a negotiated price. This filter is load-bearing, not a convenience:
the literature's result is on open-market trades specifically, and in 2016Q1 the
excluded modes are the MAJORITY of the record.

`personCategory` separates Promoters / Promoter Group / Director / KMP /
Employees, which is the axis the two declared cells differ on.

`did` is a unique disclosure id, so a revision dedups the way A8's
standalone-plus-consolidated filings did.

TWO DEFECTS, BOTH STATED BEFORE THE STUDY RATHER THAN AFTER IT

There is NO `isin` field. The earnings feed carried one at 100% and joined
straight onto the lake's directory names; this carries `symbol` only, so the join
runs through `pit_panel`'s identity chain -- and it must be POINT-IN-TIME,
because a handful of tickers are reassigned between companies. `insider_study`
does that; this module deliberately does not, so the raw record stays raw.

The COMPOSITION of the record shifts hard across eras: open-market purchases run
888 of 7,689 rows in 2016Q1 against 1,927 of 4,056 in 2026Q1, with ESOP moving
2,349 -> 574 the other way. An era split therefore risks measuring a changing
FILING REGIME rather than a changing effect, which is not a question gate 9 can
distinguish on its own. Read whatever it says with that in view.

THE CLIFF, AND WHY IT IS NOT YET A VERDICT

The last record is 31-Mar-2026; June through September 2026 return zero rows.
That is the shape that killed A8's forward confirmation. At 5.5 months it is not
yet distinguishable from a reporting lag -- A8's sat eighteen months old and
still at 4% of a season when re-checked -- and `--probe` re-measures it in one
call so the reading can be updated rather than assumed. The control matters: the
same warmed client returns 620 rows from `corporates-corporateActions` for
Aug-Sep 2026, so NSE's filing API is alive and this is feed-specific. Do not plan
around a general outage, because there is not one.

Written directly against the endpoint rather than through a community wrapper,
per the repo rule on third-party dependencies, and reusing
`earnings_calendar.Client` for the cookie warm-up rather than opening a second
session against the same site.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.earnings_calendar import (  # noqa: E402
    SESSION_CLOSE,
    Client,
    quarter_windows,
)

BASE = "https://www.nseindia.com/api/corporates-pit"
CONTROL_BASE = "https://www.nseindia.com/api/corporates-corporateActions"
REFERER = "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading"

# A working cache, not committed evidence: regenerable with a plain rerun, which
# is why it sits beside the candle lake rather than in research/data/universe/.
DEFAULT_CALENDAR_ROOT = Path("research/data/lake/reference/insider")

# The daily lake starts 2015-09 and PIT disclosure begins with the 2015
# regulations. A quarter of run-up so an event in the first weeks still has its
# pre-event window.
DEFAULT_START = date(2015, 6, 1)

# Open-market transactions only. Everything else in `acqMode` is mechanical:
# ESOP is payroll, pledge creation/revocation/invocation is financing, inter-se
# transfer and off-market deals are negotiated between known parties, gifts and
# inheritances are neither priced nor voluntary. None of them is an insider
# choosing to transact at the market price, which is the entire hypothesis.
OPEN_MARKET_MODES = ("market purchase", "market sale")

# Only the ordinary equity claim. A warrant, an ADR/GDR/FCCB or a convertible
# debenture is a different security with different economics, and the price
# series the book trades is the equity one.
EQUITY_SEC_TYPES = ("equity shares", "equity")

PROMOTER_CATEGORIES = ("promoter",)


@dataclass(frozen=True)
class InsiderTrade:
    """One disclosure, reduced to what a drift study needs."""

    symbol: str
    disclosed_at: datetime
    traded_on: str          # acqfromDt, the trade date the insider reports
    direction: int          # +1 buy, -1 sell
    value_inr: float
    person_category: str
    acq_mode: str
    disclosure_id: str

    @property
    def is_promoter(self) -> bool:
        return self.person_category.strip().lower().startswith(PROMOTER_CATEGORIES)

    @property
    def tradable_from_next_session(self) -> bool:
        """True when the disclosure landed at or after the close, so the first
        tradable price is the NEXT session's open rather than this one's.

        Same rule and same reason as A8: getting it wrong by one session puts the
        disclosure-day move on the wrong side of the entry, which is the
        difference between measuring the drift and measuring the jump.
        """
        return self.disclosed_at.time() >= SESSION_CLOSE


def parse_disclosed_at(value: str) -> datetime | None:
    """NSE stamps these as '31-Mar-2020 23:55', occasionally without a time."""
    text = (value or "").strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _number(value: Any) -> float:
    text = str(value or "").strip().replace(",", "")
    if not text or text in {"-", "None", "nan"}:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def to_trades(rows: Iterable[dict[str, Any]]) -> list[InsiderTrade]:
    """Rows to open-market equity trades, dropping everything else.

    A row without a symbol or a parseable broadcast timestamp cannot be placed
    against a price series, so it is dropped rather than defaulted -- an event on
    an unknown date is worse than no event.

    Direction is taken from `acqMode` rather than `tdpTransactionType`, because
    the mode is what the filter already keys on and the two must not be allowed
    to disagree silently. A row whose transaction type contradicts its mode is
    dropped: the disclosure is internally inconsistent and its sign is exactly
    the quantity the study depends on.
    """
    out: list[InsiderTrade] = []
    for row in rows:
        symbol = str(row.get("symbol") or "").strip().upper()
        disclosed = parse_disclosed_at(str(row.get("date") or ""))
        mode = str(row.get("acqMode") or "").strip().lower()
        sec_type = str(row.get("secType") or "").strip().lower()
        if not symbol or disclosed is None:
            continue
        if mode not in OPEN_MARKET_MODES or sec_type not in EQUITY_SEC_TYPES:
            continue

        direction = 1 if mode == "market purchase" else -1
        declared = str(row.get("tdpTransactionType") or "").strip().lower()
        if declared.startswith("buy") and direction != 1:
            continue
        if declared.startswith("sell") and direction != -1:
            continue

        # `secVal` is the disclosed rupee consideration. Where it is absent the
        # trade cannot be sized against the company's turnover, and an unsized
        # event would enter the book at an arbitrary stake.
        value = _number(row.get("secVal"))
        if value <= 0.0:
            continue

        out.append(InsiderTrade(
            symbol=symbol,
            disclosed_at=disclosed,
            traded_on=str(row.get("acqfromDt") or "").strip(),
            direction=direction,
            value_inr=value,
            person_category=str(row.get("personCategory") or "").strip(),
            acq_mode=str(row.get("acqMode") or "").strip(),
            disclosure_id=str(row.get("did") or "").strip(),
        ))
    return out


def deduplicate(trades: Iterable[InsiderTrade]) -> list[InsiderTrade]:
    """One row per `did`, keeping the EARLIEST broadcast.

    NSE re-broadcasts a corrected disclosure under the same id, and the quarterly
    windows meet at their edges. The market learns of the trade at the first
    dissemination, so the earliest is the event; keeping the latest would date
    the news after the price had already moved and understate the drift.

    A disclosure with no id falls back to the fields that identify it, so an
    unidentified row is still deduped rather than counted twice.
    """
    best: dict[tuple[str, ...], InsiderTrade] = {}
    for item in trades:
        key = ((item.disclosure_id,) if item.disclosure_id
               else (item.symbol, item.traded_on, item.acq_mode,
                     item.person_category, f"{item.value_inr:.2f}"))
        current = best.get(key)
        if current is None or item.disclosed_at < current.disclosed_at:
            best[key] = item
    return sorted(best.values(), key=lambda t: (t.disclosed_at, t.symbol))


# ---------------------------------------------------------------------------
# backfill
# ---------------------------------------------------------------------------


def _window_path(root: Path, first: date, last: date) -> Path:
    return root / "raw" / f"pit_{first:%Y%m%d}_{last:%Y%m%d}.jsonl"


def fetch_window(client: Client, first: date, last: date) -> list[dict[str, Any]]:
    url = (f"{BASE}?index=equities"
           f"&from_date={first:%d-%m-%Y}&to_date={last:%d-%m-%Y}")
    return client.get_json(url, referer=REFERER)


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
        rows = fetch_window(client, first, last)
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
    for path in sorted((root / "raw").glob("pit_*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    yield json.loads(line)


def load_events(root: Path = DEFAULT_CALENDAR_ROOT) -> list[InsiderTrade]:
    """Every cached window, parsed, filtered to open-market equity trades and
    deduped across the WHOLE cache -- a re-broadcast in a later quarter than the
    original must not become a second event."""
    return deduplicate(to_trades(_read_rows(root)))


def write_events(events: Iterable[InsiderTrade], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(asdict(event), default=str) + "\n")
    tmp.replace(path)
    return path


def _month_bounds(anchor: date, months_back: int) -> tuple[date, date]:
    month = anchor.month - months_back
    year = anchor.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    first = date(year, month, 1)
    following = date(year + (month == 12), month % 12 + 1, 1)
    return first, min(date.today(), following)


def probe_currency(client: Client | None = None) -> dict[str, int]:
    """Is the feed CURRENT, or only deep? Re-measures the cliff in one call.

    The control is the point: `corporates-corporateActions` over the same recent
    window through the same warmed session. A zero on both would be an access
    problem; a zero on one is the feed.
    """
    client = client or Client()
    today = date.today()
    out: dict[str, int] = {}
    for label, months_back in (("recent", 0), ("prior_month", 1), ("quarter_back", 3)):
        first, last = _month_bounds(today.replace(day=1), months_back)
        out[f"insider_{label}"] = len(fetch_window(client, first, last))
    first, last = _month_bounds(today.replace(day=1), 0)
    control = client.get_json(
        f"{CONTROL_BASE}?index=equities"
        f"&from_date={first:%d-%m-%Y}&to_date={last:%d-%m-%Y}",
        referer=REFERER)
    out["control_corporate_actions_recent"] = len(control)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_CALENDAR_ROOT)
    parser.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--refetch", action="store_true",
                        help="re-request windows already cached")
    parser.add_argument("--dry-run", action="store_true", help="print the window plan only")
    parser.add_argument("--probe", action="store_true",
                        help="re-measure the feed's recent end against a live control")
    args = parser.parse_args(argv)

    if args.probe:
        for key, count in probe_currency().items():
            print(f"  {key:34s} {count:6d}")
        return 0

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
        print("no open-market insider trades parsed", file=sys.stderr)
        return 1
    path = write_events(events, args.root / "insider_events.jsonl")

    buys = sum(1 for e in events if e.direction > 0)
    promoter = sum(1 for e in events if e.is_promoter)
    after_close = sum(e.tradable_from_next_session for e in events)
    names = {e.symbol for e in events}
    print(f"\n{len(events):,} open-market disclosures, {len(names):,} symbols, "
          f"{events[0].disclosed_at.date()} -> {events[-1].disclosed_at.date()}")
    print(f"{buys:,} buys / {len(events) - buys:,} sells; {promoter:,} promoter-category")
    print(f"{after_close:,} ({after_close / len(events):.0%}) landed at or after the 15:30 close")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
