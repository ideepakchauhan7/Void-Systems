"""Positioning from NSE archives: the lake (2019-01 -> 2025-12) plus the 2026+
files nse_fo.py keeps under runtime/.

* FII index-futures net share from NSE's participant-wise OI files. When each
  historical file was first published is not recorded, so it is used two
  sessions late, conservatively.
* NIFTY futures open interest and basis from the contract panel.
* NIFTY options put/call open-interest ratio from the raw F&O bhavcopy, both layouts.

Bhavcopy for a session is published that evening; it is used from 20:00 IST.
"""
from __future__ import annotations

import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from macro_shock import REPO
from macro_shock.data import nse_fo
from macro_shock.data.store import at, cached


def fii(cfg: dict, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    counts = pd.concat([pd.read_csv(REPO / cfg["flows"]["fii_counts"], parse_dates=["date"]),
                        nse_fo.participant_fii(cfg)], ignore_index=True)
    counts = counts.drop_duplicates(subset=["date", "participant"], keep="first")
    f = counts[(counts["participant"] == "fii") & (counts["index_futures_status"] == "PASS")].set_index("date").sort_index()
    q = (f["index_futures_long"] - f["index_futures_short"]) / (f["index_futures_long"] + f["index_futures_short"])
    pos = sessions.searchsorted(q.index) + cfg["flows"]["fii_lag_sessions"]
    keep = pos < len(sessions)
    return pd.DataFrame({"fii_q": q.values, "fii_dq5": (q - q.shift(5)).values}, index=q.index)[keep].assign(
        available_at=at(sessions[pos[keep]], 0, "09:00"))


def futures(cfg: dict, nifty: pd.DataFrame) -> pd.DataFrame:
    panel = pd.read_csv(REPO / cfg["flows"]["futures_panel"], parse_dates=["date", "expiry"])
    recent = _recent(cfg, "nse_fo_futures", lambda: pd.concat([nse_fo.futures_rows(f) for f in nse_fo.fo_files(cfg)]))
    panel = pd.concat([panel, recent[recent["date"] > panel["date"].max()]], ignore_index=True)
    p = panel[panel["symbol"] == "NIFTY"].assign(days=lambda f: (f["expiry"] - f["date"]).dt.days)
    # The first contract more than 5 days out: annualising a 1-day basis is noise.
    near = p[p["days"] > 5].sort_values("expiry").groupby("date").first()
    oi = p.groupby("date")["open_interest"].sum()
    days = near["days"]
    basis = (near["close"] / nifty["close"].reindex(near.index) - 1) * 365 / days * 100
    return pd.DataFrame({"fut_basis_ann": basis.clip(-30, 30), "fut_oi_chg5": np.log(oi).diff(5)}).assign(
        available_at=lambda f: at(f.index, 0, "20:00"))


def _pcr_day(path: Path) -> dict | None:
    with zipfile.ZipFile(path) as z:
        f = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), dtype=str)
    if "TradDt" in f:
        f = f[(f["FinInstrmTp"] == "IDO") & (f["TckrSymb"] == "NIFTY")]
        typ, oi, chg, exp, day = f["OptnTp"], f["OpnIntrst"], f["ChngInOpnIntrst"], pd.to_datetime(f["XpryDt"]), f["TradDt"]
    else:
        f = f[(f["INSTRUMENT"] == "OPTIDX") & (f["SYMBOL"] == "NIFTY")]
        typ, oi, chg = f["OPTION_TYP"], f["OPEN_INT"], f["CHG_IN_OI"]
        exp, day = pd.to_datetime(f["EXPIRY_DT"], format="%d-%b-%Y"), pd.to_datetime(f["TIMESTAMP"], format="%d-%b-%Y").dt.strftime("%Y-%m-%d")
    if f.empty:
        return None
    oi, chg = pd.to_numeric(oi), pd.to_numeric(chg)
    near = exp == exp.min()
    put, call = typ == "PE", typ == "CE"
    return {"date": pd.Timestamp(day.iloc[0]),
            "pcr_oi": oi[put].sum() / oi[call].sum(),
            "pcr_near": oi[put & near].sum() / oi[call & near].sum(),
            "put_oi_chg": chg[put].sum() / oi[put].sum(),
            "call_oi_chg": chg[call].sum() / oi[call].sum()}


def options(cfg: dict, refresh: bool = False) -> pd.DataFrame:
    def build() -> pd.DataFrame:
        files = sorted((REPO / cfg["flows"]["fo_bhavcopy"]).glob("*/fo_*.zip"))
        with ThreadPoolExecutor(4) as ex:
            rows = [r for r in ex.map(_pcr_day, files) if r]
        return pd.DataFrame(rows).set_index("date").sort_index()

    f = cached(cfg["runtime"] / "cache" / "nifty_options_pcr.parquet", build, refresh)
    recent = _recent(cfg, "nse_fo_pcr", lambda: pd.DataFrame(
        [r for r in map(_pcr_day, nse_fo.fo_files(cfg)) if r]).set_index("date"))
    f = pd.concat([f, recent[recent.index > f.index.max()]]).sort_index()
    return f.assign(available_at=at(f.index, 0, "20:00"))


def _recent(cfg: dict, name: str, build) -> pd.DataFrame:
    """Cache over the runtime/ 2026+ files, rebuilt whenever a newer file lands."""
    files = nse_fo.fo_files(cfg)
    if not files:
        return pd.DataFrame(columns=["date"])
    path = cfg["runtime"] / "cache" / f"{name}.parquet"
    stale = not path.exists() or path.stat().st_mtime < max(f.stat().st_mtime for f in files)
    return cached(path, build, stale)
