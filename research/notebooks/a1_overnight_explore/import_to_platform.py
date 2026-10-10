"""Move the A1-fetched NSE board meetings and announcements into the platform lake.

Replays each downloaded window through the same path `backfill.CorporateEventsBackfill` uses
for a live fetch, so the result is indistinguishable from a platform backfill:
  * rows tagged by `augment_records` (source URL, window, collected_ns = the file's download time)
  * written by `DataLakeWriter.write_parquet_or_jsonl` to
    research/data/lake/normalized/corporate/<dataset>/ and recorded in the lake catalog
  * derived subsets by `_derive_filtered` (board meetings -> corporate/earnings_dates;
    announcements -> corporate/agm_egm, ma_news, promoter_trades, promoter_pledging)
  * each window marked done in research/data/lake/catalog/backfill.sqlite, so a later
    `backfill.py` run with the same window size resumes instead of re-fetching.

Idempotent: a window already recorded OK/EMPTY in the backfill state is skipped.
    PYTHONPATH=research .venv/bin/python research/notebooks/a1_overnight_explore/import_to_platform.py [--dry-run]
"""
import argparse
import json
from datetime import date, datetime
from pathlib import Path

from data.research.backfill import (BackfillResult, BackfillState, CorporateEventsBackfill, api_dates,
                                    augment_records, payload_records)
from data.research.data_lake import DataLakeWriter

SOURCES = {
    "corporate/board_meetings": ("research/data/lake/reference/nse_board_meetings/raw", "api/corporate-board-meetings"),
    "corporate/announcements_raw": ("research/data/lake/reference/nse_announcements/raw", "api/corporate-announcements"),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    lake = DataLakeWriter()
    state = BackfillState()
    importer = CorporateEventsBackfill(lake, state, client=None)
    for dataset, (folder, endpoint) in SOURCES.items():
        files = sorted(Path(folder).glob("*.json"))
        done = skipped = rows_total = 0
        for path in files:
            a, b = path.stem.split("_")
            start, end = datetime.strptime(a, "%Y%m%d").date(), datetime.strptime(b, "%Y%m%d").date()
            if state.completed(dataset, start, end):
                skipped += 1
                continue
            records = payload_records(json.loads(path.read_text()))
            from_date, to_date = api_dates(start, end)
            url = f"https://www.nseindia.com/{endpoint}?index=equities&from_date={from_date}&to_date={to_date}"
            for r in records:
                r.setdefault("collected_ns", path.stat().st_mtime_ns)
            records = augment_records(records, source=url, start=start, end=end)
            rows_total += len(records)
            if args.dry_run:
                done += 1
                continue
            write = lake.write_parquet_or_jsonl(dataset, records, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
            importer._derive_filtered(dataset, records, start, end)
            state.record(BackfillResult(dataset, start.isoformat(), end.isoformat(),
                                        "OK" if records else "EMPTY", write.rows, str(write.path),
                                        "imported from A1 exploration fetch"))
            done += 1
        print(f"{dataset}: {len(files)} files, {done} {'would be ' if args.dry_run else ''}imported, "
              f"{skipped} already in state, {rows_total} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
