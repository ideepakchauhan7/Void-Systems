"""NIFTY options: the historical chain, the expiry calendar, and a Black-Scholes
pricer calibrated to India VIX.

Signals come from the index; trades are in F&O. Backtesting an option trade
needs its price at every bar of the path, and real option prices exist only as
daily bhavcopy prints (2019-01 -> 2025-12) plus some 1-minute data from 2024-10.
So every option in the backtest is priced one consistent way:

    price = BlackScholes(index, strike, time to expiry, IV)
    IV    = India VIX / 100 x ratio(days to expiry, moneyness, call/put)

`calibrate()` fits `ratio` on the real bhavcopy closes (median implied vol over
VIX per bucket) and `validate()` reports how far the model price sits from the
real price, so the approximation's error is measured, not assumed.
"""
from __future__ import annotations

import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from macro_shock import REPO, TZ
from macro_shock.data.store import cached

RATE = 0.065
STRIKE_STEP = 50
DTE_BUCKETS = [0, 1, 2, 4, 7, 14, 30, 60, 400]
MONEY_BUCKETS = [-1.0, -0.03, -0.01, 0.01, 0.03, 1.0]   # log(K/S)
YEAR_DAYS = 365.0


# ------------------------------------------------------------------ pricing

def bs(S, K, T, sigma, cp, r: float = RATE):
    """Vectorised Black-Scholes. cp = +1 call, -1 put. At T <= 0, intrinsic."""
    S, K, T, sigma, cp = (np.asarray(x, float) for x in (S, K, T, sigma, cp))
    Tc = np.maximum(T, 1e-8)
    sd = np.maximum(sigma, 1e-6) * np.sqrt(Tc)
    d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * Tc) / sd
    d2 = d1 - sd
    px = cp * (S * norm.cdf(cp * d1) - K * np.exp(-r * Tc) * norm.cdf(cp * d2))
    return np.where(T <= 0, np.maximum(cp * (S - K), 0.0), px)


def implied_vol(price, S, K, T, cp, iters: int = 60):
    """Bisection (prices are monotone in vol); NaN where no vol in [1%, 300%] fits."""
    price, S, K, T, cp = (np.asarray(x, float) for x in (price, S, K, T, cp))
    lo, hi = np.full(price.shape, 0.01), np.full(price.shape, 3.0)
    ok = (bs(S, K, T, lo, cp) <= price) & (bs(S, K, T, hi, cp) >= price) & (T > 1 / YEAR_DAYS / 4)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        up = bs(S, K, T, mid, cp) < price
        lo, hi = np.where(up, mid, lo), np.where(up, hi, mid)
    return np.where(ok, 0.5 * (lo + hi), np.nan)


def years_to(expiry, ts) -> np.ndarray:
    """Year fraction from ts to the expiry's 15:30 close (IST)."""
    exp = pd.DatetimeIndex(pd.to_datetime(expiry)).tz_localize(None).normalize() + pd.Timedelta(hours=15, minutes=30)
    t = pd.DatetimeIndex(pd.to_datetime(ts))
    t = t.tz_convert(TZ).tz_localize(None) if t.tz is not None else t
    return np.maximum((exp - t).total_seconds().to_numpy() / 86400 / YEAR_DAYS, 0.0)


# ------------------------------------------------------------------ chain

def _chain_day(path: Path) -> pd.DataFrame | None:
    with zipfile.ZipFile(path) as z:
        f = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), dtype=str)
    if "TradDt" in f:
        f = f[(f["FinInstrmTp"] == "IDO") & (f["TckrSymb"] == "NIFTY")]
        out = pd.DataFrame({"date": pd.to_datetime(f["TradDt"]), "expiry": pd.to_datetime(f["XpryDt"]),
                            "strike": f["StrkPric"], "type": f["OptnTp"], "open": f["OpnPric"], "close": f["ClsPric"],
                            "settle": f["SttlmPric"], "oi": f["OpnIntrst"], "volume": f["TtlTradgVol"]})
    else:
        f = f[(f["INSTRUMENT"] == "OPTIDX") & (f["SYMBOL"] == "NIFTY")]
        out = pd.DataFrame({"date": pd.to_datetime(f["TIMESTAMP"], format="%d-%b-%Y"),
                            "expiry": pd.to_datetime(f["EXPIRY_DT"], format="%d-%b-%Y"), "strike": f["STRIKE_PR"],
                            "type": f["OPTION_TYP"], "open": f["OPEN"], "close": f["CLOSE"], "settle": f["SETTLE_PR"],
                            "oi": f["OPEN_INT"], "volume": f["CONTRACTS"]})
    if out.empty:
        return None
    for c in ("strike", "open", "close", "settle", "oi", "volume"):
        out[c] = pd.to_numeric(out[c], errors="coerce")
    return out


def chain(cfg: dict, nifty: pd.DataFrame, refresh: bool = False) -> pd.DataFrame:
    """NIFTY options within +/-6% of the index close, every session 2019-2025."""
    def build() -> pd.DataFrame:
        files = sorted((REPO / cfg["flows"]["fo_bhavcopy"]).glob("*/fo_*.zip"))
        with ThreadPoolExecutor(4) as ex:
            frames = [f for f in ex.map(_chain_day, files) if f is not None]
        c = pd.concat(frames, ignore_index=True)
        c["spot"] = nifty["close"].reindex(c["date"]).to_numpy()
        c = c[(np.abs(np.log(c["strike"] / c["spot"])) < 0.06) & (c["volume"] > 0)]
        return c.reset_index(drop=True)

    return cached(cfg["runtime"] / "cache" / "nifty_option_chain.parquet", build, refresh)


# ------------------------------------------------------------------ calendar

def expiries(cfg: dict, sessions: pd.DatetimeIndex, chain_frame: pd.DataFrame | None) -> pd.DatetimeIndex:
    """Every NIFTY option expiry: the real ones from the bhavcopy (2019-2025);
    before weekly options (Feb 2019) the monthly last Thursday; after 2025 the
    weekly Tuesday (NSE's day since 2025-09). A holiday moves an expiry to the
    previous session."""
    real = pd.DatetimeIndex(chain_frame["expiry"].unique()) if chain_frame is not None else pd.DatetimeIndex([])
    # the chain's own trading dates bound where the real calendar is complete
    # (its max expiry is a long-dated contract years ahead)
    first_real = chain_frame["date"].min() if chain_frame is not None else pd.Timestamp("2100-01-01")
    last_real = chain_frame["date"].max() if chain_frame is not None else pd.Timestamp("1900-01-01")
    all_days = pd.date_range(sessions.min(), sessions.max() + pd.Timedelta(days=200))
    monthly = all_days[(all_days.weekday == 3) & ((all_days + pd.Timedelta(days=7)).month != all_days.month)]
    weekly = all_days[all_days.weekday == 1]
    rule = monthly[monthly < first_real].append(weekly[weekly > last_real])
    snap = []
    for d in rule:
        i = sessions.searchsorted(d, "right") - 1
        snap.append(sessions[i] if i >= 0 and d <= sessions.max() else d)
    return pd.DatetimeIndex(sorted(set(real) | set(snap)))


def pick_expiry(expiry_list: pd.DatetimeIndex, entry_ts: pd.Timestamp, hold_until: pd.Timestamp,
                min_days_after_exit: int = 1) -> pd.Timestamp:
    """The first expiry at least `min_days_after_exit` days after the planned
    exit, so the trade never holds through expiry-day gamma or a roll."""
    need = hold_until.tz_localize(None).normalize() + pd.Timedelta(days=min_days_after_exit)
    later = expiry_list[expiry_list >= need]
    return later[0] if len(later) else expiry_list[-1]


def atm_strike(spot: float, cp: int, steps_otm: int = 0) -> float:
    return round(spot / STRIKE_STEP) * STRIKE_STEP + cp * steps_otm * STRIKE_STEP


# ------------------------------------------------------------------ IV model

def _bucket(values, edges) -> np.ndarray:
    return np.clip(np.digitize(values, edges) - 1, 0, len(edges) - 2)


def calibrate(cfg: dict, chain_frame: pd.DataFrame, vix: pd.Series) -> dict:
    c = chain_frame.dropna(subset=["close", "spot"])
    c = c[c["close"] > 0.5]
    T = years_to(c["expiry"], c["date"])
    cp = np.where(c["type"] == "CE", 1.0, -1.0)
    iv = implied_vol(c["close"], c["spot"], c["strike"], T, cp)
    v = vix.reindex(c["date"]).to_numpy() / 100
    frame = pd.DataFrame({"ratio": iv / v, "dte": _bucket(T * YEAR_DAYS, DTE_BUCKETS),
                          "m": _bucket(np.log(c["strike"] / c["spot"]), MONEY_BUCKETS), "cp": cp}).dropna()
    frame = frame[(frame["ratio"] > 0.2) & (frame["ratio"] < 5)]
    table = frame.groupby(["dte", "m", "cp"])["ratio"].median()
    calib = {"table": {f"{d},{m},{int(p)}": float(r) for (d, m, p), r in table.items()},
             "overall": float(frame["ratio"].median()), "n": int(len(frame))}
    path = cfg["runtime"] / "cache" / "iv_calibration.json"
    path.write_text(json.dumps(calib, indent=2))
    return calib


def load_calibration(cfg: dict) -> dict:
    return json.loads((cfg["runtime"] / "cache" / "iv_calibration.json").read_text())


def model_iv(calib: dict, vix, T, K, S, cp) -> np.ndarray:
    d = _bucket(np.asarray(T, float) * YEAR_DAYS, DTE_BUCKETS)
    m = _bucket(np.log(np.asarray(K, float) / np.asarray(S, float)), MONEY_BUCKETS)
    cpa = np.broadcast_to(np.asarray(cp, float), d.shape)
    ratio = np.array([calib["table"].get(f"{a},{b},{int(c)}", calib["overall"]) for a, b, c in zip(np.atleast_1d(d), np.atleast_1d(m), np.atleast_1d(cpa))])
    return np.asarray(vix, float) / 100 * ratio.reshape(np.shape(d))


def price(calib: dict, vix, S, K, expiry, ts, cp) -> np.ndarray:
    T = years_to(np.broadcast_to(np.asarray(pd.to_datetime(expiry)), np.shape(np.atleast_1d(ts))), np.atleast_1d(ts))
    return bs(S, K, T, model_iv(calib, vix, T, K, S, cp), cp)


def validate(cfg: dict, chain_frame: pd.DataFrame, vix: pd.Series, calib: dict) -> pd.DataFrame:
    """Model price vs the real bhavcopy close, near-the-money (|log K/S| < 3%),
    by days to expiry: median and 90th-percentile absolute error as % of premium."""
    c = chain_frame.dropna(subset=["close", "spot"])
    c = c[(c["close"] > 2) & (np.abs(np.log(c["strike"] / c["spot"])) < 0.03)]
    ts = c["date"] + pd.Timedelta(hours=15, minutes=30)
    cp = np.where(c["type"] == "CE", 1.0, -1.0)
    T = years_to(c["expiry"], ts)
    model = bs(c["spot"], c["strike"], T, model_iv(calib, vix.reindex(c["date"]).to_numpy(), T, c["strike"], c["spot"], cp), cp)
    err = np.abs(model / c["close"].to_numpy() - 1) * 100
    out = pd.DataFrame({"dte_days": pd.cut(T * YEAR_DAYS, DTE_BUCKETS), "abs_err_pct": err,
                        "bias_pct": (model / c["close"].to_numpy() - 1) * 100}).dropna()
    table = out.groupby("dte_days", observed=True).agg(n=("abs_err_pct", "size"),
                                                       median_abs_err_pct=("abs_err_pct", "median"),
                                                       p90_abs_err_pct=("abs_err_pct", lambda x: x.quantile(0.9)),
                                                       median_bias_pct=("bias_pct", "median")).round(2)
    table.to_csv(cfg["runtime"] / "cache" / "option_pricing_validation.csv")
    return table


def validate_minute(cfg: dict, src: dict, calib: dict, every: int = 30) -> pd.DataFrame:
    """Model price vs the real Upstox minute close (every `every`-th bar), for
    near-the-money contracts (|log K/S| < 3%), by days to expiry: the error the
    backtest carries wherever it still falls back to the model."""
    from macro_shock.data import option_history as oh

    idx = src["minute"]["close"]
    vix = src["vix"]["close"]
    rows = []
    for path in sorted(oh.root(cfg).glob("expiry=*.parquet")):
        f = pd.read_parquet(path, columns=["ts", "close", "strike", "type", "expiry"]).iloc[::every]
        S = idx.reindex(f["ts"]).to_numpy()
        ok = np.isfinite(S) & (f["close"].to_numpy() > 2) & (np.abs(np.log(f["strike"].to_numpy() / S)) < 0.03)
        f, S = f[ok], S[ok]
        if f.empty:
            continue
        day = f["ts"].dt.tz_localize(None).dt.normalize()
        v = vix.shift(1).reindex(day).to_numpy()          # previous close: known at the time
        cp = np.where(f["type"] == "CE", 1.0, -1.0)
        T = years_to(f["expiry"], f["ts"])
        model = bs(S, f["strike"].to_numpy(), T, model_iv(calib, v, T, f["strike"].to_numpy(), S, cp), cp)
        rows.append(pd.DataFrame({"dte": T * YEAR_DAYS, "err": model / f["close"].to_numpy() - 1}))
    if not rows:
        return pd.DataFrame()
    e = pd.concat(rows).dropna()
    e["dte_days"] = pd.cut(e["dte"], DTE_BUCKETS)
    table = e.groupby("dte_days", observed=True)["err"].agg(
        n="size", median_abs_err_pct=lambda x: (x.abs().median() * 100),
        p90_abs_err_pct=lambda x: (x.abs().quantile(0.9) * 100), median_bias_pct=lambda x: x.median() * 100).round(2)
    table.to_csv(cfg["runtime"] / "cache" / "option_pricing_validation_minute.csv")
    return table
