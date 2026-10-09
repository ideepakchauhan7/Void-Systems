#!/usr/bin/env python3
"""Indian mutual fund NAV data on demand: search, full history, and return stats.

Use this instead of quoting fund returns from memory or articles.

Sources (both free, no key):
- history and search: api.mfapi.in, a public mirror of AMFI's NAV history;
- latest NAV: AMFI's own NAVAll.txt, used to check the mirror is current.
NAVs are net of the fund's expense ratio; exit loads and tax are not applied.

    .venv/bin/python research/data/research/mf_data.py search "nifty 200 momentum"
    .venv/bin/python research/data/research/mf_data.py stats 120716 148703
    .venv/bin/python research/data/research/mf_data.py stats 120716 --json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

MFAPI = "https://api.mfapi.in/mf"
AMFI_NAVALL = "https://portal.amfiindia.com/spages/NAVAll.txt"
USER_AGENT = "Mozilla/5.0 void-systems-research"
CACHE = Path(__file__).resolve().parents[1] / "lake" / "reference" / "mf_nav"  # gitignored lake
HORIZONS = (1, 3, 5, 10)


def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        try:
            return urllib.request.urlopen(req, timeout=timeout).read()
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def search(query: str) -> list[dict]:
    return json.loads(_get(f"{MFAPI}/search?q={urllib.parse.quote(query)}"))


def history(code: int, refresh: bool = False) -> tuple[dict, list[tuple[date, float]]]:
    """(meta, [(date, nav)] oldest first). Cached per scheme for the day it was fetched."""
    path = CACHE / f"{code}.json"
    if not refresh and path.is_file() and date.fromtimestamp(path.stat().st_mtime) == date.today():
        raw = json.loads(path.read_text())
    else:
        raw = json.loads(_get(f"{MFAPI}/{code}"))
        if not raw.get("data"):
            raise ValueError(f"scheme {code}: no NAV data from mfapi")
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(raw))
    series = sorted((datetime.strptime(r["date"], "%d-%m-%Y").date(), float(r["nav"]))
                    for r in raw["data"] if float(r["nav"]) > 0)
    return raw["meta"], series


def amfi_latest() -> dict[int, tuple[date, float]]:
    """Official latest NAV per scheme code from AMFI's NAVAll.txt."""
    return _parse_navall(_get(AMFI_NAVALL, timeout=120).decode("utf-8", "replace"))


def _parse_navall(text: str) -> dict[int, tuple[date, float]]:
    out = {}
    for line in text.splitlines():
        p = line.strip().split(";")  # 6 fields until 2026, 8 since (Plan, Option added); NAV, Date stay last
        if len(p) >= 6 and p[0].strip().isdigit():
            try:
                out[int(p[0])] = (datetime.strptime(p[-1].strip(), "%d-%b-%Y").date(), float(p[-2]))
            except ValueError:
                continue
    return out


def _nav_on_or_before(series: list[tuple[date, float]], day: date) -> tuple[date, float] | None:
    best = None
    for d, v in series:
        if d > day:
            break
        best = (d, v)
    return best


def stats(series: list[tuple[date, float]]) -> dict:
    """Trailing CAGRs, max drawdown with dates, annualised volatility, calendar-year returns."""
    end_d, end_v = series[-1]
    start_d, start_v = series[0]
    out: dict = {"start": start_d.isoformat(), "end": end_d.isoformat(), "nav": end_v}
    for y in HORIZONS:
        p = _nav_on_or_before(series, end_d - timedelta(days=round(365.25 * y)))
        # a horizon needs history covering it (within a week of its start)
        out[f"cagr_{y}y"] = None if p is None or (end_d - p[0]).days < 365.25 * y - 7 else \
            round(((end_v / p[1]) ** (365.25 / (end_d - p[0]).days) - 1) * 100, 2)
    years = (end_d - start_d).days / 365.25
    out["cagr_since_start"] = round(((end_v / start_v) ** (1 / years) - 1) * 100, 2) if years >= 1 else None
    peak_v, peak_d, dd, dd_peak, dd_trough = series[0][1], series[0][0], 0.0, None, None
    for d, v in series:
        if v > peak_v:
            peak_v, peak_d = v, d
        if v / peak_v - 1 < dd:
            dd, dd_peak, dd_trough = v / peak_v - 1, peak_d, d
    out["max_drawdown_pct"] = round(dd * 100, 2)
    out["max_drawdown_from"] = dd_peak.isoformat() if dd_peak else None
    out["max_drawdown_to"] = dd_trough.isoformat() if dd_trough else None
    rets = [math.log(b[1] / a[1]) for a, b in zip(series, series[1:])]
    if len(rets) > 20:
        mean = sum(rets) / len(rets)
        out["vol_annual_pct"] = round(math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1) * 252) * 100, 2)
    year_end: dict[int, float] = {}
    for d, v in series:
        year_end[d.year] = v
    yrs = sorted(year_end)
    out["calendar_year_pct"] = {y: round((year_end[y] / year_end[y - 1] - 1) * 100, 2) for y in yrs[1:] if y - 1 in year_end}
    return out


def report(codes: list[int], refresh: bool = False, check_amfi: bool = True) -> list[dict]:
    official = amfi_latest() if check_amfi else {}
    rows = []
    for code in codes:
        meta, series = history(code, refresh)
        row = {"scheme_code": code, "name": meta.get("scheme_name"), "category": meta.get("scheme_category"),
               "fund_house": meta.get("fund_house"), **stats(series)}
        if code in official:
            od, ov = official[code]
            row["amfi_latest"] = {"date": od.isoformat(), "nav": ov,
                                  "matches_mirror": od.isoformat() == row["end"] and abs(ov - row["nav"]) < 1e-3}
        elif check_amfi:
            row["amfi_latest"] = None  # not in NAVAll: scheme closed or merged
        rows.append(row)
    return rows


def _print(rows: list[dict]) -> None:
    cols = [f"cagr_{y}y" for y in HORIZONS] + ["max_drawdown_pct", "vol_annual_pct"]
    print(f"{'code':>7}  {'scheme':<58} " + " ".join(f"{c.replace('cagr_', '').replace('_pct', ''):>13}" for c in cols))
    for r in rows:
        cells = " ".join(f"{'—' if r.get(c) is None else r[c]:>13}" for c in cols)
        print(f"{r['scheme_code']:>7}  {(r['name'] or '')[:58]:<58} {cells}")
        a = r.get("amfi_latest")
        flag = "AMFI check: not in NAVAll" if a is None and "amfi_latest" in r else \
            (f"AMFI {a['date']} {a['nav']} {'OK' if a['matches_mirror'] else 'MISMATCH'}" if a else "")
        print(f"{'':>9}history {r['start']} → {r['end']}  NAV {r['nav']}  max DD {r['max_drawdown_from']} → "
              f"{r['max_drawdown_to']}  {flag}")


def demo() -> None:
    # 100 → 200 over exactly 10 years with a 50% fall in the middle
    d0 = date(2015, 1, 1)
    s = [(d0, 100.0), (d0 + timedelta(days=1826), 150.0), (d0 + timedelta(days=2200), 75.0),
         (d0 + timedelta(days=3653), 200.0)]
    st = stats(s)
    assert abs(st["cagr_10y"] - 7.18) < 0.01, st["cagr_10y"]
    assert st["max_drawdown_pct"] == -50.0 and st["max_drawdown_to"] == (d0 + timedelta(days=2200)).isoformat()
    assert stats(s[-2:])["cagr_10y"] is None  # history too short for the horizon
    old = "120716;INF789F01XA0;-;UTI Nifty 50 Index Fund - Direct Plan - Growth;150.1;07-Oct-2026"
    new = "120716;INF789F01XA0;-;UTI Nifty 50 Index Fund;Direct Plan;Growth;156.5445;08-Oct-2026\r"
    assert _parse_navall(old)[120716] == (date(2026, 10, 7), 150.1)
    assert _parse_navall("Open Ended Schemes(Index Funds)\n" + new)[120716] == (date(2026, 10, 8), 156.5445)
    print("mf_data demo OK")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("query")
    t = sub.add_parser("stats"); t.add_argument("codes", nargs="+", type=int)
    t.add_argument("--refresh", action="store_true"); t.add_argument("--json", action="store_true")
    t.add_argument("--no-amfi-check", action="store_true")
    sub.add_parser("demo")
    a = ap.parse_args(argv)
    if a.cmd == "demo":
        demo()
    elif a.cmd == "search":
        for r in search(a.query):
            print(f"{r['schemeCode']:>7}  {r['schemeName']}")
    else:
        rows = report(a.codes, a.refresh, not a.no_amfi_check)
        print(json.dumps(rows, indent=1)) if a.json else _print(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
