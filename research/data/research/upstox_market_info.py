#!/usr/bin/env python3
"""Upstox market-information, fundamentals and news APIs -- a FORWARD recorder.

Three API families Upstox added in 2026 (all /v2, all need a live access token):

    market info   /market/smartlist/{options,futures,mtf}, /market/{fii,dii},
                  /market/{oi,change-oi,max-pain,pcr}, /market/{holidays,timings,status}
    fundamentals  /fundamentals/<isin>/{profile,balance-sheet,income-statement,
                  cash-flow,share-holdings,key-ratios,corporate-actions}
                  /fundamentals/<instrument_key>/competitors
    news          /news?category=instrument_keys&instrument_keys=<<=30 keys>

WHY A RECORDER AND NOT A BACKFILL -- measured 2026-09-24, not assumed:

    oi / pcr / max-pain / change-oi   LIVE (unexpired) expiries only, and a rolling
                   window of ~1-3 weeks: 2026-09-15 answers, 2026-09-01 is null.
                   An expired expiry is null for every date, even one month back.
    fii / dii      from 2026-04-01 and no earlier (a 2025 `from` returns 0 rows).
                   NSE's own participant archives go back years and are the
                   deeper source for any backtest; this is a convenience copy.
    fundamentals   exactly FOUR periods (4 years, or 4 quarters), current
                   restated values, no filing date. NOT point-in-time -- using it
                   in a backtest is lookahead. `full_statement` ignores
                   time_period and is always yearly.
    news           the past 7 days only.
    timings        HAS history (2025-01-06 answers) and is the authoritative
                   per-segment session window: NFO/BFO end 15:40 from
                   2026-08-03, NSE cash stays 15:30.

So the only way any of this becomes research data is to record it daily. Each
snapshot is stamped with its fetch time, which is what makes fundamentals and
shareholdings point-in-time GOING FORWARD even though the API is not.

Docs errata: `competitors` rejects an ISIN (UDAPI100011) and wants
`NSE_EQ|<isin>`; `oi`/`pcr` with a relative keyword (`current_month`) and an old
date returns null because the keyword resolves against TODAY's expiries.

    .venv/bin/python research/data/research/upstox_market_info.py --demo
    .venv/bin/python research/data/research/upstox_market_info.py            # daily snapshot
    .venv/bin/python research/data/research/upstox_market_info.py --fundamentals   # + per-ISIN, ~7 min
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.collectors import IST, _token  # noqa: E402
from data.research.backfill import write_atomic_json  # noqa: E402
from data.research.data_lake import DataLakeWriter  # noqa: E402

BASE_URL = "https://api.upstox.com/v2"
LAKE_ROOT = Path(__file__).resolve().parents[1] / "lake"
DEFAULT_UNIVERSE = Path(__file__).resolve().parents[1] / "universe" / "nifty50_daily_universe.txt"
# BANKNIFTY has no weeklies since Nov 2024; NIFTY's current_week is null when it
# coincides with the monthly (seen 2026-09-24), so both are kept and nulls recorded.
EXPIRIES = {"NSE_INDEX|Nifty 50": ("current_week", "current_month"),
            "NSE_INDEX|Nifty Bank": ("current_month",)}
FII_TYPES = ("NSE_FO|INDEX_FUTURES", "NSE_FO|STOCK_FUTURES", "NSE_FO|INDEX_OPTIONS",
             "NSE_FO|STOCK_OPTIONS", "NSE_EQ|CASH")
ISIN_ENDPOINTS = ("profile", "share-holdings", "key-ratios", "corporate-actions",
                  "balance-sheet", "cash-flow", "income-statement")
NEWS_BATCH = 30  # API maximum
TIMINGS_PATH = Path(__file__).resolve().parents[1] / "universe" / "session_timings.json"
# MCX/NSCOM excluded: Upstox reports 23:30 for Jan 2018, when MCX ran to 23:55 in
# winter, so their history is today's rule back-applied rather than a record.
TRUSTED_EXCHANGES = ("NSE", "NFO", "BSE", "BFO", "CDS", "BCD")


class UpstoxInfoError(RuntimeError):
    pass


class Client:
    """1 req/sec by default: these share the 500/min, 2000/30min 'Other Standard
    APIs' quota with candles and with any live session on the same token."""

    def __init__(self, token: str, rps: float = 1.0) -> None:
        self.token, self.rps, self._last = token, rps, 0.0

    def get(self, path: str, **params: Any) -> Any:
        wait = 1.0 / self.rps - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}, doseq=True)
        request = urllib.request.Request(BASE_URL + path + ("?" + query if query else ""), headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/json",
            "User-Agent": "Mozilla/5.0",  # Cloudflare 1010s urllib's default agent
        })
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read()).get("data")
        except urllib.error.HTTPError as error:
            raise UpstoxInfoError(f"HTTP {error.code} on {path}: {error.read().decode()[:200]}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise UpstoxInfoError(f"{type(error).__name__} on {path}: {error}") from error


def isins_from_universe(path: Path) -> list[str]:
    lines = (ln.strip() for ln in path.read_text().splitlines())
    return [ln.removeprefix("NSE_EQ_") for ln in lines if ln and not ln.startswith("#")]


def batches(items: list[str], size: int) -> list[list[str]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def snapshot(client: Client, isins: list[str], day: str, fundamentals: bool) -> dict[str, Any]:
    """Every call is independent: one failure is recorded, never fatal, so a single
    bad ISIN or an off-hours null cannot cost the rest of the day's record."""
    out: dict[str, Any] = {}

    def grab(key: str, path: str, **params: Any) -> None:
        try:
            out[key] = client.get(path, **params)
        except UpstoxInfoError as error:
            out[key] = {"error": str(error)}

    grab("timings", f"/market/timings/{day}")
    grab("status_nse", "/market/status/NSE")
    grab("fii", "/market/fii", data_type=list(FII_TYPES), interval="1D")
    grab("dii", "/market/dii", data_type="NSE_EQ|CASH", interval="1D")
    for underlying, expiries in EXPIRIES.items():
        for expiry in expiries:
            common = {"instrument_key": underlying, "expiry": expiry, "date": day}
            tag = f"{underlying.split('|')[1]}|{expiry}"
            grab(f"oi|{tag}", "/market/oi", **common)
            grab(f"change_oi|{tag}", "/market/change-oi", interval=1, **common)
            grab(f"pcr|{tag}", "/market/pcr", bucket_interval=15, **common)
            grab(f"max_pain|{tag}", "/market/max-pain", bucket_interval=15, **common)
    for kind in ("options", "futures"):
        for asset in ("INDEX", "STOCK"):
            for category in ("TOP_TRADED", "OI_GAINERS", "OI_LOSERS"):
                grab(f"smartlist|{kind}|{asset}|{category}", f"/market/smartlist/{kind}",
                     asset_type=asset, category=category, page_size=50)
    keys = [f"NSE_EQ|{isin}" for isin in isins]
    for i, chunk in enumerate(batches(keys, NEWS_BATCH)):
        grab(f"news|{i}", "/news", category="instrument_keys", instrument_keys=",".join(chunk), page_size=100)
    if fundamentals:
        for isin in isins:
            for endpoint in ISIN_ENDPOINTS:
                grab(f"fund|{endpoint}|{isin}", f"/fundamentals/{isin}/{endpoint}",
                     **({"time_period": "quarterly"} if endpoint == "income-statement" else {}))
            grab(f"fund|competitors|{isin}", f"/fundamentals/NSE_EQ|{isin}/competitors")
    return out


def windows_of(rows: list[dict[str, Any]] | None) -> dict[str, tuple[int, int]]:
    """exchange -> (first, last) bar minute-of-day, inclusive. A window ending
    before it starts is dropped: Muhurat 2024-11-01 reports NFO 18:00 -> 15:30."""
    out: dict[str, tuple[int, int]] = {}
    for row in rows or []:
        start, end = (datetime.fromtimestamp(row[k] / 1000, IST) for k in ("start_time", "end_time"))
        first, last = start.hour * 60 + start.minute, end.hour * 60 + end.minute - 1
        if row["exchange"] in TRUSTED_EXCHANGES and last >= first:
            out[row["exchange"]] = (first, last)
    return out


def change_points(samples: dict[str, dict[str, tuple[int, int]]]) -> dict[str, list[list[Any]]]:
    """Per exchange, the dates on which its window differs from the last one seen.
    Holidays (no windows) are skipped rather than read as a change."""
    out: dict[str, list[list[Any]]] = {}
    for day in sorted(samples):
        for exchange, window in samples[day].items():
            points = out.setdefault(exchange, [])
            if not points or tuple(points[-1][1:]) != tuple(window):
                points.append([day, *window])
    return out


def build_timings(client: Client, start: date, end: date) -> dict[str, list[list[Any]]]:
    """Samples weekly, then fetches every day between two samples that disagree, so
    each change point lands on its exact date. A special session inside an
    otherwise unchanged week is missed; the gate's short-session detection
    covers those."""
    samples: dict[str, dict[str, tuple[int, int]]] = {}

    def fetch(day: date) -> dict[str, tuple[int, int]]:
        key = day.strftime("%Y%m%d")
        if key not in samples:
            samples[key] = windows_of(client.get(f"/market/timings/{day:%Y-%m-%d}"))
        return samples[key]

    weekly = [start + timedelta(days=i) for i in range(0, (end - start).days + 1, 7)]
    previous: tuple[date, dict[str, tuple[int, int]]] | None = None
    for day in weekly + ([end] if weekly[-1] != end else []):
        windows = fetch(day)
        if not windows:
            continue
        if previous and any(previous[1].get(ex, w) != w for ex, w in windows.items()):
            for offset in range(1, (day - previous[0]).days):
                fetch(previous[0] + timedelta(days=offset))
        previous = (day, windows)
    return change_points(samples)


def write_timings(sessions: dict[str, list[list[Any]]], path: Path = TIMINGS_PATH) -> None:
    write_atomic_json(path, {
        "source": "Upstox /v2/market/timings (upstox_market_info.py)",
        "built_at": datetime.now(IST).isoformat(),
        "format": "exchange -> [[YYYYMMDD, first_bar_minute, last_bar_minute]], each holding until the next",
        "trusted_exchanges": list(TRUSTED_EXCHANGES),
        "sessions": sessions,
    })


def append_timings(day: str, rows: Any, path: Path = TIMINGS_PATH) -> None:
    """Extends an existing calendar with one day's windows; never rewrites history."""
    if not path.is_file() or not isinstance(rows, list):
        return
    sessions = json.loads(path.read_text())["sessions"]
    for exchange, window in windows_of(rows).items():
        points = sessions.setdefault(exchange, [])
        if (not points or day > points[-1][0]) and (not points or tuple(points[-1][1:]) != window):
            points.append([day, *window])
    write_timings(sessions, path)


def demo() -> None:
    assert [len(b) for b in batches(list("x" * 61), NEWS_BATCH)] == [30, 30, 1]
    assert batches([], NEWS_BATCH) == []
    isins = isins_from_universe(DEFAULT_UNIVERSE)
    assert len(isins) == 50 and isins[0] == "INE002A01018", isins[:2]

    class Flaky(Client):
        def get(self, path: str, **params: Any) -> Any:
            if "dii" in path:
                raise UpstoxInfoError("HTTP 500")
            return {"path": path}

    snap = snapshot(Flaky("t"), isins[:31], "2026-09-24", fundamentals=False)
    assert snap["dii"] == {"error": "HTTP 500"} and snap["fii"] == {"path": "/market/fii"}
    assert "news|1" in snap and "news|2" not in snap

    ms = lambda d, hm: int(datetime.fromisoformat(f"{d}T{hm}:00+05:30").timestamp() * 1000)
    row = lambda ex, d, a, b: {"exchange": ex, "start_time": ms(d, a), "end_time": ms(d, b)}
    assert windows_of([row("NFO", "2026-08-03", "09:15", "15:40"), row("MCX", "2026-08-03", "09:00", "23:30"),
                       row("NFO", "2024-11-01", "18:00", "15:30")]) == {"NFO": (555, 939)}
    points = change_points({"20260731": {"NFO": (555, 929)}, "20260801": {},
                            "20260803": {"NFO": (555, 939)}, "20260804": {"NFO": (555, 939)}})
    assert points == {"NFO": [["20260731", 555, 929], ["20260803", 555, 939]]}, points
    print("demo ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true", help="self-check, no network")
    parser.add_argument("--date", help="YYYY-MM-DD, default today IST")
    parser.add_argument("--universe-file", type=Path, default=DEFAULT_UNIVERSE)
    parser.add_argument("--fundamentals", action="store_true", help="also snapshot 8 per-ISIN endpoints")
    parser.add_argument("--rps", type=float, default=1.0)
    parser.add_argument("--build-timings", metavar="YYYY-MM-DD",
                        help=f"rebuild {TIMINGS_PATH.name} from this date to today, then exit")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    token = _token()
    if not token:
        print(json.dumps({"error": "missing_upstox_access_token"}), file=sys.stderr)
        return 2
    if args.build_timings:
        sessions = build_timings(Client(token, args.rps), date.fromisoformat(args.build_timings), datetime.now(IST).date())
        write_timings(sessions)
        print(json.dumps({"path": str(TIMINGS_PATH), "sessions": sessions}))
        return 0
    day = args.date or datetime.now(IST).strftime("%Y-%m-%d")
    fetched_at = datetime.now(IST).isoformat()
    snap = snapshot(Client(token, args.rps), isins_from_universe(args.universe_file), day, args.fundamentals)
    append_timings(day.replace("-", ""), snap.get("timings"))
    errors = sorted(k for k, v in snap.items() if isinstance(v, dict) and "error" in v)
    nulls = sorted(k for k, v in snap.items() if v is None)
    result = DataLakeWriter(LAKE_ROOT).write_json(
        "upstox_market_info", {"date": day, "fetched_at": fetched_at, "data": snap}, name=f"snapshot_{day}")
    print(json.dumps({"path": str(result.path), "calls": len(snap), "errors": errors, "nulls": nulls}, indent=2))
    return 1 if len(errors) == len(snap) else 0


if __name__ == "__main__":
    raise SystemExit(main())
