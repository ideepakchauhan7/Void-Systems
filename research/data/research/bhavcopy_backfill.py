#!/usr/bin/env python3
"""NSE daily bhavcopy -- the point-in-time record of what actually traded.

Every study on this desk fails `point_in_time` for one reason: the candle lake was
built from TODAY's instrument master, so it contains only companies that still
exist. A2c put it plainly -- of 2,442 names over 2,725 sessions, not one stops
printing before the panel ends, because survivorship there is total rather than
partial.

The bhavcopy fixes that at the source. It is NSE's official end-of-day file: every
security that traded on a given date, with OHLC, volume, turnover and ISIN. A
company that delisted in 2019 is in the 2018 files and absent from the 2020 ones,
which is exactly the record a survivorship-free universe needs.

Measured before building this, on six sample dates:

    2016-01-01   1,467 EQ names traded   603 absent from the lake  (41.1%)
    2019-10-01   1,488                   402                       (27.0%)
    2021-04-01   1,548                   365                       (23.6%)

820 distinct ISINs across those six days alone that the lake has never heard of,
and the absence rate rises monotonically the further back you look. That shape is
the signature of survivorship rather than of random gaps.

TWO FORMATS, AND THEY OVERLAP

NSE replaced the legacy bhavcopy with the UDiFF format during 2024. Legacy files
answer through roughly 2024-07 and UDiFF from 2024-01, so there is an overlap
rather than a gap and no date needs both. A 404 on a weekday means the exchange
was closed, which is how the trading calendar is discovered here rather than
hardcoded -- a holiday list goes stale, the archive does not.

**THESE PRICES ARE NOT CORPORATE-ACTION ADJUSTED, AND THE LAKE'S ARE.**

This is the one thing that must not be got wrong. Verified against RELIANCE's 1:1
bonus, ex-date 2024-10-28:

    2024-10-25   prev 2,679.60   close 2,655.70
    2024-10-28   prev 2,655.70   close 1,334.35     <- a naive -49.8% "return"
    2024-10-29   prev 1,334.35   close 1,340.00

`PrvsClsgPric` is the raw previous close, not the adjusted one, so a return series
computed straight from these files shows a crash on every split and bonus. Upstox
candles are the opposite: back-adjusted, so returns are correct and absolute
levels are rewritten with hindsight.

The consequence for what this data may be used for, today:

  SAFE NOW -- membership and liquidity. Which names existed and traded on a date,
  and how much turnover each did. **Turnover is rupees exchanged and is unaffected
  by adjustment**, so a point-in-time liquid universe built from these files is
  survivorship-free and immediately correct. That is what `build_notional_panel`
  produces, and it drops straight into `liquid_universe.select_universe`.

  NOT SAFE YET -- returns for delisted names. Those need a corporate-action
  adjustment pass first. NSE's corporate-actions endpoint serves the ex-dates and
  ratios needed and is reachable, but that is a separate job and is deliberately
  not done here. Nothing in this module emits a price panel, precisely so one
  cannot be used by accident.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

DEFAULT_ROOT = Path("research/data/lake/reference/bhavcopy")
DEFAULT_CALENDAR_OUT = Path("research/data/universe/nse_holidays.json")
# The archive only knows holidays that have passed; the engine's session manager also needs the
# coming ones (2026-09-28: the derived file ended 2026-09-04, so 2026-10-02 read as a trading day).
ANNOUNCED_HOLIDAYS = Path("research/data/universe/nse_holidays_announced.json")
ARCHIVE = "https://nsearchives.nseindia.com"
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0.0.0 Safari/537.36")
REFERER = "https://www.nseindia.com/all-reports"
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

# The lake's daily history starts 2015-09; a quarter of run-up gives any trailing
# window room before the first date a study would use.
DEFAULT_START = date(2015, 6, 1)

# UDiFF answers from 2024-01 and legacy through roughly 2024-07. Preferring UDiFF
# from the start of its coverage means the cutover happens inside the overlap,
# where either would work, rather than at an edge where neither might.
UDIFF_FROM = date(2024, 1, 1)

# Series to keep. EQ is ordinary rolling-settlement equity. BE is trade-to-trade
# -- real companies, but under surveillance restrictions that forbid intraday
# netting, so a strategy cannot trade them the way it trades EQ. Kept out of the
# default universe, and configurable rather than hardcoded because "was it
# tradable" is a different question from "did it exist".
DEFAULT_SERIES = ("EQ",)

# Every main-board equity series a cash DELIVERY book can hold (MFT-199): EQ, BE
# (trade-to-trade surveillance) and BZ (Z-category trade-to-trade). A held name
# moved to BE still has a price; dropping the series booked it at 0% (MFT-198).
# SME boards (SM/ST), bonds (GS/GB/N*) and InvITs/REITs (IV/RR) are not equity.
TRADABLE_SERIES = ("EQ", "BE", "BZ")


def legacy_url(day: date) -> str:
    month = MONTHS[day.month - 1]
    return (f"{ARCHIVE}/content/historical/EQUITIES/{day.year}/{month}/"
            f"cm{day.day:02d}{month}{day.year}bhav.csv.zip")


def udiff_url(day: date) -> str:
    return (f"{ARCHIVE}/content/cm/BhavCopy_NSE_CM_0_0_0_"
            f"{day:%Y%m%d}_F_0000.csv.zip")


def url_for(day: date) -> str:
    return udiff_url(day) if day >= UDIFF_FROM else legacy_url(day)


def raw_path(root: Path, day: date) -> Path:
    return root / "raw" / f"{day:%Y}" / f"bhav_{day:%Y%m%d}.zip"


def holiday_path(root: Path, day: date) -> Path:
    """A marker for a weekday the exchange did not trade.

    Written so a rerun does not re-request every holiday. The alternative --
    keeping a holiday calendar in source -- goes stale silently, and this desk has
    already been bitten once by judging Diwali Muhurat against ordinary session
    hours.
    """
    return root / "holidays" / f"{day:%Y}" / f"{day:%Y%m%d}.none"


def weekdays(start: date, end: date) -> Iterator[date]:
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def fetch(url: str, *, timeout: int = 45, attempts: int = 3) -> bytes | None:
    """Bytes for one archive file, or None when the exchange did not trade.

    A 404 is "no session", which is information rather than an error. Anything
    else is retried and then raised: a network blip that silently produced a
    shorter archive would be a shorter universe with nothing downstream saying so,
    which is the failure `commodity_backfill` was rewritten to avoid.
    """
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "*/*", "Referer": REFERER})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if attempt == attempts - 1:
                raise
        except Exception:
            if attempt == attempts - 1:
                raise
        time.sleep(2.0 * (attempt + 1))
    return None


def parse(payload: bytes, day: date, series: tuple[str, ...] = DEFAULT_SERIES) -> list[dict[str, Any]]:
    """One day's file to a common schema, whichever format it arrived in.

    Both layouts carry the same facts under different names; normalising here
    means nothing downstream has to know which era a date came from.
    """
    archive = zipfile.ZipFile(io.BytesIO(payload))
    text = archive.read(archive.namelist()[0]).decode("utf-8", "replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return []

    udiff = "TckrSymb" in rows[0]
    out: list[dict[str, Any]] = []
    for row in rows:
        if udiff:
            if row.get("SctySrs", "").strip() not in series:
                continue
            if row.get("FinInstrmTp", "").strip() != "STK":
                continue
            isin, symbol = row.get("ISIN", ""), row.get("TckrSymb", "")
            row_series = row.get("SctySrs", "").strip()
            values = (row.get("OpnPric"), row.get("HghPric"), row.get("LwPric"),
                      row.get("ClsPric"), row.get("PrvsClsgPric"),
                      row.get("TtlTradgVol"), row.get("TtlTrfVal"))
        else:
            if row.get("SERIES", "").strip() not in series:
                continue
            isin, symbol = row.get("ISIN", ""), row.get("SYMBOL", "")
            row_series = row.get("SERIES", "").strip()
            values = (row.get("OPEN"), row.get("HIGH"), row.get("LOW"),
                      row.get("CLOSE"), row.get("PREVCLOSE"),
                      row.get("TOTTRDQTY"), row.get("TOTTRDVAL"))

        isin = (isin or "").strip()
        if not isin:
            continue

        def number(value: Any) -> float:
            try:
                return float(str(value).strip())
            except (TypeError, ValueError):
                return float("nan")

        out.append({
            "date": day,
            "isin": isin,
            "symbol": (symbol or "").strip(),
            "series": row_series,
            "open": number(values[0]), "high": number(values[1]),
            "low": number(values[2]), "close": number(values[3]),
            "prev_close": number(values[4]),
            "volume": number(values[5]), "turnover": number(values[6]),
        })
    return out


# MFT-235: an archive 404 also means "not published yet". Marking it a holiday is
# permanent (the day is never refetched), which silently dropped 2026-09-29
# (marked 13:03 that day) and 2026-10-01 (marked at 00:44, before the session).
CONFIRM_AFTER_DAYS = 7


def confirmed_closed(day: date, today: date, path: Path | None = None) -> bool:
    """A 404 proves a holiday only for an announced one, or for a weekday at least
    CONFIRM_AFTER_DAYS old outside the announced horizon. Anything else is retried."""
    try:
        announced = json.loads((path or ANNOUNCED_HOLIDAYS).read_text(encoding="utf-8"))
        holidays = set(announced.get("holidays", []))
        first = date(int(min(holidays)[:4]), 1, 1)
        horizon = date.fromisoformat(announced["announced_through"])
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        holidays, first, horizon = set(), date.max, date.min
    if day.isoformat() in holidays:
        return True
    return not first <= day <= horizon and day <= today - timedelta(days=CONFIRM_AFTER_DAYS)


def backfill(
    days: list[date],
    *,
    root: Path = DEFAULT_ROOT,
    rps: float = 2.0,
    refetch: bool = False,
    today: date | None = None,
) -> tuple[int, int, int]:
    """Fetch each day once, cached to its own file so a rerun resumes.

    Returns (fetched, cached, holidays). An unconfirmed 404 is left unmarked.
    """
    today = today or date.today()
    pause = 1.0 / rps if rps > 0 else 0.0
    fetched = cached = holidays = 0
    for day in days:
        target, marker = raw_path(root, day), holiday_path(root, day)
        if not refetch and target.exists():
            cached += 1
            continue
        if not refetch and marker.exists():
            holidays += 1
            continue

        payload = fetch(url_for(day))
        if payload is None and not confirmed_closed(day, today):
            print(f"{day}: not published (no announced holiday); retried next run", file=sys.stderr)
        elif payload is None:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("", encoding="utf-8")
            holidays += 1
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".zip.tmp")
            tmp.write_bytes(payload)
            tmp.replace(target)
            fetched += 1
            if fetched % 100 == 0:
                print(f"  {day} ... {fetched:,} sessions fetched")
        time.sleep(pause)
    return fetched, cached, holidays


def stored_days(root: Path) -> list[date]:
    return sorted(date(int(p.stem[5:9]), int(p.stem[9:11]), int(p.stem[11:13]))
                  for p in (root / "raw").rglob("bhav_*.zip"))


def holiday_markers(root: Path) -> list[date]:
    """All dates marked as non-trading holidays (.none files)."""
    return sorted(date(int(p.stem[:4]), int(p.stem[4:6]), int(p.stem[6:8]))
                  for p in (root / "holidays").rglob("*.none"))


def derive_holiday_calendar(
    root: Path = DEFAULT_ROOT,
    *,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    """Derive NSE trading holiday calendar from bhavcopy archive dates.

    Non-trading weekdays are discovered rather than hardcoded:
    any confirmed holiday marker (.none), or any non-trading weekday
    within the audited archive range [start, max_audited_date], is an exchange holiday.
    """
    days = set(stored_days(root))
    markers = set(holiday_markers(root))
    all_known_dates = days | markers
    if not all_known_dates:
        return {
            "source": "nse_bhavcopy_archive",
            "start_date": None,
            "end_date": None,
            "total_trading_days": 0,
            "total_holidays": 0,
            "holidays": [],
        }

    max_audited = max(all_known_dates)
    start_d = start if start is not None else min(all_known_dates)
    end_d = end if end is not None else max_audited
    effective_end = min(end_d, max_audited)

    trading_days = sorted(d for d in days if start_d <= d <= effective_end)
    holidays = sorted(
        d for d in weekdays(start_d, effective_end)
        if d in markers or (d not in days and d <= max_audited)
    )
    if end is not None and end > max_audited:
        holidays.extend(sorted(d for d in markers if effective_end < d <= end))

    return {
        "source": "nse_bhavcopy_archive",
        "start_date": start_d.isoformat(),
        "end_date": effective_end.isoformat(),
        "total_trading_days": len(trading_days),
        "total_holidays": len(holidays),
        "holidays": [h.isoformat() for h in holidays],
    }


def merge_announced_holidays(calendar: dict[str, Any], path: Path = ANNOUNCED_HOLIDAYS) -> dict[str, Any]:
    """Add NSE's announced holidays after the archive's end. `end_date` stays the audited
    end; `announced_through` says how far ahead the file is known. Past dates come from the
    archive alone, so a wrong announced entry can never overwrite what was measured."""
    try:
        announced = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return calendar
    end = calendar.get("end_date") or ""
    ahead = sorted(h for h in announced.get("holidays", []) if h > end)
    holidays = sorted(set(calendar.get("holidays", [])) | set(ahead))
    return {**calendar, "holidays": holidays, "total_holidays": len(holidays),
            "announced_through": announced.get("announced_through"), "announced_source": announced.get("source")}


def save_holiday_calendar(calendar: dict[str, Any], path: Path = DEFAULT_CALENDAR_OUT) -> Path:
    """Save the derived holiday calendar to a JSON artifact atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(calendar, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def iter_rows(root: Path, series: tuple[str, ...] = DEFAULT_SERIES) -> Iterator[dict[str, Any]]:
    for day in stored_days(root):
        yield from parse(raw_path(root, day).read_bytes(), day, series)


def build_notional_panel(
    root: Path = DEFAULT_ROOT,
    *,
    series: tuple[str, ...] = DEFAULT_SERIES,
) -> pd.DataFrame:
    """Traded turnover per name per session, as a point-in-time panel.

    Columns are named `NSE_EQ_<ISIN>` to match the candle lake exactly, so this
    panel is a drop-in for the one `liquid_universe` builds -- the difference
    being that this one contains companies that have since died.

    Turnover is taken as reported rather than recomputed from close x volume.
    NSE's figure is the true value exchanged, and unlike a price it needs no
    corporate-action adjustment: rupees are rupees whatever the share count.

    A missing cell means the name did not trade that session, and is left NaN and
    never filled -- the distinction between "did not trade" and "traded nothing"
    is exactly what the traded-fraction filter reads.
    """
    columns: dict[str, dict[pd.Timestamp, float]] = {}
    for row in iter_rows(root, series):
        turnover = row["turnover"]
        if not np.isfinite(turnover) or turnover <= 0.0:
            continue
        columns.setdefault(f"NSE_EQ_{row['isin']}", {})[pd.Timestamp(row["date"])] = turnover
    if not columns:
        return pd.DataFrame()
    return pd.DataFrame(columns).sort_index()


def coverage(root: Path, lake_root: Path) -> dict[str, Any]:
    """What the archive holds that the candle lake does not -- the whole point.

    The lake is every currently-listed NSE equity. Anything trading in the archive
    and absent there either delisted, merged, or was renamed; all three are
    invisible to a study built on the lake alone.
    """
    base = lake_root / "intraday_days_1"
    lake = ({p.name.replace("NSE_EQ_", "") for p in base.iterdir()
             if p.is_dir() and p.name.startswith("NSE_EQ")} if base.exists() else set())
    seen: dict[str, tuple[date, date]] = {}
    per_year: dict[int, set[str]] = {}
    for row in iter_rows(root):
        isin, day = row["isin"], row["date"]
        first, last = seen.get(isin, (day, day))
        seen[isin] = (min(first, day), max(last, day))
        per_year.setdefault(day.year, set()).add(isin)

    missing = sorted(set(seen) - lake)
    return {
        "sessions": len(stored_days(root)),
        "isins_total": len(seen),
        "isins_in_lake": len(set(seen) & lake),
        "isins_absent_from_lake": len(missing),
        "by_year": {year: {"traded": len(names), "absent_from_lake": len(names - lake)}
                    for year, names in sorted(per_year.items())},
        "missing_isins": missing,
    }


def save_panel(panel: pd.DataFrame, path: Path) -> Path:
    """Same npz layout `liquid_universe` uses, so the two are interchangeable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        values=panel.to_numpy(dtype=float),
        index=panel.index.strftime("%Y-%m-%d").to_numpy().astype("U10"),
        columns=np.asarray(panel.columns, dtype="U40"),
    )
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--lake-root", type=Path,
                        default=Path("research/data/lake/normalized/market_data"))
    parser.add_argument("--panel-out", type=Path,
                        default=Path("research/data/universe/bhavcopy_notional_panel.npz"))
    parser.add_argument("--calendar-out", type=Path, default=DEFAULT_CALENDAR_OUT)
    parser.add_argument("--export-calendar", action="store_true",
                        help="derive and export holiday calendar to --calendar-out and exit")
    parser.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--rps", type=float, default=2.0)
    parser.add_argument("--refetch", action="store_true")
    parser.add_argument("--skip-fetch", action="store_true",
                        help="build the panel from what is already cached")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.export_calendar:
        calendar = merge_announced_holidays(derive_holiday_calendar(args.root, start=args.start, end=args.end))
        save_holiday_calendar(calendar, args.calendar_out)
        print(f"saved holiday calendar: {calendar['total_holidays']} holidays "
              f"({calendar['start_date']} -> {calendar['end_date']}) -> {args.calendar_out}")
        return 0

    days = list(weekdays(args.start, args.end))
    have = sum(raw_path(args.root, d).exists() for d in days)
    known_holidays = sum(holiday_path(args.root, d).exists() for d in days)
    print(f"{len(days):,} weekdays {args.start} -> {args.end}: "
          f"{have:,} cached, {known_holidays:,} known holidays, "
          f"{len(days) - have - known_holidays:,} to fetch")
    if args.dry_run:
        return 0

    if not args.skip_fetch:
        fetched, cached, holidays = backfill(days, root=args.root, rps=args.rps,
                                             refetch=args.refetch)
        print(f"\nfetched {fetched:,}, already cached {cached:,}, "
              f"non-trading weekdays {holidays:,}")

    panel = build_notional_panel(args.root)
    if panel.empty:
        print("no bhavcopy data cached", file=sys.stderr)
        return 1
    save_panel(panel, args.panel_out)
    print(f"\npanel: {panel.shape[1]:,} names x {panel.shape[0]:,} sessions "
          f"({panel.index[0].date()} -> {panel.index[-1].date()}) -> {args.panel_out}")

    report = coverage(args.root, args.lake_root)
    print(f"\n{report['isins_total']:,} distinct ISINs traded over the archive; "
          f"{report['isins_in_lake']:,} are in the candle lake and "
          f"**{report['isins_absent_from_lake']:,} are not**")
    print(f"\n{'year':>6}{'traded':>10}{'absent from lake':>20}{'share':>9}")
    for year, counts in report["by_year"].items():
        share = counts["absent_from_lake"] / max(counts["traded"], 1)
        print(f"{year:>6}{counts['traded']:>10,}{counts['absent_from_lake']:>20,}{share:>8.1%}")
    print("\nThese prices are NOT corporate-action adjusted. Use this panel for "
          "membership and liquidity only; returns need an adjustment pass first.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
