#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import zipfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.firm_management import log_agent, safe_float, write_report  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
AGENT = "data_pipeline"
BASE = Path("research/data/market_data")
PIPELINE_LOG = Path("research/data/logs/pipeline.log")


def _log_failure(source: str, error: str) -> None:
    PIPELINE_LOG.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts_ns": time.time_ns(), "source": source, "error": error[:500]}
    PIPELINE_LOG.open("a", encoding="utf-8").write(json.dumps(record, separators=(",", ":")) + "\n")
    log_agent(AGENT, "WARNING", "pipeline_source_failed", source=source, error=error[:200])


def _requests_get(url: str, **kwargs: Any):
    import requests

    headers = kwargs.pop("headers", {})
    headers.setdefault("User-Agent", "Mozilla/5.0 VOID SYSTEMS Research")
    headers.setdefault("Accept-Language", "en-US,en;q=0.9")
    return requests.get(url, headers=headers, timeout=kwargs.pop("timeout", 20), **kwargs)


def _write_market_frame(df: Any, out: Path) -> Path:
    try:
        df.to_parquet(out)
        return out
    except Exception as exc:
        fallback = out.with_suffix(".csv")
        df.to_csv(fallback, index=False)
        _log_failure("bhavcopy_parquet_fallback", f"{exc}; wrote {fallback}")
        return fallback


def bhavcopy(date_ist: datetime) -> dict[str, Any]:
    out = BASE / "bhavcopy" / f"{date_ist.strftime('%Y%m%d')}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    if os.getenv("AGENT_TEST_MODE") == "true":
        import pandas as pd

        path = _write_market_frame(pd.DataFrame([{"instrument": "TEST", "date": date_ist.date().isoformat(), "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "delivery_pct": 0, "series": "EQ"}]), out)
        return {"ok": True, "rows": 1, "path": str(path)}
    mon = date_ist.strftime("%b").upper()
    url = f"https://nsearchives.nseindia.com/content/historical/EQUITIES/{date_ist.year}/{mon}/cm{date_ist.strftime('%d')}{mon}{date_ist.year}bhav.csv.zip"
    try:
        import pandas as pd

        r = _requests_get(url)
        r.raise_for_status()
        with zipfile.ZipFile(BytesIO(r.content)) as zf:
            name = zf.namelist()[0]
            df = pd.read_csv(zf.open(name))
        cols = {c.upper().strip(): c for c in df.columns}
        out_df = pd.DataFrame({
            "instrument": df[cols.get("SYMBOL", df.columns[0])].astype(str),
            "date": date_ist.date().isoformat(),
            "open": pd.to_numeric(df[cols.get("OPEN", "OPEN")], errors="coerce"),
            "high": pd.to_numeric(df[cols.get("HIGH", "HIGH")], errors="coerce"),
            "low": pd.to_numeric(df[cols.get("LOW", "LOW")], errors="coerce"),
            "close": pd.to_numeric(df[cols.get("CLOSE", "CLOSE")], errors="coerce"),
            "volume": pd.to_numeric(df[cols.get("TOTTRDQTY", "TOTTRDQTY")], errors="coerce").fillna(0).astype("int64"),
            "delivery_pct": pd.to_numeric(df[cols.get("DELIV_PER", cols.get("DELIVERY_PCT", "DELIV_PER"))], errors="coerce") if "DELIV_PER" in cols else 0,
            "series": df[cols.get("SERIES", df.columns[1])].astype(str),
        })
        path = _write_market_frame(out_df, out)
        return {"ok": True, "rows": len(out_df), "path": str(path)}
    except Exception as exc:
        _log_failure("bhavcopy", str(exc))
        return {"ok": False, "error": str(exc)[:200], "path": str(out)}


def fii_dii(date_ist: datetime) -> dict[str, Any]:
    out = BASE / "fii_dii" / f"{date_ist.strftime('%Y%m%d')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    if os.getenv("AGENT_TEST_MODE") == "true":
        write_report(out, {"date": date_ist.date().isoformat(), "fii_buy": 0, "fii_sell": 0, "fii_net": 0, "dii_buy": 0, "dii_sell": 0, "dii_net": 0})
        return {"ok": True, "path": str(out)}
    try:
        rows = []
        for attempt in range(3):
            r = _requests_get("https://www.nseindia.com/api/fiidiiTradeReact")
            if r.status_code < 400:
                rows = r.json()
                break
            time.sleep(5)
        payload = {"date": date_ist.date().isoformat(), "raw": rows}
        if isinstance(rows, list):
            for row in rows:
                cat = str(row.get("category", "")).upper()
                if "FII" in cat:
                    payload.update({"fii_buy": safe_float(row.get("buyValue")), "fii_sell": safe_float(row.get("sellValue")), "fii_net": safe_float(row.get("netValue"))})
                if "DII" in cat:
                    payload.update({"dii_buy": safe_float(row.get("buyValue")), "dii_sell": safe_float(row.get("sellValue")), "dii_net": safe_float(row.get("netValue"))})
        write_report(out, payload)
        return {"ok": True, "path": str(out)}
    except Exception as exc:
        _log_failure("fii_dii", str(exc))
        return {"ok": False, "error": str(exc)[:200], "path": str(out)}


def vix(date_ist: datetime) -> dict[str, Any]:
    out = BASE / "vix_history.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    if os.getenv("AGENT_TEST_MODE") == "true":
        if not out.exists():
            out.write_text("date,vix_close,vix_change_pct\n", encoding="utf-8")
        out.open("a", encoding="utf-8").write(f"{date_ist.date()},0,0\n")
        return {"ok": True, "path": str(out)}
    try:
        r = _requests_get("https://www.nseindia.com/api/allIndices")
        r.raise_for_status()
        data = r.json().get("data", [])
        row = next((x for x in data if str(x.get("index", "")).upper() == "INDIA VIX"), {})
        if not out.exists():
            out.write_text("date,vix_close,vix_change_pct\n", encoding="utf-8")
        out.open("a", encoding="utf-8").write(f"{date_ist.date()},{safe_float(row.get('last'))},{safe_float(row.get('percentChange'))}\n")
        return {"ok": True, "path": str(out)}
    except Exception as exc:
        _log_failure("vix", str(exc))
        return {"ok": False, "error": str(exc)[:200], "path": str(out)}


def pcr(date_ist: datetime) -> dict[str, Any]:
    out = BASE / "pcr_history.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        out.write_text("date,time,instrument,pcr,total_oi\n", encoding="utf-8")
    if os.getenv("AGENT_TEST_MODE") == "true":
        out.open("a", encoding="utf-8").write(f"{date_ist.date()},{date_ist.time()},NIFTY,0,0\n")
        return {"ok": True, "path": str(out), "rows": 1}
    # Upstox option-chain auth and endpoint variants differ by account. Keep this resilient and local-only on failure.
    _log_failure("pcr", "option-chain endpoint not configured; set UPSTOX_OPTION_CHAIN_URL to enable")
    return {"ok": False, "error": "UPSTOX_OPTION_CHAIN_URL missing", "path": str(out)}


def corporate_announcements(date_ist: datetime) -> dict[str, Any]:
    out = BASE / "corporate" / f"{date_ist.strftime('%Y%m%d')}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    if os.getenv("AGENT_TEST_MODE") == "true":
        out.write_text(json.dumps({"symbol": "TEST", "date": date_ist.isoformat(), "subject": "test"}) + "\n", encoding="utf-8")
        return {"ok": True, "rows": 1, "path": str(out)}
    try:
        r = _requests_get("https://www.nseindia.com/api/corporate-announcements?index=equities")
        r.raise_for_status()
        rows = r.json()
        count = 0
        with out.open("w", encoding="utf-8") as f:
            for row in rows if isinstance(rows, list) else []:
                text = json.dumps(row, ensure_ascii=False).lower()
                if any(k in text for k in ("earning", "dividend", "split", "bonus", "merger", "result")):
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    count += 1
        return {"ok": True, "rows": count, "path": str(out)}
    except Exception as exc:
        _log_failure("corporate", str(exc))
        return {"ok": False, "error": str(exc)[:200], "path": str(out)}


def bulk_block(date_ist: datetime) -> dict[str, Any]:
    out = BASE / "bulk_block" / f"{date_ist.strftime('%Y%m%d')}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    if os.getenv("AGENT_TEST_MODE") == "true":
        out.write_text(json.dumps({"symbol": "TEST", "deal_type": "bulk", "qty": 0}) + "\n", encoding="utf-8")
        return {"ok": True, "rows": 1, "path": str(out)}
    count = 0
    with out.open("w", encoding="utf-8") as f:
        for name, url in {"block": "https://www.nseindia.com/api/block-deal", "bulk": "https://www.nseindia.com/api/bulk-deal"}.items():
            try:
                r = _requests_get(url)
                r.raise_for_status()
                rows = r.json()
                for row in rows if isinstance(rows, list) else rows.get("data", []):
                    row = dict(row)
                    row["deal_type"] = name
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    count += 1
            except Exception as exc:
                _log_failure(name + "_deal", str(exc))
    return {"ok": count > 0, "rows": count, "path": str(out)}


def run_pipeline() -> dict[str, Any]:
    date_ist = datetime.now(IST)
    results = {
        "generated_at": date_ist.isoformat(),
        "bhavcopy": bhavcopy(date_ist),
        "fii_dii": fii_dii(date_ist),
        "vix": vix(date_ist),
        "pcr": pcr(date_ist),
        "corporate": corporate_announcements(date_ist),
        "bulk_block": bulk_block(date_ist),
    }
    path = write_report(f"research/data/analytics/research/data_pipeline_{date_ist.strftime('%Y%m%d')}.json", results)
    log_agent(AGENT, "INFO", "research_data_pipeline_complete", report=str(path))
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    result = run_pipeline()
    print(json.dumps({"ok": True, "sources": {k: v.get("ok") for k, v in result.items() if isinstance(v, dict)}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
