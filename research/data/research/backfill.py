from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlencode, urljoin
from urllib.request import HTTPCookieProcessor, Request, build_opener
from zoneinfo import ZoneInfo

from data.research.coverage import build_coverage_report
from data.research.data_lake import DataLakeWriter


IST = ZoneInfo("Asia/Kolkata")
NSE_HOME = "https://www.nseindia.com/"
NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 VOID SYSTEMS-Research-Backfill/1.0",
    "Accept": "application/json,text/csv,text/plain,*/*",
    "Referer": NSE_HOME,
}
ANNOUNCEMENT_KEYWORDS = {
    "corporate/agm_egm": ("agm", "egm", "annual general meeting", "extraordinary general meeting"),
    "corporate/ma_news": ("merger", "acquisition", "amalgamation", "scheme of arrangement", "takeover"),
    "corporate/promoter_trades": ("promoter", "sast", "regulation 29", "regulation 31", "encumbrance release"),
    "corporate/promoter_pledging": ("pledge", "pledging", "encumbrance"),
}
MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


@dataclass(frozen=True)
class BackfillResult:
    dataset: str
    window_start: str
    window_end: str
    status: str
    rows: int
    path: str
    reason: str = ""


class BackfillState:
    def __init__(self, path: str | Path = "research/data/lake/catalog/backfill.sqlite") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS windows (
                  dataset TEXT NOT NULL,
                  window_start TEXT NOT NULL,
                  window_end TEXT NOT NULL,
                  status TEXT NOT NULL,
                  rows INTEGER NOT NULL,
                  path TEXT NOT NULL,
                  attempts INTEGER NOT NULL DEFAULT 1,
                  last_error TEXT NOT NULL DEFAULT '',
                  updated_ns INTEGER NOT NULL,
                  PRIMARY KEY(dataset, window_start, window_end)
                )
                """
            )

    def completed(self, dataset: str, start: date, end: date) -> bool:
        with sqlite3.connect(self.path) as conn:
            row = conn.execute(
                """
                SELECT status FROM windows
                WHERE dataset=? AND window_start=? AND window_end=?
                """,
                (dataset, start.isoformat(), end.isoformat()),
            ).fetchone()
        return bool(row and str(row[0]) in {"OK", "EMPTY", "RAW"})

    def record(self, result: BackfillResult) -> None:
        with sqlite3.connect(self.path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            previous = conn.execute(
                """
                SELECT attempts FROM windows
                WHERE dataset=? AND window_start=? AND window_end=?
                """,
                (result.dataset, result.window_start, result.window_end),
            ).fetchone()
            attempts = int(previous[0]) + 1 if previous else 1
            conn.execute(
                """
                INSERT OR REPLACE INTO windows
                (dataset,window_start,window_end,status,rows,path,attempts,last_error,updated_ns)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (
                    result.dataset,
                    result.window_start,
                    result.window_end,
                    result.status,
                    result.rows,
                    result.path,
                    attempts,
                    result.reason,
                    time.time_ns(),
                ),
            )


class PublicDataClient:
    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self._primed = False

    def get_text(self, url: str, *, prime_nse: bool = False) -> tuple[int, str, str]:
        try:
            if prime_nse and not self._primed:
                self.opener.open(Request(NSE_HOME, headers=NSE_HEADERS), timeout=self.timeout).read()
                self._primed = True
            with self.opener.open(Request(url, headers=NSE_HEADERS), timeout=self.timeout) as response:
                status = int(getattr(response, "status", 200))
                body = response.read().decode("utf-8", errors="ignore")
                return status, body, ""
        except Exception as exc:
            return 0, "", str(exc)[:240]

    def get_json(self, url: str, *, prime_nse: bool = False) -> tuple[int, Any, str]:
        status, text, error = self.get_text(url, prime_nse=prime_nse)
        if error or status >= 400:
            return status, None, error or f"http_{status}"
        try:
            return status, json.loads(text), ""
        except Exception as exc:
            return status, {"raw_preview": text[:5000], "raw_length": len(text)}, f"non_json:{exc}"


def parse_iso_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def iter_windows(start: date, end: date, *, days: int) -> Iterable[tuple[date, date]]:
    cursor = start
    stride = max(1, days)
    while cursor <= end:
        window_end = min(end, cursor + timedelta(days=stride - 1))
        yield cursor, window_end
        cursor = window_end + timedelta(days=1)


def iter_weekdays(start: date, end: date) -> Iterable[date]:
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            yield cursor
        cursor += timedelta(days=1)


def api_dates(start: date, end: date) -> tuple[str, str]:
    return start.strftime("%d-%m-%Y"), end.strftime("%d-%m-%Y")


def payload_records(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("data", "rows", "records"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
        if payload:
            return [payload]
    return []


def augment_records(records: list[dict[str, Any]], *, source: str, start: date, end: date) -> list[dict[str, Any]]:
    output = []
    for row in records:
        item = dict(row)
        item.setdefault("backfill_source", source)
        item.setdefault("window_start", start.isoformat())
        item.setdefault("window_end", end.isoformat())
        item.setdefault("collected_ns", time.time_ns())
        output.append(item)
    return output


def _normalized_text(row: dict[str, Any]) -> str:
    return " ".join(str(value) for value in row.values()).lower()


def filter_keyword_records(records: list[dict[str, Any]], keywords: tuple[str, ...]) -> list[dict[str, Any]]:
    return [row for row in records if any(keyword in _normalized_text(row) for keyword in keywords)]


class CorporateEventsBackfill:
    ENDPOINTS = {
        "corporate/earnings_results": "api/corporates-financial-results",
        "corporate/actions": "api/corporates-corporateActions",
        "corporate/board_meetings": "api/corporate-board-meetings",
        "corporate/announcements_raw": "api/corporate-announcements",
        "corporate/promoter_pledging": "api/corporate-pledgedata",
    }

    def __init__(self, lake: DataLakeWriter, state: BackfillState, client: PublicDataClient) -> None:
        self.lake = lake
        self.state = state
        self.client = client

    def backfill(self, start: date, end: date, *, window_days: int, limit_windows: int = 0, resume: bool = True) -> list[BackfillResult]:
        results: list[BackfillResult] = []
        windows = list(iter_windows(start, end, days=window_days))
        if limit_windows:
            windows = windows[:limit_windows]
        for dataset, endpoint in self.ENDPOINTS.items():
            for window_start, window_end in windows:
                if resume and self.state.completed(dataset, window_start, window_end):
                    continue
                result = self._collect_window(dataset, endpoint, window_start, window_end)
                self.state.record(result)
                results.append(result)
        return results

    def _collect_window(self, dataset: str, endpoint: str, start: date, end: date) -> BackfillResult:
        from_date, to_date = api_dates(start, end)
        query = self._query_for(dataset, from_date, to_date)
        url = f"https://www.nseindia.com/{endpoint}?{query}"
        status, payload, error = self.client.get_json(url, prime_nse=True)
        if payload is None:
            return BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
        if error.startswith("non_json:"):
            records = augment_records(payload_records(payload), source=url, start=start, end=end)
            write = self.lake.write_jsonl(dataset, records, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
            return BackfillResult(dataset, start.isoformat(), end.isoformat(), "RAW", write.rows, str(write.path), error)
        records = augment_records(payload_records(payload), source=url, start=start, end=end)
        write = self.lake.write_parquet_or_jsonl(dataset, records, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        self._derive_filtered(dataset, records, start, end)
        return BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK" if records else "EMPTY", write.rows, str(write.path))

    def _query_for(self, dataset: str, from_date: str, to_date: str) -> str:
        if dataset == "corporate/promoter_pledging":
            return urlencode({"from_date": from_date, "to_date": to_date, "index": "equities"})
        if dataset == "corporate/earnings_results":
            return urlencode({"index": "equities", "period": "Quarterly"})
        return urlencode({"index": "equities", "from_date": from_date, "to_date": to_date})

    def _derive_filtered(self, dataset: str, records: list[dict[str, Any]], start: date, end: date) -> None:
        if dataset == "corporate/board_meetings":
            earnings = filter_keyword_records(records, ("financial results", "financial result", "results"))
            if earnings:
                self.lake.write_parquet_or_jsonl("corporate/earnings_dates", earnings, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        if dataset in {"corporate/actions", "corporate/announcements_raw"}:
            for target, keywords in ANNOUNCEMENT_KEYWORDS.items():
                filtered = filter_keyword_records(records, keywords)
                if filtered:
                    self.lake.write_parquet_or_jsonl(target, filtered, name=f"{start:%Y%m%d}_{end:%Y%m%d}")


class InstitutionalFlowBackfill:
    DEAL_ENDPOINTS = {
        "institutional/bulk_deals": "api/historical/bulk-deals",
        "institutional/block_deals": "api/historical/block-deals",
    }
    PARTICIPANT_ARCHIVES = {
        "participant_oi": "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{date}.csv",
        "participant_vol": "https://nsearchives.nseindia.com/content/nsccl/fao_participant_vol_{date}.csv",
    }

    def __init__(self, lake: DataLakeWriter, state: BackfillState, client: PublicDataClient) -> None:
        self.lake = lake
        self.state = state
        self.client = client

    def backfill_deals(self, start: date, end: date, *, window_days: int, limit_windows: int = 0, resume: bool = True) -> list[BackfillResult]:
        results: list[BackfillResult] = []
        windows = list(iter_windows(start, end, days=window_days))
        if limit_windows:
            windows = windows[:limit_windows]
        for dataset, endpoint in self.DEAL_ENDPOINTS.items():
            for window_start, window_end in windows:
                if resume and self.state.completed(dataset, window_start, window_end):
                    continue
                result = self._collect_deal_window(dataset, endpoint, window_start, window_end)
                self.state.record(result)
                results.append(result)
        return results

    def backfill_derivatives(self, start: date, end: date, *, limit_days: int = 0, resume: bool = True) -> list[BackfillResult]:
        results: list[BackfillResult] = []
        days = list(iter_weekdays(start, end))
        if limit_days:
            days = days[:limit_days]
        daily_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for trade_day in days:
            for kind, template in self.PARTICIPANT_ARCHIVES.items():
                dataset = f"institutional/fii_derivatives/{kind}"
                if resume and self.state.completed(dataset, trade_day, trade_day):
                    continue
                url = template.format(date=trade_day.strftime("%d%m%Y"))
                status, text, error = self.client.get_text(url)
                if error or status >= 400 or not text:
                    result = BackfillResult(dataset, trade_day.isoformat(), trade_day.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
                    self.state.record(result)
                    results.append(result)
                    continue
                rows = parse_csv_records(text, trade_day=trade_day, report_kind=kind, source_url=url)
                write = self.lake.write_parquet_or_jsonl(dataset, rows, name=f"{trade_day:%Y%m%d}")
                result = BackfillResult(dataset, trade_day.isoformat(), trade_day.isoformat(), "OK" if rows else "EMPTY", write.rows, str(write.path))
                self.state.record(result)
                results.append(result)
                if kind == "participant_oi":
                    daily_rows[trade_day.isoformat()].extend(rows)
        summaries = []
        for trade_day, rows in sorted(daily_rows.items()):
            summaries.extend(derive_fii_derivative_summaries(rows, trade_day))
        if summaries:
            summary_write = self.lake.write_parquet_or_jsonl("institutional/fii_derivatives", summaries, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
            derived_write = self.lake.write_parquet_or_jsonl("derived/institutional_flow", summaries, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
            synthetic = BackfillResult(
                "institutional/fii_derivatives",
                start.isoformat(),
                end.isoformat(),
                "OK",
                summary_write.rows,
                str(summary_write.path),
                f"derived_path={derived_write.path}",
            )
            self.state.record(synthetic)
            results.append(synthetic)
        return results

    def _collect_deal_window(self, dataset: str, endpoint: str, start: date, end: date) -> BackfillResult:
        from_date, to_date = api_dates(start, end)
        url = f"https://www.nseindia.com/{endpoint}?{urlencode({'from': from_date, 'to': to_date})}"
        status, payload, error = self.client.get_json(url, prime_nse=True)
        if payload is None:
            return BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
        if error.startswith("non_json:"):
            records = augment_records(payload_records(payload), source=url, start=start, end=end)
            write = self.lake.write_jsonl(dataset, records, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
            return BackfillResult(dataset, start.isoformat(), end.isoformat(), "RAW", write.rows, str(write.path), error)
        records = augment_records(payload_records(payload), source=url, start=start, end=end)
        write = self.lake.write_parquet_or_jsonl(dataset, records, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        return BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK" if records else "EMPTY", write.rows, str(write.path))


class SupplementalSourceBackfill:
    SEBI_RSS_URL = "https://www.sebi.gov.in/sebirss.xml"
    AMFI_MONTHLY_URL = "https://www.amfiindia.com/research-information/amfi-monthly"

    def __init__(self, lake: DataLakeWriter, state: BackfillState, client: PublicDataClient) -> None:
        self.lake = lake
        self.state = state
        self.client = client

    def collect_once(self, *, start: date, end: date, resume: bool = True) -> list[BackfillResult]:
        results = [
            self._collect_sebi_rss(start, end, resume=resume),
            self._collect_amfi_monthly_index(start, end, resume=resume),
            self._collect_large_deal_snapshot("institutional/bulk_deals", "bulk_deals", resume=resume),
            self._collect_large_deal_snapshot("institutional/block_deals", "block_deals", resume=resume),
        ]
        return [result for result in results if result is not None]

    def _collect_sebi_rss(self, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        dataset = "sentiment/sebi_filings"
        if resume and self.state.completed(dataset, start, end):
            return None
        status, text, error = self.client.get_text(self.SEBI_RSS_URL)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        try:
            root = ET.fromstring(text.encode("utf-8"))
            rows = []
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                summary = (item.findtext("description") or "").strip()
                link = (item.findtext("link") or "").strip()
                published = (item.findtext("pubDate") or "").strip()
                haystack = f"{title} {summary}".lower()
                rows.append(
                    {
                        "title": title,
                        "summary": summary[:1000],
                        "link": link,
                        "published": published,
                        "insider_related": any(token in haystack for token in ("insider", "pit", "prohibition of insider trading")),
                        "orders_or_circulars": any(token in haystack for token in ("order", "ruling", "circular")),
                        "collected_ns": time.time_ns(),
                        "window_start": start.isoformat(),
                        "window_end": end.isoformat(),
                    }
                )
        except Exception as exc:
            rows = [{"raw_preview": text[:5000], "parse_error": str(exc), "collected_ns": time.time_ns()}]
            write = self.lake.write_jsonl(dataset, rows, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
            result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "RAW", write.rows, str(write.path), "rss_parse_failed")
            self.state.record(result)
            return result
        write = self.lake.write_parquet_or_jsonl(dataset, rows, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK" if rows else "EMPTY", write.rows, str(write.path))
        self.state.record(result)
        return result

    def _collect_amfi_monthly_index(self, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        dataset = "institutional/amfi_flows"
        if resume and self.state.completed(dataset, start, end):
            return None
        status, text, error = self.client.get_text(self.AMFI_MONTHLY_URL)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        pattern = re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d{2}", re.IGNORECASE)
        months = []
        seen = set()
        for match in pattern.finditer(text):
            label = match.group(0).strip()
            if label.lower() in seen:
                continue
            seen.add(label.lower())
            months.append(
                {
                    "period": label,
                    "source_url": self.AMFI_MONTHLY_URL,
                    "collected_ns": time.time_ns(),
                    "note": "AMFI monthly index discovered; Excel/PDF file resolver remains the next adapter step.",
                }
            )
        if not months:
            months = [{"raw_preview": text[:5000], "collected_ns": time.time_ns(), "note": "amfi_monthly_index_nonempty_no_month_match"}]
            status_label = "RAW"
        else:
            status_label = "OK"
        write = self.lake.write_jsonl(dataset, months, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), status_label, write.rows, str(write.path))
        self.state.record(result)
        return result

    def _collect_large_deal_snapshot(self, dataset: str, index: str, *, resume: bool) -> BackfillResult | None:
        today = datetime.now(IST).date()
        if resume and self.state.completed(dataset, today, today):
            return None
        url = f"https://www.nseindia.com/api/snapshot-capital-market-largedeal?{urlencode({'index': index})}"
        status, payload, error = self.client.get_json(url, prime_nse=True)
        if payload is None:
            result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        records = augment_records(payload_records(payload), source=url, start=today, end=today)
        write = self.lake.write_parquet_or_jsonl(dataset, records, name=f"snapshot_{today:%Y%m%d}")
        result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "OK" if records else "EMPTY", write.rows, str(write.path), "current_day_snapshot")
        self.state.record(result)
        return result


class MacroEconomicBackfill:
    RSS_SOURCES = {
        "macro/rbi_policy": "https://www.rbi.org.in/pressreleases_rss.xml",
        "macro/us_fed": "https://www.federalreserve.gov/feeds/press_monetary.xml",
        "macro/us_nfp": "https://www.bls.gov/feed/empsit.rss",
        "macro/us_cpi": "https://www.bls.gov/feed/cpi.rss",
    }
    RELEASE_PAGES = {
        "macro/cpi": "https://www.mospi.gov.in/archive/press-release",
        "macro/iip": "https://www.mospi.gov.in/archive/press-release",
        "macro/gdp": "https://www.mospi.gov.in/press-release/1000",
        "macro/wpi": "https://eaindustry.nic.in/wpi_press_release_archive.asp",
    }
    RBI_HOME = "https://www.rbi.org.in/"
    PIB_TRADE_INDEX = "https://www.pib.gov.in/AllRelease.aspx?MenuId=23&PMO=1&lang=1&reg=1"
    EIA_BRENT_DAILY = "https://www.eia.gov/dnav/pet/hist/rbrteD.htm"
    IBJA_GOLD_RATES = "https://www.ibjarates.com/"

    def __init__(self, lake: DataLakeWriter, state: BackfillState, client: PublicDataClient) -> None:
        self.lake = lake
        self.state = state
        self.client = client

    def collect_once(self, *, start: date, end: date, resume: bool = True) -> list[BackfillResult]:
        results: list[BackfillResult] = []
        results.extend(self._collect_rbi_snapshot(start, end, resume=resume))
        for dataset, url in self.RSS_SOURCES.items():
            result = self._collect_rss(dataset, url, start, end, resume=resume)
            if result is not None:
                results.append(result)
        for dataset, url in self.RELEASE_PAGES.items():
            result = self._collect_release_page(dataset, url, start, end, resume=resume)
            if result is not None:
                results.append(result)
        for collector in (
            self._collect_trade_deficit_index,
            self._collect_brent_crude,
            self._collect_gold_snapshot,
        ):
            result = collector(start, end, resume=resume)
            if result is not None:
                results.append(result)
        rbi_policy_watermark = any(result.dataset == "macro/rbi_policy" and result.status in {"OK", "RAW"} for result in results)
        if rbi_policy_watermark:
            derived = self._derive_mpc_minutes(start, end)
            if derived is not None:
                results.append(derived)
        derived_spread = self._derive_credit_spread_proxy(start, end)
        if derived_spread is not None:
            results.append(derived_spread)
        return results

    def _collect_rbi_snapshot(self, start: date, end: date, *, resume: bool) -> list[BackfillResult]:
        today = datetime.now(IST).date()
        datasets = ("macro/rbi_repo_rate", "macro/inr_usd", "macro/gsec_yields")
        if resume and all(self.state.completed(dataset, today, today) for dataset in datasets):
            return []
        status, text, error = self.client.get_text(self.RBI_HOME)
        if error or status >= 400 or not text:
            blocked = []
            for dataset in datasets:
                result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
                self.state.record(result)
                blocked.append(result)
            return blocked
        repo = parse_rbi_repo_rate(text)
        usd = parse_rbi_usd_inr(text)
        gsecs = parse_rbi_gsec_yields(text)
        payloads = {
            "macro/rbi_repo_rate": [{"asof_date": today.isoformat(), "repo_rate_pct": repo, "source_url": self.RBI_HOME, "collected_ns": time.time_ns()}],
            "macro/inr_usd": [{"asof_date": today.isoformat(), "inr_per_usd": usd, "source_url": self.RBI_HOME, "collected_ns": time.time_ns()}],
            "macro/gsec_yields": [
                {"asof_date": today.isoformat(), "security": security, "yield_pct": yield_pct, "source_url": self.RBI_HOME, "collected_ns": time.time_ns()}
                for security, yield_pct in gsecs
            ],
        }
        results = []
        for dataset, rows in payloads.items():
            usable = [row for row in rows if any(value not in (None, "") for key, value in row.items() if key not in {"asof_date", "source_url", "collected_ns"})]
            write = self.lake.write_parquet_or_jsonl(dataset, usable, name=f"snapshot_{today:%Y%m%d}")
            result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "OK" if usable else "EMPTY", write.rows, str(write.path))
            self.state.record(result)
            results.append(result)
        return results

    def _collect_rss(self, dataset: str, url: str, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        if resume and self.state.completed(dataset, start, end):
            return None
        status, text, error = self.client.get_text(url)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        rows = parse_rss_items(text, dataset=dataset, source_url=url, start=start, end=end)
        write = self.lake.write_parquet_or_jsonl(dataset, rows, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK" if rows else "EMPTY", write.rows, str(write.path))
        self.state.record(result)
        return result

    def _collect_release_page(self, dataset: str, url: str, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        if resume and self.state.completed(dataset, start, end):
            return None
        status, text, error = self.client.get_text(url)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        rows = extract_release_index(dataset, url, text, start=start, end=end)
        write = self.lake.write_jsonl(dataset, rows, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK" if rows else "RAW", write.rows, str(write.path), "release_index_discovery")
        self.state.record(result)
        return result

    def _collect_trade_deficit_index(self, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        dataset = "macro/trade_deficit"
        if resume and self.state.completed(dataset, start, end):
            return None
        status, text, error = self.client.get_text(self.PIB_TRADE_INDEX)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        rows = extract_pib_trade_release_index(text, source_url=self.PIB_TRADE_INDEX, start=start, end=end)
        write = self.lake.write_jsonl(dataset, rows, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK" if rows else "EMPTY", write.rows, str(write.path), "pib_release_index")
        self.state.record(result)
        return result

    def _collect_brent_crude(self, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        dataset = "macro/brent_crude"
        if resume and self.state.completed(dataset, start, end):
            return None
        status, text, error = self.client.get_text(self.EIA_BRENT_DAILY)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        rows = parse_eia_brent_daily(text, source_url=self.EIA_BRENT_DAILY, start=start, end=end)
        write = self.lake.write_parquet_or_jsonl(dataset, rows, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK" if rows else "EMPTY", write.rows, str(write.path), "eia_daily_table")
        self.state.record(result)
        return result

    def _collect_gold_snapshot(self, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        dataset = "macro/gold"
        today = datetime.now(IST).date()
        if resume and self.state.completed(dataset, today, today):
            return None
        status, text, error = self.client.get_text(self.IBJA_GOLD_RATES)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        rows = parse_ibja_gold_rates(text, source_url=self.IBJA_GOLD_RATES, asof=today)
        write = self.lake.write_parquet_or_jsonl(dataset, rows, name=f"snapshot_{today:%Y%m%d}")
        result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "OK" if rows else "EMPTY", write.rows, str(write.path), "ibja_benchmark_snapshot")
        self.state.record(result)
        return result

    def _derive_mpc_minutes(self, start: date, end: date) -> BackfillResult | None:
        dataset = "macro/rbi_mpc_minutes"
        source_dir = Path("research/data/lake/normalized/macro/rbi_policy")
        if not source_dir.exists():
            return None
        matches = []
        for path in source_dir.rglob("*"):
            if path.suffix == ".jsonl":
                rows = []
                for line in path.open(encoding="utf-8"):
                    try:
                        rows.append(json.loads(line))
                    except Exception:
                        continue
            elif path.suffix == ".parquet":
                try:
                    import pandas as pd

                    rows = pd.read_parquet(path).to_dict(orient="records")
                except Exception:
                    continue
            else:
                continue
            for row in rows:
                title = str(row.get("title", "")).lower()
                summary = str(row.get("summary", "")).lower()
                if "minutes of the monetary policy committee" in title or "minutes of the monetary policy committee" in summary:
                    matches.append(row)
        if not matches:
            return None
        write = self.lake.write_parquet_or_jsonl(dataset, matches, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK", write.rows, str(write.path), "derived_from_rbi_policy_rss")
        self.state.record(result)
        return result

    def _derive_credit_spread_proxy(self, start: date, end: date) -> BackfillResult | None:
        dataset = "macro/credit_spreads"
        gsecs = load_latest_lake_records(Path("research/data/lake/normalized/macro/gsec_yields"))
        repos = load_latest_lake_records(Path("research/data/lake/normalized/macro/rbi_repo_rate"))
        if not gsecs or not repos:
            return None
        repo_rate = next((coerce_float(row.get("repo_rate_pct")) for row in repos if coerce_float(row.get("repo_rate_pct")) is not None), None)
        if repo_rate is None:
            return None
        target_year = datetime.now(IST).year + 10
        best_row = None
        best_distance = None
        for row in gsecs:
            security = str(row.get("security", ""))
            yield_pct = coerce_float(row.get("yield_pct"))
            match = re.search(r"(\d{4})$", security)
            if yield_pct is None or not match:
                continue
            maturity_year = int(match.group(1))
            distance = abs(maturity_year - target_year)
            if best_row is None or best_distance is None or distance < best_distance:
                best_row = (security, maturity_year, yield_pct)
                best_distance = distance
        if best_row is None:
            return None
        security, maturity_year, yield_pct = best_row
        spread_bps = round((yield_pct - repo_rate) * 100.0, 4)
        rows = [
            {
                "asof_date": datetime.now(IST).date().isoformat(),
                "spread_kind": "gsec_nearest_10y_minus_repo_proxy",
                "security": security,
                "maturity_year": maturity_year,
                "gsec_yield_pct": yield_pct,
                "repo_rate_pct": repo_rate,
                "spread_bps": spread_bps,
                "note": "Rate-spread proxy pending a licensed or public corporate credit curve adapter.",
                "collected_ns": time.time_ns(),
            }
        ]
        write = self.lake.write_parquet_or_jsonl(dataset, rows, name=f"{start:%Y%m%d}_{end:%Y%m%d}")
        result = BackfillResult(dataset, start.isoformat(), end.isoformat(), "OK", write.rows, str(write.path), "derived_rate_spread_proxy")
        self.state.record(result)
        return result


class SentimentNewsBackfill:
    BSE_MOBILE_CORPORATES = "https://m.bseindia.com/Corporates.aspx"

    def __init__(self, lake: DataLakeWriter, state: BackfillState, client: PublicDataClient) -> None:
        self.lake = lake
        self.state = state
        self.client = client

    def collect_once(self, *, start: date, end: date, resume: bool = True) -> list[BackfillResult]:
        results: list[BackfillResult] = []
        bse = self._collect_bse_filings(start, end, resume=resume)
        if bse is not None:
            results.append(bse)
        feature = self._write_sentiment_feature_snapshot(start, end)
        if feature is not None:
            results.append(feature)
        return results

    def _collect_bse_filings(self, start: date, end: date, *, resume: bool) -> BackfillResult | None:
        dataset = "sentiment/bse_filings"
        today = datetime.now(IST).date()
        if resume and self.state.completed(dataset, today, today):
            return None
        status, text, error = self.client.get_text(self.BSE_MOBILE_CORPORATES)
        if error or status >= 400 or not text:
            result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "BLOCKED", 0, "", error or f"http_{status}")
            self.state.record(result)
            return result
        rows = parse_bse_mobile_filings(text, source_url=self.BSE_MOBILE_CORPORATES, asof=today)
        write = self.lake.write_parquet_or_jsonl(dataset, rows, name=f"snapshot_{today:%Y%m%d}")
        result = BackfillResult(dataset, today.isoformat(), today.isoformat(), "OK" if rows else "EMPTY", write.rows, str(write.path), "bse_mobile_corporates_snapshot")
        self.state.record(result)
        return result

    def _write_sentiment_feature_snapshot(self, start: date, end: date) -> BackfillResult | None:
        latest_sources = {
            "nse_filings": load_latest_lake_records(Path("research/data/lake/normalized/corporate/announcements_raw")),
            "bse_filings": load_latest_lake_records(Path("research/data/lake/normalized/sentiment/bse_filings")),
            "sebi_rss": load_latest_lake_records(Path("research/data/lake/normalized/sentiment/sebi_filings")),
            "market_news": load_latest_lake_records(Path("research/data/lake/raw/alternative/news_rss")),
        }
        if not any(latest_sources.values()):
            return None
        payload = build_sentiment_feature_snapshot(latest_sources, asof=datetime.now(IST).date())
        date_key = datetime.now(IST).strftime("%Y%m%d")
        analytics_path = Path("research/data/analytics/research") / f"sentiment_feature_snapshot_{date_key}.json"
        write_atomic_json(analytics_path, payload)
        write_atomic_json(Path("intelligence/agents/signals/research_sentiment_features.json"), payload)
        lake_write = self.lake.write_json("features/sentiment_event_summary", payload, name=f"snapshot_{date_key}")
        result = BackfillResult(
            "features/sentiment_event_summary",
            start.isoformat(),
            end.isoformat(),
            "OK",
            lake_write.rows,
            str(lake_write.path),
            f"analytics_path={analytics_path}",
        )
        self.state.record(result)
        return result


def parse_rss_items(text: str, *, dataset: str, source_url: str, start: date, end: date) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except Exception:
        return [{"dataset": dataset, "source_url": source_url, "raw_preview": text[:5000], "parse_error": "rss_parse_failed", "collected_ns": time.time_ns()}]
    rows = []
    items = root.findall(".//item")
    if not items:
        items = [node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "entry"]
    for item in items:
        title = _find_xml_text(item, "title")
        summary = _find_xml_text(item, "description") or _find_xml_text(item, "summary") or _find_xml_text(item, "content")
        link = _find_xml_text(item, "link")
        if not link:
            for child in item:
                if child.tag.rsplit("}", 1)[-1] == "link":
                    link = (child.attrib.get("href") or "").strip()
                    if link:
                        break
        published = _find_xml_text(item, "pubDate") or _find_xml_text(item, "published") or _find_xml_text(item, "updated")
        rows.append(
            {
                "dataset": dataset,
                "title": title,
                "summary": summary[:1500],
                "link": link,
                "published": published,
                "source_url": source_url,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "collected_ns": time.time_ns(),
            }
        )
    return rows


def extract_release_index(dataset: str, url: str, text: str, *, start: date, end: date) -> list[dict[str, Any]]:
    lowered = text.lower()
    rules = {
        "macro/cpi": ("cpi", "consumer price"),
        "macro/iip": ("iip", "industrial production"),
        "macro/gdp": ("gdp", "gross domestic product"),
        "macro/wpi": ("jan-", "feb-", "mar-", "apr-", "may-", "jun-", "jul-", "aug-", "sep-", "oct-", "nov-", "dec-", "wpi"),
        "macro/trade_deficit": ("foreign trade", "trade", "deficit", "imports", "exports"),
    }
    snippets: list[str] = []
    for line in re.sub(r"<[^>]+>", "\n", text).splitlines():
        clean = " ".join(line.split())
        if not clean:
            continue
        haystack = clean.lower()
        if any(token in haystack for token in rules.get(dataset, ())):
            snippets.append(clean[:500])
    if not snippets and lowered:
        snippets = [lowered[:500]]
    seen = set()
    rows = []
    for snippet in snippets:
        key = snippet.lower()
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "dataset": dataset,
                "release_hint": snippet,
                "source_url": url,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "collected_ns": time.time_ns(),
            }
        )
    return rows[:500]


def extract_pib_trade_release_index(text: str, *, source_url: str, start: date, end: date) -> list[dict[str, Any]]:
    rows = []
    seen = set()
    anchor_pattern = re.compile(
        r"<a\s+title='(?P<title>[^']+)'\s+href='(?P<href>/PressReleseDetail\.aspx\?PRID=\d+)'[^>]*>.*?</a>\s*"
        r"<span class='publishdatesmall'>Posted on:\s*(?P<posted>[^<]+)</span>",
        re.IGNORECASE | re.DOTALL,
    )
    trade_tokens = ("foreign trade", "total exports", "trade balance", "trade deficit", "cumulative exports")
    for match in anchor_pattern.finditer(text):
        title = " ".join(re.sub(r"<[^>]+>", " ", match.group("title")).split())
        haystack = title.lower()
        if not any(token in haystack for token in trade_tokens):
            continue
        release_url = f"https://www.pib.gov.in{match.group('href')}"
        if release_url in seen:
            continue
        seen.add(release_url)
        rows.append(
            {
                "dataset": "macro/trade_deficit",
                "title": title,
                "posted_on": " ".join(match.group("posted").split()),
                "release_url": release_url,
                "source_url": source_url,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "collected_ns": time.time_ns(),
            }
        )
    return rows


def parse_bse_mobile_filings(text: str, *, source_url: str, asof: date) -> list[dict[str, Any]]:
    rows = []
    seen = set()
    pattern = re.compile(
        r"<a\s+href='(?P<href>MAnnDet\.aspx\?[^']+)'[^>]*class='announcelink'[^>]*>(?P<title>.*?)</a>",
        re.IGNORECASE | re.DOTALL,
    )
    for match in pattern.finditer(text):
        href = match.group("href")
        detail_url = urljoin(source_url, href)
        if detail_url in seen:
            continue
        seen.add(detail_url)
        display = strip_html_text(match.group("title"))
        company, subject, published = parse_bse_mobile_display(display)
        rows.append(
            {
                "asof_date": asof.isoformat(),
                "company": company,
                "subject": subject,
                "published_display": published,
                "detail_url": detail_url,
                "source_url": source_url,
                "collected_ns": time.time_ns(),
            }
        )
    return rows


def parse_bse_mobile_display(display: str) -> tuple[str, str, str]:
    published = ""
    company_subject = display.strip()
    published_match = re.match(
        r"(?P<head>.*)\s+,\s+(?P<day>[A-Za-z]{3}\s+\d{1,2}\s+\d{4})\s+,\s+(?P<time>.+)$",
        company_subject,
    )
    if published_match:
        company_subject = published_match.group("head").strip()
        published = f"{published_match.group('day').strip()} {published_match.group('time').strip()}"
    elif " , " in company_subject:
        company_subject, published = company_subject.rsplit(" , ", 1)
    if " -" in company_subject:
        company, subject = company_subject.split(" -", 1)
    else:
        company, subject = "", company_subject
    return company.strip(), subject.strip(), published.strip()


def parse_eia_brent_daily(text: str, *, source_url: str, start: date, end: date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    row_pattern = re.compile(
        r"<tr>\s*"
        r"<td class='B6'>&nbsp;&nbsp;(?P<label>\d{4}\s+[A-Za-z]{3}-\s*\d{1,2}\s+to\s+[A-Za-z]{3}-\s*\d{1,2})</td>\s*"
        r"(?P<cells>(?:<td class='B3'>.*?</td>\s*){5})"
        r"</tr>",
        re.IGNORECASE | re.DOTALL,
    )
    cell_pattern = re.compile(r"<td class='B3'>(?P<value>.*?)</td>", re.IGNORECASE | re.DOTALL)
    label_pattern = re.compile(
        r"(?P<year>\d{4})\s+(?P<start_month>[A-Za-z]{3})-\s*(?P<start_day>\d{1,2})\s+to\s+"
        r"(?P<end_month>[A-Za-z]{3})-\s*(?P<end_day>\d{1,2})",
        re.IGNORECASE,
    )
    for match in row_pattern.finditer(text):
        label = " ".join(match.group("label").replace("&nbsp;", " ").split())
        parsed = label_pattern.search(label)
        if not parsed:
            continue
        try:
            week_start = datetime.strptime(
                f"{parsed.group('year')} {parsed.group('start_month')} {parsed.group('start_day')}",
                "%Y %b %d",
            ).date()
        except ValueError:
            continue
        cells = [strip_html_text(cell.group("value")) for cell in cell_pattern.finditer(match.group("cells"))]
        if len(cells) != 5:
            continue
        for offset, value in enumerate(cells):
            observation_date = week_start + timedelta(days=offset)
            if observation_date < start or observation_date > end:
                continue
            price = coerce_float(value)
            if price is None:
                continue
            rows.append(
                {
                    "observation_date": observation_date.isoformat(),
                    "usd_per_barrel": price,
                    "week_label": label,
                    "weekday_offset": offset,
                    "source_url": source_url,
                    "collected_ns": time.time_ns(),
                }
            )
    return rows


def parse_ibja_gold_rates(text: str, *, source_url: str, asof: date) -> list[dict[str, Any]]:
    rows = []
    for purity in ("999", "995", "916", "750", "585"):
        am = _extract_span_number(text, f"lblGold{purity}_AM")
        pm = _extract_span_number(text, f"lblGold{purity}_PM")
        if am is None and pm is None:
            continue
        rows.append(
            {
                "asof_date": asof.isoformat(),
                "metal": "gold",
                "purity": purity,
                "am_rate_per_10g_inr": am,
                "pm_rate_per_10g_inr": pm,
                "source_url": source_url,
                "collected_ns": time.time_ns(),
            }
        )
    pdf_match = re.search(r'href="(?P<href>[^"]*30DaysPdf[^"]+)"', text, flags=re.IGNORECASE)
    if pdf_match:
        archive_url = urljoin(source_url, pdf_match.group("href"))
        for row in rows:
            row["archive_30d_url"] = archive_url
    return rows


def _find_xml_text(node: ET.Element, name: str) -> str:
    for child in node.iter():
        if child.tag.rsplit("}", 1)[-1] == name:
            return "".join(child.itertext()).strip()
    return ""


def strip_html_text(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", text).split())


def _extract_span_number(text: str, span_id: str) -> float | None:
    match = re.search(rf'<span id="{re.escape(span_id)}">\s*([0-9]+(?:\.[0-9]+)?)\s*</span>', text, flags=re.IGNORECASE)
    return float(match.group(1)) if match else None


def coerce_float(value: Any) -> float | None:
    text = str(value or "").strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def load_latest_lake_records(root: Path) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    files = [path for path in root.rglob("*") if path.suffix in {".jsonl", ".parquet"}]
    if not files:
        return []
    latest = max(files, key=lambda path: path.stat().st_mtime_ns)
    if latest.suffix == ".jsonl":
        rows = []
        for line in latest.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
        return rows
    try:
        import pandas as pd

        return pd.read_parquet(latest).to_dict(orient="records")
    except Exception:
        return []


def build_sentiment_feature_snapshot(sources: dict[str, list[dict[str, Any]]], *, asof: date) -> dict[str, Any]:
    theme_tokens = {
        "earnings": ("result", "earnings", "financial"),
        "capital_action": ("dividend", "bonus", "split", "rights", "record date"),
        "management": ("resignation", "appointment", "director", "management"),
        "deal_activity": ("acquisition", "merger", "amalgamation", "investment"),
        "regulatory": ("sebi", "order", "circular", "regulation", "lodr"),
        "investor_event": ("investor presentation", "analyst", "conference call", "institutional investor"),
    }
    source_counts = {name: len(rows) for name, rows in sources.items()}
    theme_counts: Counter[str] = Counter()
    source_theme_counts: dict[str, Counter[str]] = defaultdict(Counter)
    symbol_counts: Counter[str] = Counter()
    notable: list[dict[str, Any]] = []
    for source, rows in sources.items():
        for row in rows:
            text = sentiment_row_text(row)
            lowered = text.lower()
            for theme, tokens in theme_tokens.items():
                if any(token in lowered for token in tokens):
                    theme_counts[theme] += 1
                    source_theme_counts[source][theme] += 1
            symbol = first_present(row, ("symbol", "company", "scrip", "Security", "issuer"))
            if symbol:
                symbol_counts[symbol] += 1
            if len(notable) < 20 and any(token in lowered for token in ("resignation", "acquisition", "order", "circular", "result", "dividend")):
                notable.append(
                    {
                        "source": source,
                        "headline": first_present(row, ("subject", "title", "summary", "desc", "headline"))[:240],
                        "symbol": symbol,
                    }
                )
    return {
        "asof_date": asof.isoformat(),
        "ts_ns": time.time_ns(),
        "source_counts": source_counts,
        "theme_counts": dict(sorted(theme_counts.items())),
        "source_theme_counts": {name: dict(sorted(counter.items())) for name, counter in sorted(source_theme_counts.items())},
        "top_entities": [{"entity": key, "count": value} for key, value in symbol_counts.most_common(20)],
        "notable_events": notable,
    }


def sentiment_row_text(row: dict[str, Any]) -> str:
    return " ".join(
        str(row.get(key, ""))
        for key in ("subject", "title", "summary", "desc", "headline", "company", "symbol", "category")
        if row.get(key)
    )


def first_present(row: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def write_atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def parse_rbi_repo_rate(text: str) -> float | None:
    cleaned = strip_html_text(text)
    match = re.search(r"Policy\s*Repo\s*Rate\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*%", cleaned, re.IGNORECASE)
    return float(match.group(1)) if match else None


def parse_rbi_usd_inr(text: str) -> float | None:
    cleaned = strip_html_text(text)
    match = re.search(r"INR\s*/\s*1\s*USD\s*:\s*([0-9]+(?:\.[0-9]+)?)", cleaned, re.IGNORECASE)
    return float(match.group(1)) if match else None


def parse_rbi_gsec_yields(text: str) -> list[tuple[str, float]]:
    cleaned = strip_html_text(text)
    rows = []
    for security, yield_text in re.findall(r"([0-9.]+%\s*GS\s*\d{4})\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*%", cleaned, flags=re.IGNORECASE):
        rows.append((security.strip(), float(yield_text)))
    return rows[:20]


def parse_csv_records(text: str, *, trade_day: date, report_kind: str, source_url: str) -> list[dict[str, Any]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    header_idx = 0
    for idx, line in enumerate(lines):
        lower = line.lower()
        if "," in line and ("client type" in lower or "clienttype" in lower):
            header_idx = idx
            break
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
    rows = []
    for raw in reader:
        if not raw:
            continue
        item = {clean_key(key): coerce_value(value) for key, value in raw.items() if key}
        client = str(item.get("client_type", "")).strip()
        if not client:
            continue
        item["trade_date"] = trade_day.isoformat()
        item["report_kind"] = report_kind
        item["source_url"] = source_url
        item["collected_ns"] = time.time_ns()
        rows.append(item)
    return rows


def clean_key(value: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return text or "field"


def coerce_value(value: Any) -> Any:
    text = str(value or "").strip()
    compact = text.replace(",", "")
    try:
        if compact and re.fullmatch(r"-?\d+", compact):
            return int(compact)
        if compact and re.fullmatch(r"-?\d+\.\d+", compact):
            return float(compact)
    except Exception:
        return text
    return text


def derive_fii_derivative_summaries(rows: list[dict[str, Any]], trade_day: str) -> list[dict[str, Any]]:
    summaries = []
    for row in rows:
        client_type = str(row.get("client_type", "")).upper()
        if "FII" not in client_type:
            continue
        numeric = {key: float(value) for key, value in row.items() if isinstance(value, (int, float))}
        long_total = sum(value for key, value in numeric.items() if key.endswith("_long"))
        short_total = sum(value for key, value in numeric.items() if key.endswith("_short"))
        future_index_long = find_metric(numeric, ("future", "index", "long"))
        future_index_short = find_metric(numeric, ("future", "index", "short"))
        option_long = sum(value for key, value in numeric.items() if "option" in key and key.endswith("_long"))
        option_short = sum(value for key, value in numeric.items() if "option" in key and key.endswith("_short"))
        summaries.append(
            {
                "trade_date": trade_day,
                "client_type": client_type,
                "future_index_long": future_index_long,
                "future_index_short": future_index_short,
                "fii_index_futures_net": future_index_long - future_index_short,
                "option_long": option_long,
                "option_short": option_short,
                "fii_options_net": option_long - option_short,
                "total_long": long_total,
                "total_short": short_total,
                "fii_long_short_ratio": round(long_total / short_total, 8) if short_total else None,
                "source_report_kind": row.get("report_kind", ""),
                "collected_ns": time.time_ns(),
            }
        )
    return summaries


def find_metric(metrics: dict[str, float], needles: tuple[str, ...]) -> float:
    for key, value in metrics.items():
        if all(needle in key for needle in needles):
            return float(value)
    return 0.0


def write_summary(results: list[BackfillResult], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    status_counts: dict[str, int] = defaultdict(int)
    for result in results:
        status_counts[result.status] += 1
    payload = {
        "ts_ns": time.time_ns(),
        "ts_ist": datetime.now(IST).isoformat(),
        "result_count": len(results),
        "status_counts": dict(status_counts),
        "results": [asdict(result) for result in results],
    }
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


def run_backfill(args: argparse.Namespace) -> list[BackfillResult]:
    start = parse_iso_date(args.start)
    end = parse_iso_date(args.end)
    lake = DataLakeWriter(args.lake_root)
    state = BackfillState(args.state_db)
    client = PublicDataClient(timeout=args.timeout)
    results: list[BackfillResult] = []
    if args.mode in {"all", "institutional"}:
        institutional = InstitutionalFlowBackfill(lake, state, client)
        results.extend(
            institutional.backfill_deals(
                start,
                end,
                window_days=args.window_days,
                limit_windows=args.limit_windows,
                resume=not args.no_resume,
            )
        )
        results.extend(
            institutional.backfill_derivatives(
                start,
                end,
                limit_days=args.limit_days,
                resume=not args.no_resume,
            )
        )
        results.extend(SupplementalSourceBackfill(lake, state, client).collect_once(start=start, end=end, resume=not args.no_resume))
    if args.mode in {"all", "corporate"}:
        results.extend(
            CorporateEventsBackfill(lake, state, client).backfill(
                start,
                end,
                window_days=args.window_days,
                limit_windows=args.limit_windows,
                resume=not args.no_resume,
            )
        )
    if args.mode in {"all", "macro"}:
        results.extend(MacroEconomicBackfill(lake, state, client).collect_once(start=start, end=end, resume=not args.no_resume))
    if args.mode in {"all", "sentiment"}:
        results.extend(SentimentNewsBackfill(lake, state, client).collect_once(start=start, end=end, resume=not args.no_resume))
    date_key = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    summary_path = Path(args.summary_dir) / f"research_backfill_{date_key}.json"
    write_summary(results, summary_path)
    build_coverage_report()
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Resumable institutional-flow, corporate-event, macro, and sentiment research backfill.")
    today = datetime.now(IST).date()
    parser.add_argument("--start", default=(today - timedelta(days=7)).isoformat())
    parser.add_argument("--end", default=today.isoformat())
    parser.add_argument("--mode", choices=("all", "institutional", "corporate", "macro", "sentiment"), default="all")
    parser.add_argument("--window-days", type=int, default=31)
    parser.add_argument("--limit-windows", type=int, default=0)
    parser.add_argument("--limit-days", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--lake-root", default="research/data/lake")
    parser.add_argument("--state-db", default="research/data/lake/catalog/backfill.sqlite")
    parser.add_argument("--summary-dir", default="research/data/analytics/research/backfills")
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()
    results = run_backfill(args)
    counts: dict[str, int] = defaultdict(int)
    for result in results:
        counts[result.status] += 1
    print(json.dumps({"results": len(results), "status_counts": dict(counts)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
