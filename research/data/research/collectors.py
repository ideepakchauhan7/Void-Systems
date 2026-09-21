from __future__ import annotations

import asyncio
import json
import os
import time
import xml.etree.ElementTree as ET
from http.cookiejar import CookieJar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen
from zoneinfo import ZoneInfo

from data.research.data_lake import DataLakeWriter
from data.research.universe_manager import UniverseManager


IST = ZoneInfo("Asia/Kolkata")


def _load_dotenv(path: str | Path = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _token() -> str:
    _load_dotenv()
    token = os.getenv("UPSTOX_ACCESS_TOKEN")
    if token:
        return token

    # Reuse the encrypted vault maintained by auth_token_agent.py / the C++
    # connector.  Plaintext token files are deliberately ignored.
    try:
        from agents.shared.upstox_token_vault import TokenVaultError, decrypt_token_envelope, is_encrypted_envelope
    except ImportError:
        try:
            from intelligence.agents.shared.upstox_token_vault import (
                TokenVaultError,
                decrypt_token_envelope,
                is_encrypted_envelope,
            )
        except ImportError:
            return ""

    secret = os.getenv("UPSTOX_SECRET_KEY") or os.getenv("UPSTOX_API_SECRET", "")
    if not secret:
        return ""
    configured = os.getenv("UPSTOX_TOKEN_FILE") or os.getenv("UPSTOX_TOKEN_JSON")
    paths = [Path(configured)] if configured else []
    paths.extend((Path("runtime/upstox_token.json"), Path("runtime/upstox_token.enc")))
    seen: set[Path] = set()
    for path in paths:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            raw = path.read_text(encoding="utf-8")
            if not is_encrypted_envelope(raw):
                continue
            payload = json.loads(decrypt_token_envelope(raw, secret))
            token = payload.get("access_token") if isinstance(payload, dict) else None
            if isinstance(token, str) and token:
                return token
        except (OSError, TypeError, ValueError, TokenVaultError):
            continue
    return ""


@dataclass(frozen=True)
class CollectorResult:
    name: str
    status: str
    rows: int
    path: str
    reason: str = ""


class UpstoxResearchClient:
    def __init__(self, base_url: str = "https://api.upstox.com", timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.access_token = _token()
        self.error_samples: list[str] = []

    def available(self) -> bool:
        return bool(self.access_token)

    async def get_json(self, path_or_url: str) -> tuple[int, dict[str, Any] | list[Any] | None, str]:
        if not self.access_token and "upstox.com" in path_or_url:
            return 0, None, "missing_upstox_access_token"
        url = path_or_url if path_or_url.startswith("http") else f"{self.base_url}{path_or_url}"
        headers = {"Accept": "application/json", "User-Agent": "VOID SYSTEMS-Research/1.0"}
        if "upstox.com" in url and self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        try:
            import httpx

            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
                response = await client.get(url, headers=headers)
                if response.status_code >= 400:
                    return response.status_code, None, response.text[:180]
                return response.status_code, response.json(), ""
        except Exception as exc:
            try:
                request = Request(url, headers=headers)
                with urlopen(request, timeout=self.timeout) as response:
                    status = int(getattr(response, "status", 200))
                    raw = response.read().decode("utf-8", errors="ignore")
                    if status >= 400:
                        return status, None, raw[:180]
                    return status, json.loads(raw), ""
            except Exception as fallback_exc:
                reason = str(fallback_exc)[:180] or str(exc)[:180]
                return 0, None, reason

    async def historical_candles(self, instrument_key: str, interval: str, days: int) -> list[dict[str, Any]]:
        end = date.today()
        start = end - timedelta(days=max(1, days))
        encoded = quote(instrument_key, safe="")
        path = f"/v2/historical-candle/{encoded}/{interval}/{end.isoformat()}/{start.isoformat()}"
        status, payload, reason = await self.get_json(path)
        if status >= 400 or not isinstance(payload, dict):
            if reason or status:
                self._remember_error(instrument_key, status, reason)
            return []
        raw = payload.get("data", {}).get("candles", [])
        out = []
        for candle in raw:
            if isinstance(candle, list) and len(candle) >= 5:
                out.append(
                    {
                        "instrument_key": instrument_key,
                        "interval": interval,
                        "ts": candle[0],
                        "open": candle[1],
                        "high": candle[2],
                        "low": candle[3],
                        "close": candle[4],
                        "volume": candle[5] if len(candle) > 5 else 0,
                        "oi": candle[6] if len(candle) > 6 else 0,
                    }
                )
        return out

    async def historical_candles_v3(
        self, instrument_key: str, unit: str, interval: int, from_date: date, to_date: date
    ) -> tuple[list[dict[str, Any]], str]:
        """V3 candle API: supports intraday (minutes/hours) history over an explicit
        date range, unlike the V2 method above which only takes a day-count ending
        today. Path order is to_date before from_date, per Upstox's V3 spec. Returns
        (candles, error_reason); error_reason is empty on success."""
        if not self.access_token:
            return [], "missing_upstox_access_token"
        encoded = quote(instrument_key, safe="")
        path = f"/v3/historical-candle/{encoded}/{unit}/{interval}/{to_date.isoformat()}/{from_date.isoformat()}"
        status, payload, reason = await self.get_json(path)
        if status >= 400 or not isinstance(payload, dict):
            reason = reason or f"http_{status}"
            self._remember_error(instrument_key, status, reason)
            return [], reason
        raw = payload.get("data", {}).get("candles", [])
        out = []
        for candle in raw:
            if isinstance(candle, list) and len(candle) >= 5:
                out.append(
                    {
                        "instrument_key": instrument_key,
                        "unit": unit,
                        "interval": interval,
                        "ts": candle[0],
                        "open": candle[1],
                        "high": candle[2],
                        "low": candle[3],
                        "close": candle[4],
                        "volume": candle[5] if len(candle) > 5 else 0,
                        "oi": candle[6] if len(candle) > 6 else 0,
                    }
                )
        return out, ""

    def _remember_error(self, instrument_key: str, status: int, reason: str) -> None:
        if len(self.error_samples) < 10:
            self.error_samples.append(f"{instrument_key}: status={status} reason={reason[:120]}")


class InstrumentSnapshotCollector:
    def __init__(self, universe: UniverseManager, lake: DataLakeWriter) -> None:
        self.universe = universe
        self.lake = lake

    async def collect(self) -> CollectorResult:
        rows = self.universe.load_instruments()
        result = self.lake.write_parquet_or_jsonl("reference/instruments", rows, name="instrument_master")
        return CollectorResult("instrument_snapshot", "OK", result.rows, str(result.path))


class OptionChainCollector:
    def __init__(self, universe: UniverseManager, lake: DataLakeWriter) -> None:
        self.universe = universe
        self.lake = lake

    async def collect_static_chains(self) -> CollectorResult:
        rows = self.universe.load_instruments()
        enriched = [self.universe._enrich(row, {}) for row in rows]
        chains: dict[tuple[str, str, str], dict[str, Any]] = {}
        for row in enriched:
            if row.get("derivative_kind") != "option":
                continue
            key = (str(row.get("segment") or ""), str(row.get("underlying") or ""), str(row.get("expiry") or ""))
            chain = chains.setdefault(
                key,
                {
                    "ts_ns": time.time_ns(),
                    "segment": key[0],
                    "underlying": key[1],
                    "expiry": key[2],
                    "expiry_days": row.get("expiry_days"),
                    "lot_size": row.get("lot_size", 0),
                    "ce_count": 0,
                    "pe_count": 0,
                    "strikes": {},
                },
            )
            strike_key = str(row.get("strike") or 0.0)
            strike = chain["strikes"].setdefault(strike_key, {})
            option_type = str(row.get("type") or "").upper()
            strike[option_type] = {
                "instrument_key": row.get("instrument_key"),
                "score": row.get("research_score"),
                "tier": row.get("research_tier"),
            }
            if option_type == "CE":
                chain["ce_count"] += 1
            elif option_type == "PE":
                chain["pe_count"] += 1
        records = []
        for chain in chains.values():
            strikes = sorted((float(k), v) for k, v in chain["strikes"].items())
            chain["strike_count"] = len(strikes)
            chain["min_strike"] = strikes[0][0] if strikes else 0.0
            chain["max_strike"] = strikes[-1][0] if strikes else 0.0
            chain["strikes"] = {str(k): v for k, v in strikes}
            records.append(chain)
        result = self.lake.write_jsonl("options/static_chains", records, name="chains", normalized=False)
        return CollectorResult("option_static_chains", "OK", result.rows, str(result.path))


class HistoricalOHLCCollector:
    def __init__(self, client: UpstoxResearchClient, lake: DataLakeWriter) -> None:
        self.client = client
        self.lake = lake

    async def collect(self, instrument_keys: list[str], *, interval: str, days: int, concurrency: int = 4) -> CollectorResult:
        if not self.client.available():
            return CollectorResult("historical_ohlc", "BLOCKED", 0, "", "missing_upstox_access_token")
        sem = asyncio.Semaphore(max(1, concurrency))

        async def fetch_one(key: str) -> list[dict[str, Any]]:
            async with sem:
                return await self.client.historical_candles(key, interval, days)

        batches = await asyncio.gather(*(fetch_one(key) for key in instrument_keys), return_exceptions=True)
        records: list[dict[str, Any]] = []
        failures = 0
        for batch in batches:
            if isinstance(batch, Exception):
                failures += 1
                continue
            records.extend(batch)
        result = self.lake.write_parquet_or_jsonl(f"ohlc/{interval}", records, name=f"ohlc_{interval}")
        status = "OK" if records else "BLOCKED" if self.client.error_samples else "EMPTY"
        reason_parts = []
        if failures:
            reason_parts.append(f"failures={failures}")
        if self.client.error_samples:
            reason_parts.append("; ".join(self.client.error_samples[:5]))
        reason = " | ".join(reason_parts)
        return CollectorResult("historical_ohlc", status, result.rows, str(result.path), reason)


class AlternativeResearchCollector:
    NSE_HEADERS = {
        "User-Agent": "Mozilla/5.0 VOID SYSTEMS-Research/1.0",
        "Accept": "application/json,text/plain,*/*",
        "Referer": "https://www.nseindia.com/",
    }

    def __init__(
        self,
        lake: DataLakeWriter,
        *,
        index_option_symbols: list[str] | None = None,
        equity_option_symbols: list[str] | None = None,
        fii_dii_enabled: bool = True,
        news_enabled: bool = True,
    ) -> None:
        self.lake = lake
        self.index_option_symbols = index_option_symbols or ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]
        self.equity_option_symbols = equity_option_symbols or ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "AXISBANK", "LT"]
        self.fii_dii_enabled = fii_dii_enabled
        self.news_enabled = news_enabled

    async def collect(self) -> list[CollectorResult]:
        results = []
        results.append(await self._collect_url_json("alternative/nse_announcements", "https://www.nseindia.com/api/corporate-announcements"))
        results.append(await self._collect_url_json("alternative/nse_indices", "https://www.nseindia.com/api/allIndices"))
        if self.fii_dii_enabled:
            results.append(await self._collect_url_json("alternative/fii_dii", "https://www.nseindia.com/api/fiidiiTradeReact"))
        for symbol in self.index_option_symbols:
            results.append(
                await self._collect_url_json(
                    f"options/nse_index_chain_{symbol.lower()}",
                    f"https://www.nseindia.com/api/option-chain-indices?symbol={symbol}",
                )
            )
        for symbol in self.equity_option_symbols:
            results.append(
                await self._collect_url_json(
                    f"options/nse_equity_chain_{symbol.lower()}",
                    f"https://www.nseindia.com/api/option-chain-equities?symbol={symbol}",
                )
            )
        if self.news_enabled:
            results.append(await self._collect_news_rss())
        results.append(await self._collect_macro_calendar())
        return results

    async def _collect_url_json(self, dataset: str, url: str) -> CollectorResult:
        try:
            import httpx

            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=self.NSE_HEADERS) as client:
                await client.get("https://www.nseindia.com/")
                response = await client.get(url)
                if response.status_code >= 400:
                    return CollectorResult(dataset, "BLOCKED", 0, "", f"http_{response.status_code}")
                try:
                    payload = response.json()
                except Exception:
                    return self._store_raw_response(dataset, url, response.text)
        except Exception as exc:
            try:
                opener = build_opener(HTTPCookieProcessor(CookieJar()))
                opener.open(Request("https://www.nseindia.com/", headers=self.NSE_HEADERS), timeout=15.0).read()
                request = Request(url, headers=self.NSE_HEADERS)
                with opener.open(request, timeout=15.0) as response:
                    status = int(getattr(response, "status", 200))
                    raw = response.read().decode("utf-8", errors="ignore")
                    if status >= 400:
                        return CollectorResult(dataset, "BLOCKED", 0, "", f"http_{status}")
                    try:
                        payload = json.loads(raw)
                    except Exception:
                        return self._store_raw_response(dataset, url, raw)
            except Exception as fallback_exc:
                reason = str(fallback_exc)[:160] or str(exc)[:160]
                return CollectorResult(dataset, "BLOCKED", 0, "", reason)
        records = payload if isinstance(payload, list) else payload.get("data", [payload]) if isinstance(payload, dict) else []
        if not isinstance(records, list):
            records = [payload]
        result = self.lake.write_jsonl(dataset, [r for r in records if isinstance(r, dict)], name="snapshot")
        return CollectorResult(dataset, "OK", result.rows, str(result.path))

    def _store_raw_response(self, dataset: str, url: str, raw: str) -> CollectorResult:
        record = {
            "ts_ns": time.time_ns(),
            "source_url": url,
            "raw_length": len(raw),
            "raw_preview": raw[:5000],
            "note": "endpoint_returned_non_json",
        }
        result = self.lake.write_jsonl(f"{dataset}_raw", [record], name="snapshot")
        return CollectorResult(dataset, "RAW", result.rows, str(result.path), "endpoint_returned_non_json")

    async def _collect_news_rss(self) -> CollectorResult:
        urls = [
            "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
            "https://www.moneycontrol.com/rss/marketreports.xml",
            "https://www.rbi.org.in/pressreleases_rss.xml",
        ]
        records: list[dict[str, Any]] = []
        try:
            import feedparser
            for url in urls:
                try:
                    parsed = feedparser.parse(url)
                    for entry in parsed.entries[:100]:
                        records.append(
                            {
                                "ts_ns": time.time_ns(),
                                "source": url,
                                "title": str(getattr(entry, "title", "")),
                                "link": str(getattr(entry, "link", "")),
                                "summary": str(getattr(entry, "summary", ""))[:500],
                                "published": str(getattr(entry, "published", "")),
                            }
                        )
                except Exception:
                    continue
        except Exception:
            for url in urls:
                records.extend(self._fetch_rss_with_stdlib(url))
        result = self.lake.write_jsonl("alternative/news_rss", records, name="news")
        return CollectorResult("alternative/news_rss", "OK" if records else "EMPTY", result.rows, str(result.path))

    def _fetch_rss_with_stdlib(self, url: str) -> list[dict[str, Any]]:
        try:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0 VOID SYSTEMS-Research/1.0"})
            with urlopen(request, timeout=15.0) as response:
                raw = response.read()
            root = ET.fromstring(raw)
        except Exception:
            return []
        records = []
        for item in root.findall(".//item")[:100]:
            def text(name: str) -> str:
                node = item.find(name)
                return (node.text or "").strip() if node is not None else ""

            records.append(
                {
                    "ts_ns": time.time_ns(),
                    "source": url,
                    "title": text("title"),
                    "link": text("link"),
                    "summary": text("description")[:500],
                    "published": text("pubDate"),
                }
            )
        return records

    async def _collect_macro_calendar(self) -> CollectorResult:
        path = Path("research/data/reference_data/calendar.json")
        payload: dict[str, Any]
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                payload = {"events": []}
        else:
            payload = {
                "events": [
                    {"name": "RBI policy decision", "impact": "HIGH", "source": "static_watchlist"},
                    {"name": "India CPI", "impact": "HIGH", "source": "static_watchlist"},
                    {"name": "US Fed decision", "impact": "HIGH", "source": "static_watchlist"},
                    {"name": "US Non-Farm Payrolls", "impact": "MEDIUM", "source": "static_watchlist"},
                ]
            }
        events = payload.get("events", []) if isinstance(payload, dict) else []
        today = datetime.now(IST).date().isoformat()
        records = []
        for event in events:
            if isinstance(event, dict):
                item = dict(event)
                item.setdefault("asof_date", today)
                item.setdefault("ts_ns", time.time_ns())
                records.append(item)
        result = self.lake.write_jsonl("macro/calendar", records, name="calendar")
        return CollectorResult("macro/calendar", "OK", result.rows, str(result.path))
