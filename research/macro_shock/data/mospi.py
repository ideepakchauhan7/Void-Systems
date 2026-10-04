"""India macro prints from MoSPI's official API (api.mospi.gov.in), replacing
FRED's India series, which stopped updating (CPI in 2025-03, IIP in 2023).

Each series is a growth rate, so base-year changes splice cleanly without
mixing index levels: CPI (base 2012 -> 2025-12, base 2024 from 2026-01),
IIP (2011-12 -> 2025-12, 2022-23 from 2026), GDP (2011-12, then 2022-23).
Values are MoSPI's latest estimates, not first releases: CPI revisions are
small, IIP and GDP revisions are not, so macro.py marks every row pit=False
and uses a conservative release lag (config macro_series.*.lag_days).

MoSPI's server needs TLS legacy renegotiation; that option alone is enabled.
The certificate is still verified.
"""
from __future__ import annotations

import json
import ssl
import time
import urllib.parse
import urllib.request

import pandas as pd

BASE = "https://api.mospi.gov.in"
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                       "September", "October", "November", "December"], 1)}
_CTX = ssl.create_default_context()
_CTX.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)


def _rows(path: str, params: dict) -> list[dict]:
    """All pages of a query. MoSPI's paging is unstable (rows go missing across
    pages), so callers keep each query to one page: one month per request."""
    out, page = [], 1
    while True:
        q = urllib.parse.urlencode({**params, "limit": 100, "page": page, "Format": "JSON"})
        for attempt in range(3):
            try:
                req = urllib.request.Request(f"{BASE}{path}?{q}", headers={"User-Agent": "Mozilla/5.0"})
                d = json.load(urllib.request.urlopen(req, context=_CTX, timeout=60))
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
        out += d.get("data") or []
        if page >= int((d.get("meta_data") or {}).get("totalPages", 1)):
            return out
        page += 1


def _monthly(rows: list[dict], value: str) -> pd.Series:
    rows = [r for r in rows if r.get(value) not in (None, "", "-", "NA")]      # no prior year to compare against
    idx = [pd.Timestamp(int(r["year"]), MONTHS[r["month"]], 1) for r in rows]
    return pd.Series([float(r[value]) for r in rows], index=idx).groupby(level=0).last().sort_index()


def cpi(food: bool = False, start: int = 2013) -> pd.Series:
    """All-India combined CPI inflation, % y/y; `food` for food and beverages."""
    old = [r for y in range(start, 2026) for m in range(1, 13) for r in _rows("/api/cpi/getCPIIndex", {
        "base_year": "2012", "series": "Current", "year": y, "month_code": m, "state_code": 99, "sector_code": 3})]
    old = [r for r in old if r["subgroup"] == ("Food and Beverages-Overall" if food else "General-Overall")]
    new = [r for y in range(max(start, 2026), pd.Timestamp.now().year + 1) for r in _rows("/api/cpi/getCPIData", {
        "base_year": "2024", "series": "Current", "year": y, "state_code": 1,    # All India is 1 in this base
        "sector_code": 3, "division_code": 1 if food else 0})]
    new = [r for r in new if r["sector"] == "Combined" and r["group"] is None
           and r["division"] == ("Food and beverages" if food else "CPI (General)")]
    a, b = _monthly(old, "inflation"), _monthly(new, "inflation")
    return pd.concat([a[a.index < b.index.min()] if len(b) else a, b])


def iip(start: int = 2013) -> pd.Series:
    """IIP general index growth, % y/y."""
    parts = []
    for base, years in (("2011-12", range(start, 2026)), ("2022-23", range(max(start, 2026), pd.Timestamp.now().year + 1))):
        rows = [r for y in years for m in range(1, 13)
                for r in _rows("/api/iip/getIipData", {"base_year": base, "frequency": "Monthly", "year": y, "month_code": m})]
        parts.append(_monthly([r for r in rows if r["type"] == "General" and r["category"] == "General"], "growth_rate"))
    old, new = parts
    if old.empty or new.empty:
        return pd.concat([old, new])
    return pd.concat([old[old.index < new.index.min()], new])


def gdp(start: int = 2013) -> pd.Series:   # two requests either way; `start` unused
    """Real GDP growth, % y/y, indexed by quarter start (Indian fiscal Q1 = Apr-Jun)."""
    parts = []
    for base in ("2011-12", "2022-23"):
        rows = _rows("/api/nas/getNASData", {"base_year": base, "series": "Current", "frequency_code": "Quarterly",
                                            "indicator_code": 5})
        rows = [r for r in rows if r.get("constant_price") and r.get("quarter")]
        idx = [pd.Timestamp(int(r["year"][:4]), 4, 1) + pd.DateOffset(months=3 * (int(r["quarter"][1]) - 1)) for r in rows]
        s = pd.Series([float(r["constant_price"]) for r in rows], index=pd.DatetimeIndex(idx), dtype=float)
        s = s.groupby(level=0).last().sort_index()
        prev = s.reindex(s.index - pd.DateOffset(years=1)).to_numpy()     # same quarter a year earlier, by date
        parts.append((s / prev - 1) * 100)
    old, new = (p.dropna() for p in parts)
    return pd.concat([old[old.index < new.index.min()] if len(new) else old, new])


SERIES = {"cpi": cpi, "cpi_food": lambda start=2013: cpi(True, start), "iip": iip, "gdp": gdp}


def series(name: str, cached: pd.DataFrame | None = None) -> pd.DataFrame:
    """Full history, or with `cached`, only the last two years refetched and laid
    over it (a full pull is ~500 requests, two minutes)."""
    if cached is None or cached.empty:
        return SERIES[name]().to_frame("value")
    recent = SERIES[name](start=pd.Timestamp.now().year - 1).to_frame("value")
    return recent.combine_first(cached).sort_index()
