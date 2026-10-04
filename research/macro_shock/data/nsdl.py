"""Foreign portfolio investor (FPI/FII) daily flows from NSDL.

NSDL's "Daily Trends in FPI Investments" archive (fpi.nsdl.co.in/web/Reports/
Archive.aspx) returns, for any date, every reporting day of that month so far:

* cash: gross purchases, sales and net investment (INR crore) by asset class
  (Equity, Debt, Debt-VRR, Hybrid, ...) and route (Stock Exchange, Primary market);
* derivatives: FPI buys, sells and open interest in index/stock futures and options.

One request per month, month-partitioned, resumable; the current month is refetched.
NSDL builds these from custodian reports of trades up to the previous trading
day(s), so a reporting date's row is used from 21:00 IST that day.

NSDL's terms prohibit reproduction and redistribution: the data stays under the
gitignored runtime/ directory and is only used for local analysis.
"""
from __future__ import annotations

import io
import re
import time

import numpy as np
import pandas as pd

from macro_shock.data.store import at

URL = "https://www.fpi.nsdl.co.in/web/Reports/Archive.aspx"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
           "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9"}


def _num(s: pd.Series) -> pd.Series:
    """'(347.26)' -> -347.26; '1,321.10' -> 1321.1."""
    t = s.astype(str).str.replace(",", "").str.strip()
    neg = t.str.startswith("(")
    v = pd.to_numeric(t.str.strip("()"), errors="coerce")
    return v.where(~neg, -v)


def _flat(t: pd.DataFrame) -> pd.DataFrame:
    t = t.copy()
    t.columns = [" ".join(str(x) for x in c).lower() if isinstance(c, tuple) else str(c).lower() for c in t.columns]
    return t


def _col(t: pd.DataFrame, *words: str) -> str:
    for c in t.columns:
        if all(w in c for w in words):
            return c
    raise KeyError(words)


def parse(html: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    tables = [_flat(t) for t in pd.read_html(io.StringIO(html))]
    cash = next(t for t in tables if any("investment route" in c for c in t.columns))
    deriv = next((t for t in tables if any("derivative products" in c for c in t.columns)), None)
    c = pd.DataFrame({
        "date": pd.to_datetime(cash[_col(cash, "reporting date")], format="%d-%b-%Y", errors="coerce"),
        "asset": cash[_col(cash, "debt/equity")].astype(str).str.strip(),
        "route": cash[_col(cash, "investment route")].astype(str).str.strip(),
        "gross_buy_cr": _num(cash[_col(cash, "gross purchases")]),
        "gross_sell_cr": _num(cash[_col(cash, "gross sales")]),
        "net_cr": _num(cash[_col(cash, "net investment", "crore")]),
    }).dropna(subset=["date"])
    d = pd.DataFrame()
    if deriv is not None:
        buy, sell, oi = (sorted(c for c in deriv.columns if k in c) for k in ("buy", "sell", "open interest"))
        d = pd.DataFrame({
            "date": pd.to_datetime(deriv[_col(deriv, "reporting date")], format="%d-%b-%Y", errors="coerce"),
            "product": deriv[_col(deriv, "derivative products")].astype(str).str.strip(),
            "buy_contracts": _num(deriv[buy[1] if "contracts" in buy[1] else buy[0]]),
            "buy_cr": _num(deriv[buy[0] if "crore" in buy[0] else buy[1]]),
            "sell_contracts": _num(deriv[sell[1] if "contracts" in sell[1] else sell[0]]),
            "sell_cr": _num(deriv[sell[0] if "crore" in sell[0] else sell[1]]),
            "oi_contracts": _num(deriv[oi[1] if "contracts" in oi[1] else oi[0]]),
            "oi_cr": _num(deriv[oi[0] if "crore" in oi[0] else oi[1]]),
        }).dropna(subset=["date"])
    return c, d


def fetch_month(session, day: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    page = session.get(URL, timeout=60).text
    form = dict(re.findall(r'name="(__[A-Z]+)"[^>]*value="([^"]*)"', page))
    form.update({"__EVENTTARGET": "btnSubmit1", "__EVENTARGUMENT": "", "hdnDate": day.strftime("%d-%b-%Y"),
                 "hdnFlag": "", "HdnValexceldata": ""})
    return parse(session.post(URL, data=form, timeout=90).text)


def root(cfg: dict):
    return cfg["runtime"] / "raw" / "nsdl"


def backfill(cfg: dict, start: str = "2015-01-01", log=print, pause: float = 2.0) -> None:
    import requests

    s = requests.Session()
    s.headers.update(HEADERS)
    today = pd.Timestamp.now().normalize()
    for month in pd.date_range(pd.Timestamp(start).to_period("M").start_time, today, freq="MS"):
        last = min(month + pd.offsets.MonthEnd(0), today)
        paths = [root(cfg) / k / f"{month:%Y%m}.parquet" for k in ("cash", "deriv")]
        if paths[0].exists() and last < today - pd.Timedelta(days=3):
            continue
        for attempt in range(3):
            try:
                cash, deriv = fetch_month(s, last)
                break
            except Exception as exc:  # NSDL resets connections now and then; retry, then log and move on
                if attempt == 2:
                    log(f"nsdl {month:%Y-%m}: failed ({type(exc).__name__}: {str(exc)[:80]})")
                    cash = deriv = None
                time.sleep(pause * 3)
        if cash is not None:
            for path, frame in zip(paths, (cash, deriv)):
                path.parent.mkdir(parents=True, exist_ok=True)
                frame.to_parquet(path)
            log(f"nsdl {month:%Y-%m}: {cash['date'].nunique()} days, {len(deriv)} derivative rows")
        time.sleep(pause)


def load(cfg: dict, kind: str) -> pd.DataFrame:
    files = sorted((root(cfg) / kind).glob("*.parquet"))
    if not files:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True).drop_duplicates()


def daily(cfg: dict) -> pd.DataFrame:
    """One row per reporting date: equity and debt net flows (INR crore) and FPI
    index-futures/options activity."""
    cash, deriv = load(cfg, "cash"), load(cfg, "deriv")
    if cash.empty:
        return pd.DataFrame()
    sub = cash[cash["route"].str.lower().str.contains("sub-total|sub total")]
    net = sub.pivot_table(index="date", columns="asset", values="net_cr", aggfunc="sum")
    ex = cash[(cash["asset"].str.lower() == "equity") & cash["route"].str.lower().str.contains("stock exchange")]
    out = pd.DataFrame({"fpi_equity_net": net.get("Equity"),
                        "fpi_equity_exchange_net": ex.groupby("date")["net_cr"].sum(),
                        "fpi_debt_net": net.filter(like="Debt").sum(axis=1, min_count=1)})
    if not deriv.empty:
        idx_fut = deriv[deriv["product"].str.lower() == "index futures"].groupby("date").sum(numeric_only=True)
        idx_opt = deriv[deriv["product"].str.lower() == "index options"].groupby("date").sum(numeric_only=True)
        out["fpi_idxfut_net_cr"] = idx_fut["buy_cr"] - idx_fut["sell_cr"]
        out["fpi_idxfut_oi"] = idx_fut["oi_contracts"]
        out["fpi_idxopt_net_cr"] = idx_opt["buy_cr"] - idx_opt["sell_cr"]
    return out.sort_index()


def features(cfg: dict) -> pd.DataFrame:
    d = daily(cfg)
    if d.empty:
        return pd.DataFrame(columns=["available_at"])
    eq = d["fpi_equity_net"]
    f = pd.DataFrame(index=d.index)
    f["fpi_eq_net1"] = eq
    f["fpi_eq_net5"] = eq.rolling(5, min_periods=3).sum()
    f["fpi_eq_net20"] = eq.rolling(20, min_periods=10).sum()
    for w in (1, 5, 20):   # scale by the flow's own history: INR 1,000 crore meant more in 2015 than in 2026
        x = f[f"fpi_eq_net{w}"]
        f[f"fpi_eq_z{w}"] = (x - x.rolling(250, min_periods=120).mean().shift(1)) / x.rolling(250, min_periods=120).std().shift(1)
    f["fpi_debt_net5"] = d["fpi_debt_net"].rolling(5, min_periods=3).sum()
    if "fpi_idxfut_net_cr" in d:
        f["fpi_idxfut_net5"] = d["fpi_idxfut_net_cr"].rolling(5, min_periods=3).sum()
        f["fpi_idxfut_oi_chg5"] = np.log(d["fpi_idxfut_oi"].where(d["fpi_idxfut_oi"] > 0)).diff(5)
        f["fpi_idxopt_net5"] = d["fpi_idxopt_net_cr"].rolling(5, min_periods=3).sum()
    return f.assign(available_at=at(f.index, 0, "21:00"))


def flow_changes(cfg: dict) -> pd.DataFrame:
    """For the market-shock detector: the day's equity net flow as `chg1`."""
    d = daily(cfg)
    if d.empty:
        return pd.DataFrame(columns=["chg1", "available_at"])
    return pd.DataFrame({"chg1": d["fpi_equity_net"], "available_at": at(d.index, 0, "21:00")})
