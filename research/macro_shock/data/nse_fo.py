"""NSE F&O files after the lake's 2025-12-31 end: F&O bhavcopy (UDiFF) and
participant-wise open interest, one file per session from NSE's public archives.

Stored under runtime/ (not the shared lake, so no other study's inputs move) and
never re-requested once on disk. flows.py reads these alongside the lake files.
Days NSE has no file for (holidays, not yet published) are simply skipped and
retried on the next run.
"""
from __future__ import annotations

import io
import re
import time
import urllib.error
import urllib.request

import pandas as pd

FO_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
POI_URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{d:%d%m%Y}.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
START = "2026-01-01"


def root(cfg: dict):
    return cfg["runtime"] / "raw" / "nse_fo"


def fo_files(cfg: dict) -> list:
    return sorted((root(cfg) / "fo").glob("fo_*.zip"))


def poi_files(cfg: dict) -> list:
    return sorted((root(cfg) / "poi").glob("poi_*.csv"))


def _get(url: str) -> bytes | None:
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            time.sleep(2 ** (attempt + 1))
        except OSError:
            time.sleep(2 ** (attempt + 1))
    return None


def backfill(cfg: dict, start: str = START, log=print, pause: float = 0.5) -> None:
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    got = 0
    for d in pd.bdate_range(start, today):
        for kind, url, name in (("fo", FO_URL, f"fo_{d:%Y%m%d}.zip"), ("poi", POI_URL, f"poi_{d:%Y%m%d}.csv")):
            path = root(cfg) / kind / name
            if path.exists():
                continue
            body = _get(url.format(d=d))
            time.sleep(pause)
            if body is None or len(body) < 200:        # holiday or not yet published
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            got += 1
    log(f"nse_fo: {got} new files; {len(fo_files(cfg))} bhavcopy, {len(poi_files(cfg))} participant-OI on disk")


def participant_fii(cfg: dict) -> pd.DataFrame:
    """FII index-futures long/short contracts, in the lake CSV's column names."""
    rows = []
    for path in poi_files(cfg):
        day = pd.Timestamp(path.stem.split("_")[1])
        text = path.read_bytes().decode("utf-8-sig")
        m = re.search(r"as on ([A-Za-z]+) (\d{1,2}),? (\d{4})", text.splitlines()[0].replace('"', ""))
        if not m or pd.Timestamp(f"{m[1][:3]} {m[2]} {m[3]}") != day:   # "May 29" and "Jun 01" styles both occur
            continue
        t = pd.read_csv(io.StringIO(text), skiprows=1)
        t.columns = [c.strip().lower() for c in t.columns]
        fii = t[t["client type"].astype(str).str.strip().str.lower() == "fii"]
        if len(fii):
            rows.append({"date": day, "participant": "fii", "index_futures_status": "PASS",
                         "index_futures_long": float(str(fii["future index long"].iloc[0]).replace(",", "")),
                         "index_futures_short": float(str(fii["future index short"].iloc[0]).replace(",", ""))})
    return pd.DataFrame(rows)


def futures_rows(path) -> pd.DataFrame:
    """NIFTY index-futures rows of one UDiFF bhavcopy, in the contract panel's column names."""
    f = pd.read_csv(path, dtype=str)
    f = f[(f["FinInstrmTp"] == "IDF") & (f["TckrSymb"] == "NIFTY")]
    return pd.DataFrame({"date": pd.to_datetime(f["TradDt"]), "symbol": "NIFTY",
                         "expiry": pd.to_datetime(f["XpryDt"]), "close": pd.to_numeric(f["ClsPric"]),
                         "open_interest": pd.to_numeric(f["OpnIntrst"])})
