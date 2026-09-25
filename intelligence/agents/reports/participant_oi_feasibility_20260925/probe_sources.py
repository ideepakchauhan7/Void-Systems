"""Bounded public NSE participant-OI audit. No returns, signals or candidates."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from agents.shared.utils import write_json
from data.research.bhavcopy_backfill import DEFAULT_ROOT, stored_days

OUT = Path(__file__).resolve().parent
BASE = "https://nsearchives.nseindia.com/content/nsccl/"
CATEGORIES = ("client", "dii", "fii", "pro")
FIELDS = (
    "Client Type", "Future Index Long", "Future Index Short", "Future Stock Long",
    "Future Stock Short", "Option Index Call Long", "Option Index Put Long",
    "Option Index Call Short", "Option Index Put Short", "Option Stock Call Long",
    "Option Stock Put Long", "Option Stock Call Short", "Option Stock Put Short",
    "Total Long Contracts", "Total Short Contracts",
)
LONGS = (0, 2, 4, 5, 8, 9)
SHORTS = (1, 3, 6, 7, 10, 11)


def normalize(value: str) -> str:
    return " ".join(value.strip().lower().replace("_", " ").split())


def parse(payload: bytes, expected: date) -> dict:
    lines = payload.decode("utf-8-sig").splitlines()
    if not lines or "Participant wise Open Interest" not in lines[0]:
        raise ValueError("Not a participant open-interest CSV")
    # Recent titles have doubled quotes around a comma-containing date.
    match = re.search(r"as on ([A-Za-z]+) (\d{1,2})\s*,?\s*(\d{4})\b", lines[0].replace('"', ""))
    if not match:
        raise ValueError("Missing internal report date")
    internal = None
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            internal = datetime.strptime(f"{match[1]} {match[2]}, {match[3]}", fmt).date()
            break
        except ValueError:
            continue
    if internal != expected:
        raise ValueError(f"Internal date {internal} != requested {expected}")
    records = list(csv.reader(io.StringIO("\n".join(lines[1:]))))
    for row in records:
        while len(row) > len(FIELDS) and not row[-1].strip():
            row.pop()
    if not records or [normalize(x) for x in records[0]] != [normalize(x) for x in FIELDS]:
        raise ValueError("Unknown columns or column order")
    rows = {}
    for row in records[1:]:
        if not any(x.strip() for x in row):
            continue
        if len(row) != len(FIELDS):
            raise ValueError("Wrong row width")
        category = normalize(row[0])
        if category not in (*CATEGORIES, "total") or category in rows:
            raise ValueError(f"Unexpected or duplicate category: {category}")
        count_format = r"(?:\d+|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d?(?:,\d{2})*,\d{3})(?:\.0+)?"
        if not all(re.fullmatch(count_format, value.strip()) for value in row[1:]):
            raise ValueError("Counts must be nonnegative integers")
        rows[category] = [int(x.strip().split(".")[0].replace(",", "")) for x in row[1:]]
    if set(rows) != {*CATEGORIES, "total"}:
        raise ValueError("Missing participant categories or total")
    discrepancies = {}
    for category, values in rows.items():
        if sum(values[i] for i in LONGS) != values[12]:
            discrepancies[f"{category}: long row total mismatch"] = sum(values[i] for i in LONGS) - values[12]
        if sum(values[i] for i in SHORTS) != values[13]:
            discrepancies[f"{category}: short row total mismatch"] = sum(values[i] for i in SHORTS) - values[13]
    for i, field in enumerate(FIELDS[1:]):
        if sum(rows[k][i] for k in CATEGORIES) != rows["total"][i]:
            discrepancies[f"{field}: participant sum mismatch"] = sum(rows[k][i] for k in CATEGORIES) - rows["total"][i]
    for long_index, short_index in zip(LONGS, SHORTS):
        if rows["total"][long_index] != rows["total"][short_index]:
            discrepancies[f"{FIELDS[long_index + 1]}: market long/short mismatch"] = rows["total"][long_index] - rows["total"][short_index]
    future_errors = [key for key in discrepancies if key.startswith("Future Index ")]
    if min(rows["total"][:2]) <= 0:
        future_errors.append("Nonpositive total index futures OI")
    return {"internal_date": internal.isoformat(), "raw_header": records[0],
            "rows": {k: dict(zip(FIELDS[1:], v)) for k, v in rows.items()},
            "integrity_errors": list(discrepancies), "integrity_deltas_contracts": discrepancies,
            "index_futures_integrity_errors": future_errors,
            "index_futures_status": "FAIL_INTEGRITY" if future_errors else "PASS",
            "status": "FAIL_INTEGRITY" if discrepancies else "PASS"}


def sample_dates() -> dict[date, str]:
    sessions = stored_days(DEFAULT_ROOT)
    chosen = {}
    for year in range(2015, 2026):
        first = [d for d in sessions if d.year == year][:3]
        if len(first) != 3:
            raise ValueError(f"Insufficient local CM calendar dates for {year}")
        chosen.update((d, "first_three_local_CM_sessions_of_year") for d in first)
    for start, end, reason in (
        (date(2020, 3, 16), date(2020, 3, 27), "covid_block_local_CM_calendar"),
        (date(2024, 7, 1), date(2024, 7, 12), "bhavcopy_schema_transition_local_CM_calendar"),
        (date(2025, 3, 24), date(2025, 3, 28), "expiry_week_local_CM_calendar"),
        (date(2026, 9, 14), date(2026, 9, 18), "recent_local_CM_calendar"),
    ):
        block = [d for d in sessions if start <= d <= end]
        if not block:
            raise ValueError(f"No local calendar dates for {reason}")
        chosen.update((d, reason) for d in block)
    chosen.update({date(2011, 1, 3): "early_boundary_probe_calendar_unverified",
                   date(2012, 1, 2): "early_boundary_probe_calendar_unverified",
                   date(2013, 1, 2): "early_boundary_probe_calendar_unverified",
                   date(2014, 1, 2): "early_boundary_probe_calendar_unverified",
                   date(2026, 9, 24): "recent_probe_calendar_unverified"})
    return dict(sorted(chosen.items()))


def acquire(day: date, offline: bool) -> tuple[bytes, dict]:
    path = OUT / "raw" / f"fao_participant_oi_{day:%d%m%Y}.csv"
    meta_path = path.with_suffix(".meta.json")
    url = BASE + path.name
    allowed_urls = (url, url.replace("nsearchives.nseindia.com", "archives.nseindia.com"))
    if path.exists() and meta_path.exists():
        payload = path.read_bytes()
        metadata = json.loads(meta_path.read_text())
        if metadata["sha256"] != hashlib.sha256(payload).hexdigest() or metadata["url"] not in allowed_urls:
            raise ValueError("Cached source provenance mismatch")
        return payload, metadata
    if offline:
        raise FileNotFoundError("No cached source and metadata")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv"})
    try:
        response = urllib.request.urlopen(request, timeout=20)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        url = allowed_urls[1]
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv"})
        response = urllib.request.urlopen(request, timeout=20)
    with response:
        payload = response.read(1_000_001)
        if len(payload) > 1_000_000:
            raise ValueError("Unexpectedly large participant report")
        metadata = {"url": url, "requested_url": allowed_urls[0],
                    "primary_http_status": 404 if url != allowed_urls[0] else 200,
                    "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "headers": {k: response.headers.get(k) for k in
                                ("Last-Modified", "Date", "Content-Type", "ETag")}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    write_json(meta_path, metadata)
    time.sleep(0.15)
    return payload, metadata


def audit(offline: bool) -> None:
    plan_path = OUT / "sample_plan.json"
    if plan_path.exists():
        plan = json.loads(plan_path.read_text())
    else:
        plan = [{"date": d.isoformat(), "reason": reason} for d, reason in sample_dates().items()]
        write_json(plan_path, plan)
    results = []
    for item in plan:
        day = date.fromisoformat(item["date"])
        result = dict(item, url=BASE + f"fao_participant_oi_{day:%d%m%Y}.csv")
        try:
            payload, metadata = acquire(day, offline)
            result.update(metadata)
            result.update(parse(payload, day))
        except urllib.error.HTTPError as exc:
            result.update(status=f"UNRESOLVED_HTTP_{exc.code}", error="Not proof of a non-trading day")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, UnicodeError) as exc:
            result.update(status="UNRESOLVED_ERROR", error=str(exc))
        result["checked_at_utc"] = datetime.now(timezone.utc).isoformat()
        results.append(result)
        write_json(OUT / ("offline_audit.json" if offline else "audit.json"), {
            "scope": "bounded_source_audit_not_continuous_coverage",
            "requested_count": len(plan), "processed_count": len(results),
            "status_counts": dict(Counter(r["status"] for r in results)),
            "complete_dataset": False, "point_in_time_verified": False,
            "promotion_allowed": False, "activation_allowed": False, "sources": results})
        print(day, result["status"], "; ".join(result.get("integrity_errors", [])), flush=True)


def demo() -> None:
    """One runnable regression: reject bad dates, schema, counts and totals."""
    day = date(2020, 1, 2)
    title = '""Participant wise Open Interest (no. of contracts) in Equity Derivatives as on Jan 02, 2020""'
    header = ",".join(FIELDS).replace("Client Type", "CLIENT_TYPE")
    rows = [",".join([category, *(["1"] * 12), "6", "6"]) for category in CATEGORIES]
    rows.append(",".join(["TOTAL", *(["4"] * 12), "24", "24"]))
    source = "\n".join([title, header, *rows])
    assert parse(source.encode(), day)["status"] == "PASS"
    for variant in ("Jan 02 ,2020", "Jan 02 2020", "Jan 02,2020", "January 02, 2020", 'Jan 02,"2020"""'):
        assert parse(source.replace("Jan 02, 2020", variant).encode(), day)["status"] == "PASS"
    for broken, expected in (
        (source, date(2020, 1, 3)),
        (source.replace("Future Index Long", "Unknown"), day),
        (source.replace("client,1", "client,-1"), day),
        (source.replace("client,1", "client,1.5"), day),
        (source.replace("Jan 02, 2020", "Jan 02"), day),
        (source.replace("client,1", 'client,"1,2,3"'), day),
        ("\n".join(line + ",extra" for line in source.splitlines()), day),
        (source + "\n" + rows[0], day),
        ("\n".join([title, header, *rows[1:]]), day),
        ("<html>error</html>", day),
    ):
        try:
            parse(broken.encode(), expected)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid source accepted")
    assert parse(source.replace("client,1", "client,2").encode(), day)["status"] == "FAIL_INTEGRITY"
    assert parse(source.replace("client,1", "client,2").encode(), day)["index_futures_status"] == "FAIL_INTEGRITY"
    assert parse("\n".join(line + "," for line in source.splitlines()).encode(), day)["status"] == "PASS"
    formatted = source.replace("client,1", 'client,"1,00,001.00"')
    assert parse(formatted.encode(), day)["rows"]["client"]["Future Index Long"] == 100001
    option_fault = source.replace("client,1,1,1,1,1", "client,1,1,1,1,2")
    assert parse(option_fault.encode(), day)["status"] == "FAIL_INTEGRITY"
    assert parse(option_fault.encode(), day)["index_futures_status"] == "PASS"
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    response = io.BytesIO(source.encode())
    response.headers = {}
    with TemporaryDirectory() as folder, patch.dict(globals(), {"OUT": Path(folder)}):
        missing = urllib.error.HTTPError("https://nsearchives.nseindia.com/", 404, "missing", {}, None)
        with patch.object(urllib.request, "urlopen", side_effect=[missing, response]) as fetch:
            payload, metadata = acquire(day, False)
            assert fetch.call_count == 2 and metadata["primary_http_status"] == 404
            assert metadata["url"].startswith("https://archives.nseindia.com/")
        assert acquire(day, True)[0] == payload
        cached = Path(folder) / "raw" / "fao_participant_oi_02012020.csv"
        cached.write_bytes(b"tampered")
        try:
            acquire(day, True)
        except ValueError:
            pass
        else:
            raise AssertionError("Tampered cache accepted")
    print("PASS: parser, source fallback and cached-provenance checks")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--demo", action="store_true")
    cli.add_argument("--offline", action="store_true")
    args = cli.parse_args()
    demo() if args.demo else audit(args.offline)
