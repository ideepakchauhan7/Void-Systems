from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import json
import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase
from agents.shared.utils import read_json, write_json


class ReferenceDataAgent(AgentBase):
    URLS = {
        "NSE": "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz",
        "BSE": "https://assets.upstox.com/market-quote/instruments/exchange/BSE.json.gz",
        "COMPLETE": "https://assets.upstox.com/market-quote/instruments/exchange/complete.json.gz",
    }

    INSTRUMENTS_PATH = Path("void-systems/research/data/reference_data/instruments.json")

    def __init__(self) -> None:
        super().__init__("reference_data_agent", 24 * 60 * 60, market_hours_only=False)
        # MFT-005: this agent is scheduled every interval_seconds (24h) by the
        # orchestrator's own daemon loop (void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py,
        # via AgentBase._run_loop_fallback -- NOT this file's CLI). WARN at 30h
        # allows one missed daily cycle plus a buffer before it's noteworthy;
        # CRITICAL at 72h means three days with no successful refresh, which is
        # not "running late", it is broken. The master went unnoticed stale for
        # ~2,500 hours (3.5 months) with no alert of any kind before this --
        # see void-systems/docs/mft_readiness/evidence/mft-001-2026-09-08.md. Configurable via
        # env var, matching this repo's convention elsewhere (e.g.
        # VOID_SYSTEMS_PAPER_STRATEGY_TOP_N in void-systems/research/data/research/paper_universe_tuner.py).
        self.warn_age_hours = float(os.getenv("VOID_SYSTEMS_REFERENCE_DATA_WARN_HOURS", "30"))
        self.critical_age_hours = float(os.getenv("VOID_SYSTEMS_REFERENCE_DATA_CRITICAL_HOURS", "72"))

    async def check_staleness(self) -> dict[str, object]:
        """Alert on an aging instrument master BEFORE attempting a refresh, so
        the alert fires whether this agent's own fetch is failing, the
        orchestrator process hosting it is not running, or anything else is
        preventing the file from being kept current -- exactly the failure
        mode that let it go unnoticed for 3.5 months. Runs unconditionally,
        including under AGENT_TEST_MODE, since it only inspects an on-disk
        timestamp and needs no network access -- this is what makes "alert
        fires in a test-mode run" checkable without touching the network.
        """
        if not self.INSTRUMENTS_PATH.exists():
            await self.alert(f"instrument master file is missing entirely: {self.INSTRUMENTS_PATH}", "CRITICAL")
            self.log("INFO", "reference_data_staleness_check", status="CRITICAL", age_hours=None, reason="missing")
            return {"status": "CRITICAL", "age_hours": None}

        age_hours = self._age_hours()
        if age_hours > self.critical_age_hours:
            status = "CRITICAL"
            await self.alert(
                f"instrument master is {age_hours:.1f}h old, exceeding the {self.critical_age_hours:.0f}h critical threshold",
                status,
            )
        elif age_hours > self.warn_age_hours:
            status = "WARNING"
            await self.alert(
                f"instrument master is {age_hours:.1f}h old, exceeding the {self.warn_age_hours:.0f}h warn threshold",
                status,
            )
        else:
            status = "OK"
        self.log("INFO", "reference_data_staleness_check", status=status, age_hours=age_hours)
        return {"status": status, "age_hours": age_hours}

    def _age_hours(self) -> float:
        payload = read_json(self.INSTRUMENTS_PATH, {})
        ts_ns = payload.get("ts_ns") if isinstance(payload, dict) else None
        if not isinstance(ts_ns, (int, float)):
            # A corrupt file or an older format without ts_ns should still be
            # measurable rather than silently treated as infinitely fresh --
            # fall back to the file's own mtime.
            ts_ns = self.INSTRUMENTS_PATH.stat().st_mtime * 1_000_000_000.0
        return (time.time_ns() - ts_ns) / 1_000_000_000.0 / 3600.0

    async def run_once(self) -> None:
        await self.check_staleness()
        if os.getenv("AGENT_TEST_MODE") == "true":
            existing = self.INSTRUMENTS_PATH
            count = 0
            if existing.exists():
                count = existing.stat().st_size
            self.log("INFO", "reference_data_test_mode", existing_bytes=count)
            return
        rows = []
        for exchange, url in self.URLS.items():
            payload = await self._fetch(url)
            if not payload:
                continue
            self._cache_payload(exchange, payload)
            rows.extend(self._parse_payload(exchange, payload, url))
        rows = self._dedupe(rows)
        write_json(self.INSTRUMENTS_PATH, {"ts_ns": time.time_ns(), "instruments": rows})
        near_expiry = [r for r in rows if r.get("expiry")][:20]
        if near_expiry:
            self.log("INFO", "reference_data_near_expiry_scan", sample=near_expiry[:5])
        # MFT-115: this agent never writes config.yaml -- only
        # void-systems/research/data/reference_data/instruments.json above -- so there is never a
        # config change here for the engine to reload. reload_config() used
        # to be called unconditionally on every real refresh, hitting
        # POST /internal/config/reload for no reason. Removed entirely
        # rather than gated behind a just-wrote-config check, since that
        # check would always be false for this agent -- the identical
        # defect and fix as regime_detection_agent.py (MFT-107). See
        # capital_allocation_agent.py for the pattern this agent does NOT
        # need: it calls reload_config() only after
        # self.config.write_strategy_params(...), a real config write.
        self.log("INFO", "reference_data_loaded", instrument_count=len(rows))

    async def _fetch(self, url: str) -> bytes:
        try:
            import httpx
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.get(url, headers={"User-Agent": "curl/8.0"})
                return bytes(response.content) if response.status_code < 400 else b""
        except Exception:
            pass
        try:
            from urllib.request import Request, urlopen
            request = Request(url, headers={"User-Agent": "VOID SYSTEMS/1.0"})
            with urlopen(request, timeout=20.0) as response:
                status = getattr(response, "status", 200)
                return response.read() if status < 400 else b""
        except Exception as exc:
            self.log("ERROR", "reference_data_fetch_failed", url=url, error=str(exc))
            return b""

    def _cache_payload(self, exchange: str, payload: bytes) -> None:
        cache_dir = Path("runtime/reference_data/upstox")
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / f"{exchange}.json.gz").write_bytes(payload)

    def _parse_payload(self, exchange: str, payload: bytes, url: str) -> list[dict[str, object]]:
        if url.endswith(".json.gz"):
            try:
                raw = gzip.decompress(payload).decode("utf-8")
                data = json.loads(raw)
            except Exception:
                return []
            if not isinstance(data, list):
                return []
            return [self._normalize_json_row(exchange, row) for row in data if isinstance(row, dict)]

        try:
            text = payload.decode("utf-8")
        except Exception:
            return []
        return [self._normalize_csv_row(exchange, row) for row in csv.DictReader(text.splitlines())]

    def _normalize_json_row(self, exchange: str, row: dict[str, object]) -> dict[str, object]:
        return {
            "exchange": str(row.get("exchange") or exchange),
            "instrument_key": str(row.get("instrument_key") or ""),
            "symbol": str(row.get("trading_symbol") or row.get("tradingsymbol") or row.get("short_name") or row.get("name") or ""),
            "lot_size": self._int(row.get("lot_size"), 1),
            "tick_size": self._float(row.get("tick_size"), 5.0) / 100.0,
            "expiry": str(row.get("expiry") or ""),
            "strike": self._float(row.get("strike_price", row.get("strike")), 0.0),
            "type": str(row.get("instrument_type") or ""),
            "segment": str(row.get("segment") or ""),
            "isin": str(row.get("isin") or ""),
        }

    def _normalize_csv_row(self, exchange: str, row: dict[str, object]) -> dict[str, object]:
        return {
            "exchange": exchange,
            "instrument_key": str(row.get("instrument_key") or row.get("instrument_token") or ""),
            "symbol": str(row.get("tradingsymbol") or row.get("trading_symbol") or row.get("name") or ""),
            "lot_size": self._int(row.get("lot_size"), 1),
            "tick_size": self._float(row.get("tick_size"), 0.05),
            "expiry": str(row.get("expiry", "")),
            "strike": self._float(row.get("strike"), 0.0),
            "type": str(row.get("instrument_type") or row.get("instrument_type ") or ""),
            "segment": "",
            "isin": "",
        }

    def _dedupe(self, rows: list[dict[str, object]]) -> list[dict[str, object]]:
        deduped: dict[str, dict[str, object]] = {}
        for row in rows:
            key = str(row.get("instrument_key") or "")
            if key:
                deduped[key] = row
        return list(deduped.values())

    @staticmethod
    def _int(value: object, default: int) -> int:
        try:
            return int(float(value))
        except Exception:
            return default

    @staticmethod
    def _float(value: object, default: float) -> float:
        try:
            return float(value)
        except Exception:
            return default


# MFT-005: this agent used to be run via agents.shared.agent_base.run_agent_cli,
# whose --test and --once/--run-once flags BOTH force AGENT_TEST_MODE=true
# before calling test_once() -- and run_once() short-circuits under that flag
# without fetching anything. There was NO CLI flag that performed a real
# refresh; the only real invocation path was the orchestrator's own daemon
# loop (void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py, which instantiates and
# drives this class directly, never through this file's __main__). An
# operator needing to force a one-off refresh from a shell -- exactly what
# was needed to recover from the staleness MFT-001 found -- had to bypass
# run_agent_cli by hand. This bespoke CLI mirrors the pattern already used by
# void-systems/intelligence/agents/research/instrument_universe_agent.py: --run-once performs one REAL
# run (the default when no flag is given, since a direct shell invocation of
# this file is presumed to be exactly that ad-hoc "refresh now" need) and
# --test remains the safe, network-free smoke check for CI. This does not
# change how the orchestrator drives the agent in production -- that path
# never touches this file's __main__ at all.
async def _run_cli(args: argparse.Namespace) -> int:
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    agent = ReferenceDataAgent()
    await agent.run_once()
    if args.test:
        print("reference_data_agent test passed")
    else:
        instruments_doc = read_json(ReferenceDataAgent.INSTRUMENTS_PATH, {})
        # Copilot review on PR #2: read_json's return value is only a
        # guaranteed-non-raising dict when the file is well-formed. A
        # corrupted or unexpectedly-shaped instruments.json (e.g. a bare
        # list) would otherwise make this reporting line -- not the actual
        # refresh, which already succeeded by this point -- raise
        # AttributeError on .get(). Guard rather than assume the shape.
        if not isinstance(instruments_doc, dict):
            instruments_doc = {}
        print(json.dumps({
            "status": "OK",
            "instrument_count": len(instruments_doc.get("instruments", [])),
            "path": str(ReferenceDataAgent.INSTRUMENTS_PATH),
        }))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh the Upstox instrument master (a real fetch unless --test)")
    parser.add_argument("--run-once", action="store_true", help="Perform one real refresh and exit")
    parser.add_argument("--test", action="store_true", help="Run the safe, network-free smoke check and exit")
    args = parser.parse_args()
    if not args.run_once and not args.test:
        args.run_once = True
    return asyncio.run(_run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
