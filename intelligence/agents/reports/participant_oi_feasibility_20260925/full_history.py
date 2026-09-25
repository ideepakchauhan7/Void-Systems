"""Complete the 2019-2025 source audit; never calculate returns or signals."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import time
import urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

from agents.shared.utils import write_json
from data.research.bhavcopy_backfill import DEFAULT_ROOT, stored_days
from probe_sources import BASE, CATEGORIES, OUT, acquire, parse

DEST = OUT / "continuous_2019_2025"
FO_PANEL = Path("research/data/analytics/fo_index_futures_contract_panel.csv")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def required_dates() -> list[str]:
    with FO_PANEL.open() as handle:
        counts = Counter(row["date"] for row in csv.DictReader(handle))
    cash = {d.isoformat() for d in stored_days(DEFAULT_ROOT)
            if date(2019, 1, 1) <= d <= date(2025, 12, 31)}
    if not counts or set(counts) != cash or set(counts.values()) != {6}:
        raise ValueError("F&O panel and local cash calendar disagree or contract rows are incomplete")
    return sorted(counts)


def collect(stamp: str, offline: bool) -> dict:
    day = date.fromisoformat(stamp)
    result = {"date": stamp, "url": BASE + f"fao_participant_oi_{day:%d%m%Y}.csv"}
    cached = (OUT / "raw" / f"fao_participant_oi_{day:%d%m%Y}.csv").exists()
    for attempt in range(3):
        try:
            payload, metadata = acquire(day, offline)
            result.update(metadata)
            result.update(parse(payload, day))
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** (attempt + 1))
                continue
            result.update(status=f"UNRESOLVED_HTTP_{exc.code}", error="Required F&O session; not a holiday")
            break
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < 2 and not offline:
                time.sleep(2 ** (attempt + 1))
                continue
            result.update(status="UNRESOLVED_NETWORK", error=str(exc))
        except (OSError, ValueError) as exc:
            result.update(status="UNRESOLVED_SOURCE", error=str(exc))
            break
    if not offline and not cached:
        time.sleep(0.35)  # Combined with acquire's delay, bounds two-worker request rate.
    result["checked_at_utc"] = datetime.now(timezone.utc).isoformat()
    return result


def summarize(results: list[dict], expected: list[str]) -> dict:
    if len({r["date"] for r in results}) != len(results):
        raise ValueError("Duplicate report date")
    if set(r["date"] for r in results) - set(expected):
        raise ValueError("Unexpected report date")
    by_date = {r["date"]: r for r in results}
    missing = [d for d in expected if "sha256" not in by_date.get(d, {})]
    unparsed = [d for d in expected if "rows" not in by_date.get(d, {})]
    futures_bad = [d for d in expected if by_date.get(d, {}).get("index_futures_status") != "PASS"]
    return {"expected_sessions": len(expected), "processed_sessions": len(results),
            "downloaded_sessions": len(expected) - len(missing),
            "parsed_sessions": len(expected) - len(unparsed),
            "index_futures_pass_sessions": len(expected) - len(futures_bad),
            "source_download_complete": not missing,
            "source_date_and_schema_complete": not unparsed,
            "index_futures_arithmetic_complete": not futures_bad,
            "full_table_arithmetic_clean": len(results) == len(expected) and all(r["status"] == "PASS" for r in results),
            "status_counts": dict(Counter(r["status"] for r in results)),
            "missing_download_dates": missing, "unparsed_dates": unparsed,
            "index_futures_failed_or_missing_dates": futures_bad,
            "point_in_time_verified": False, "promotion_allowed": False,
            "activation_allowed": False, "returns_examined": False}


def run(offline: bool) -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    expected = required_dates()
    plan = {"sessions": expected, "fo_panel_sha256": digest(FO_PANEL),
            "calendar_basis": "existing_1729_session_FO_panel_equals_local_CM_archive",
            "independent_exchange_calendar_certified": False}
    plan_path = DEST / "session_plan.json"
    if plan_path.exists() and json.loads(plan_path.read_text()) != plan:
        raise ValueError("Session plan or source panel changed; review before replacing evidence")
    write_json(plan_path, plan)
    results = []
    suffix = "offline_" if offline else ""
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(lambda stamp: collect(stamp, offline), expected):
            results.append(result)
            if len(results) % 100 == 0 or len(results) == len(expected):
                progress = summarize(results, expected)
                write_json(DEST / f"{suffix}audit.json", {**progress, "sources": results})
                print(len(results), "/", len(expected), progress["status_counts"], flush=True)
    manifest = summarize(results, expected)
    rows = []
    for result in results:
        if "rows" not in result:
            continue
        for category in CATEGORIES:
            item = result["rows"][category]
            rows.append({"date": result["date"], "participant": category,
                         "index_futures_long": item["Future Index Long"],
                         "index_futures_short": item["Future Index Short"],
                         "full_table_status": result["status"],
                         "index_futures_status": result["index_futures_status"],
                         "source_sha256": result["sha256"],
                         "first_retrieved_at_utc": result["retrieved_at_utc"],
                         "historical_publication_at": "", "point_in_time_verified": False})
    panel = DEST / f"{suffix}index_futures_counts.csv"
    if rows:
        temporary = panel.with_suffix(".csv.tmp")
        with temporary.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        temporary.replace(panel)
    manifest.update(panel_rows=len(rows), panel_sha256=digest(panel) if rows else None,
                    collector_sha256=digest(Path(__file__)), parser_sha256=digest(OUT / "probe_sources.py"),
                    session_plan_sha256=digest(plan_path), audit_sha256=digest(DEST / f"{suffix}audit.json"))
    write_json(DEST / f"{suffix}manifest.json", manifest)


def demo() -> None:
    expected = ["2020-01-02", "2020-01-03"]
    valid = {"date": expected[0], "sha256": "test", "rows": {},
             "status": "FAIL_INTEGRITY", "index_futures_status": "PASS"}
    incomplete = summarize([valid], expected)
    assert not incomplete["source_download_complete"]
    assert incomplete["missing_download_dates"] == [expected[1]]
    complete = summarize([valid, dict(valid, date=expected[1])], expected)
    assert complete["index_futures_arithmetic_complete"]
    assert not complete["full_table_arithmetic_clean"] and not complete["point_in_time_verified"]
    bad = summarize([dict(valid, index_futures_status="FAIL_INTEGRITY")], expected)
    assert bad["index_futures_pass_sessions"] == 0
    try:
        summarize([valid, valid], expected)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate date accepted")
    print("PASS: missing dates, scope separation, failed futures and duplicate-date checks")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--offline", action="store_true")
    cli.add_argument("--demo", action="store_true")
    args = cli.parse_args()
    demo() if args.demo else run(args.offline)
