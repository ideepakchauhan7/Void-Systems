"""Decision rows and the point-in-time feature matrix.

Two kinds of decision row:

* session -- every session at 09:10 IST (pre-open). Everything known overnight
  is in; the entry is the open (or open + latency). Swing and positional styles
  decide here.
* event   -- every event from the database (curated excluded unless asked), at the
  moment it was known. Events that share an entry (a US print at 18:00 and a
  FRED-derived shock at 03:00 both enter at the next open) collapse into one row,
  triggered by the most severe. Intraday and tactical styles decide here.

Each feature block is joined with `store.asof` (strictly before the decision,
with a staleness limit), so no block can see its own session's future.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from macro_shock import TZ
from macro_shock.data import events as ev_mod
from macro_shock.data import breadth, flows, macro, market, news, nsdl, options, schedule
from macro_shock.data.store import asof, at
from macro_shock.features import labels as lab
from macro_shock.models import text

PREOPEN = "09:10"
OPEN_MIN, CLOSE_MIN = 9 * 60 + 15, 15 * 60 + 30


# ------------------------------------------------------------------ sources

def load_sources(cfg: dict, refresh: bool = False) -> dict:
    nifty = market.daily(cfg, cfg["market"]["nifty"])
    src = {"nifty": nifty, "vix": market.daily(cfg, cfg["market"]["vix"]),
           "minute": market.minute(cfg, cfg["market"]["nifty"]),
           "levels": market.global_levels(cfg, refresh), "releases": macro.releases(cfg, refresh),
           "news": news.load(cfg), "fii": flows.fii(cfg, nifty.index), "futures": flows.futures(cfg, nifty),
           "options": flows.options(cfg)}
    src["fpi"] = nsdl.features(cfg)
    src["option_chain"] = options.chain(cfg, nifty)
    src["breadth"] = breadth.features(cfg)
    src["calendar"] = schedule.features(nifty.index.min(), pd.Timestamp.now().normalize() + pd.Timedelta(days=7),
                                        options.expiries(cfg, nifty.index, src["option_chain"]))
    if not (cfg["runtime"] / "cache" / "iv_calibration.json").exists():
        options.calibrate(cfg, src["option_chain"], src["vix"]["close"])
    src["changes"] = driver_changes(cfg, src)
    src["events"] = ev_mod.build(cfg, src["changes"], src["releases"], src["news"], minute=src["minute"])
    return src


def driver_changes(cfg: dict, src: dict) -> dict[str, pd.DataFrame]:
    out = {s["name"]: market.changes(src["levels"][s["name"]], s["kind"]) for s in cfg["global_series"].values()}
    v = src["vix"]["close"]
    out["india_vix"] = pd.DataFrame({"value": v, "chg1": v.diff(), "chg5": v.diff(5),
                                     "available_at": at(v.index, 0, "15:30")})
    out["fpi_equity"] = nsdl.flow_changes(cfg)
    spread = (out["nasdaq"]["chg1"] - out["spx"]["chg1"]).dropna()
    out["tech_spread"] = pd.DataFrame({"chg1": spread, "available_at": out["nasdaq"].loc[spread.index, "available_at"]})
    return out


# ------------------------------------------------------------------ blocks

def india_block(src: dict) -> pd.DataFrame:
    n, v = src["nifty"], src["vix"]["close"].reindex(src["nifty"].index)
    c = n["close"]
    lc = np.log(c)
    r = lc.diff()
    f = pd.DataFrame({f"nifty_ret{k}": lc.diff(k) for k in (1, 5, 10, 20, 60)})
    f["nifty_ma50_gap"] = c / c.rolling(50).mean() - 1
    f["nifty_ma200_gap"] = c / c.rolling(200).mean() - 1
    f["nifty_rv20"] = r.rolling(20).std()
    f["nifty_rv60"] = r.rolling(60).std()
    f["nifty_dd_52w"] = c / c.rolling(250, min_periods=120).max() - 1
    f["nifty_range1"] = (n["high"] - n["low"]) / c
    f["vix"] = v
    f["vix_chg1"] = v.diff()
    f["vix_chg5"] = v.diff(5)
    f["vix_pct1y"] = v.rolling(250, min_periods=120).rank(pct=True)
    return f.assign(available_at=at(f.index, 0, "15:30"))


def global_blocks(cfg: dict, chg: dict) -> list[pd.DataFrame]:
    blocks = []
    for spec in cfg["global_series"].values():
        name, f = spec["name"], chg[spec["name"]]
        cols = {f"{name}_chg1": f["chg1"], f"{name}_chg5": f["chg5"]}
        if spec["kind"] != "price":
            cols[f"{name}_lvl"] = f["value"]
        blocks.append(pd.DataFrame(cols).assign(available_at=f["available_at"]))
    t = chg["tech_spread"]
    blocks.append(pd.DataFrame({"tech_spread_chg1": t["chg1"], "available_at": t["available_at"]}))
    return blocks


def policy_block(chg: dict, releases: dict) -> list[pd.DataFrame]:
    """Policy stance and dollar liquidity: the Fed's 3-month target change, where
    the 2y trades against funds (hikes priced), curve slope; India's call-money
    rate change over three months."""
    lv = {k: chg[k].set_index("available_at")["value"] for k in ("fed_target", "ust2y", "fed_funds", "ust10y")}
    us = pd.DataFrame({"fed_stance_3m": lv["fed_target"].diff(63)})
    daily = pd.concat([lv["ust2y"], lv["fed_funds"], lv["ust10y"]], axis=1, keys=["u2", "ff", "u10"]).ffill(limit=5)
    rates = pd.DataFrame({"us_2y_minus_ff": daily["u2"] - daily["ff"], "ust_slope": daily["u10"] - daily["u2"]})
    call = releases["in_call_rate"]
    india = pd.DataFrame({"in_call_rate_chg3": call["val"].diff(3).values}, index=pd.DatetimeIndex(call["available_at"]))
    return [f.rename_axis("available_at").reset_index() for f in (us, rates, india)]


def event_block(ts: pd.DatetimeIndex, events: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Per theme: severity decayed exponentially since each event, and the same
    signed by direction; plus 0/1 flags for named sub-themes in the last 24 hours.
    Only events strictly before the decision count."""
    t = ts.asi8
    look = pd.Timedelta(days=cfg["events"]["lookback_days"]).value
    tau = pd.Timedelta(days=cfg["events"]["decay_days"]).value
    day = pd.Timedelta(hours=24).value
    out = {}
    for theme, g in events.groupby("theme"):
        et = g["ts"].sort_values()
        e = et.values.astype("datetime64[ns]").astype(np.int64)
        sev = g.loc[et.index, "severity"].to_numpy(float)
        sgn = g.loc[et.index, "direction"].to_numpy(float)
        hi, lo = np.searchsorted(e, t, "left"), np.searchsorted(e, t - look, "left")
        inten, signed = np.zeros(len(t)), np.zeros(len(t))
        for i in range(len(t)):
            w = np.exp(-(t[i] - e[lo[i]:hi[i]]) / tau) * sev[lo[i]:hi[i]]
            inten[i], signed[i] = w.sum(), (w * sgn[lo[i]:hi[i]]).sum()
        out[f"evt_{theme}"], out[f"evt_{theme}_signed"] = inten, signed
    for flag in cfg["events"]["flags"]:
        e = np.sort(events.loc[events["sub_theme"] == flag, "ts"].values.astype("datetime64[ns]").astype(np.int64))
        out[f"flag_{flag}"] = (np.searchsorted(e, t, "left") > np.searchsorted(e, t - day, "left")).astype(float)
    return pd.DataFrame(out, index=ts)


def trigger_block(rows: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    themes = sorted({r["theme"] for r in cfg["market_shocks"]["rules"]} | {r["theme"] for r in cfg["news_themes"]} | {"macro_policy", "intraday_shock"})
    f = pd.DataFrame({f"trig_{t}": (rows["trigger_theme"] == t).astype(float) for t in themes}, index=rows.index)
    for s in ("market", "news", "calendar"):
        f[f"trig_src_{s}"] = (rows["trigger_source"] == s).astype(float)
    f["trig_severity"] = rows["trigger_severity"].astype(float)
    f["trig_direction"] = rows["trigger_direction"].astype(float)
    f["trig_n_events"] = rows["n_events"].astype(float)
    return f


def intraday_block(ts: pd.DatetimeIndex, src: dict) -> pd.DataFrame:
    """For decisions inside the session: return since today's open to the last
    closed minute bar, and today's opening gap. NaN outside the session or
    before minute data exists (2022-01)."""
    m, daily = src["minute"], src["nifty"]
    wall = ts.tz_convert(TZ)
    day = wall.tz_localize(None).normalize()
    idx = m.index.searchsorted(wall - pd.Timedelta(minutes=1), "right") - 1   # bar t closes at t+1m
    ok = idx >= 0
    last = pd.Series(np.where(ok, m["close"].to_numpy()[np.clip(idx, 0, None)], np.nan), index=ts)
    same_day = ok & (m.index[np.clip(idx, 0, None)].tz_localize(None).normalize() == day)
    op = daily["open"].reindex(day).to_numpy()
    prev = daily["close"].shift(1).reindex(day).to_numpy()
    return pd.DataFrame({"intra_ret_open": np.where(same_day, np.log(last.to_numpy() / op), np.nan),
                         "intra_gap": np.where(same_day, np.log(op / prev), np.nan)}, index=ts)


# ------------------------------------------------------------------ rows

def entries(ts: pd.DatetimeIndex, src: dict) -> pd.DataFrame:
    """First fill at or after `ts`: the next minute bar's open inside a session
    with minute data, otherwise the next session's open. `approx` marks an
    in-session decision pushed to the next open for lack of minute data."""
    sessions = src["nifty"].index
    m = src["minute"]
    wall = ts.tz_convert(TZ)
    day = wall.tz_localize(None).normalize()
    tod = wall.hour * 60 + wall.minute + wall.second / 60
    k = m.index.searchsorted(wall, "left")
    bar_ok = k < len(m)
    bar_ts = m.index[np.clip(k, 0, len(m) - 1)]
    in_session = (tod >= OPEN_MIN) & (tod < CLOSE_MIN) & np.asarray(day.isin(sessions))
    intraday = in_session & bar_ok & (bar_ts.tz_localize(None).normalize() == day)
    nxt = sessions.searchsorted(day, "left")
    nxt = np.where((tod >= OPEN_MIN) | ~np.asarray(day.isin(sessions)), sessions.searchsorted(day, "right"), nxt)
    valid = nxt < len(sessions)
    nsess = sessions[np.clip(nxt, 0, len(sessions) - 1)]
    open_ts = at(nsess, 0, "09:15")
    out = pd.DataFrame({
        "entry_ts": np.where(intraday, bar_ts, open_ts),
        "entry_px": np.where(intraday, m["open"].to_numpy()[np.clip(k, 0, len(m) - 1)], src["nifty"]["open"].reindex(nsess).to_numpy()),
        "entry_session": np.where(intraday, day, nsess),
        "entry_kind": np.where(intraday, "minute", "open"),
        "approx": in_session & ~intraday,
        "valid": intraday | valid,
    }, index=ts)
    out["entry_ts"] = pd.to_datetime(out["entry_ts"], utc=True).dt.tz_convert(TZ)
    out["entry_session"] = pd.to_datetime(out["entry_session"])
    return out


def session_rows(src: dict, latency: pd.Timedelta) -> pd.DataFrame:
    ts = at(src["nifty"].index, 0, PREOPEN)
    e = entries(ts + latency, src).assign(ts=ts)
    return e[e.pop("valid")].reset_index(drop=True).assign(
        row_type="session", trigger_theme="none", trigger_sub_theme="none", trigger_source="none",
        trigger_severity=0, trigger_direction=0, n_events=0)


def event_rows(cfg: dict, src: dict, latency: pd.Timedelta, include_curated: bool = False) -> pd.DataFrame:
    ev = src["events"] if include_curated else ev_mod.for_features(cfg, src["events"])
    ev = ev[ev["ts"] >= at([src["nifty"].index[0]], 0, "00:00")[0]].reset_index(drop=True)
    ev = ev.join(entries(pd.DatetimeIndex(ev["ts"]) + latency, src).reset_index(drop=True))
    ev = ev[ev.pop("valid")]
    ev = ev.sort_values(["entry_ts", "severity", "ts"])
    top = ev.groupby("entry_ts").tail(1).set_index("entry_ts")
    agg = ev.groupby("entry_ts").agg(ts=("ts", "max"), n_events=("ts", "size"))
    rows = top.drop(columns=["ts"]).join(agg).reset_index()
    return rows.rename(columns={"theme": "trigger_theme", "sub_theme": "trigger_sub_theme", "source": "trigger_source",
                                "severity": "trigger_severity", "direction": "trigger_direction",
                                "description": "trigger_description"}).assign(row_type="event")


# ------------------------------------------------------------------ assemble

def features(cfg: dict, src: dict, rows: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    ts = pd.DatetimeIndex(rows["ts"])
    age = pd.Timedelta(days=cfg["max_age_days"])
    blocks = [("india_market", india_block(src), pd.Timedelta(days=5))]
    blocks += [("global_markets", b, age) for b in global_blocks(cfg, src["changes"])]
    blocks += [("policy_liquidity", b, pd.Timedelta(days=120)) for b in policy_block(src["changes"], src["releases"])]
    blocks += [("macro_surprise", b, pd.Timedelta(days=120)) for b in macro.feature_blocks(src["releases"])]
    blocks += [("positioning", src[k], pd.Timedelta(days=7)) for k in ("fii", "futures", "options")]
    blocks.append(("breadth", src["breadth"], pd.Timedelta(days=5)))
    blocks.append(("calendar", src["calendar"], pd.Timedelta(days=2)))
    if len(src["fpi"]):
        blocks.append(("fpi_flows", src["fpi"], pd.Timedelta(days=5)))
    nf = news.features(cfg, src["news"])
    if len(nf):
        blocks.append(("news_sentiment", nf, pd.Timedelta(days=2)))
    tf = text.features(cfg)
    if len(tf):
        blocks.append(("text_sentiment", tf, pd.Timedelta(days=2)))
    parts, groups = [], {}
    for group, block, max_age in blocks:
        joined = asof(ts, block.reset_index(drop=True), max_age)
        parts.append(joined)
        groups.update({c: group for c in joined.columns})
    evb = event_block(ts, ev_mod.for_features(cfg, src["events"]), cfg)
    parts.append(evb)
    groups.update({c: "events" for c in evb.columns})
    intra = intraday_block(ts, src)
    parts.append(intra)
    groups.update({c: "intraday" for c in intra.columns})
    X = pd.concat(parts, axis=1)
    if (rows["row_type"] == "event").any():
        trig = trigger_block(rows.set_axis(ts), cfg)
        X = X.join(trig)
        groups.update({c: "trigger" for c in trig.columns})
    X = X.loc[:, X.notna().any()]
    return X.reset_index(drop=True), {c: groups[c] for c in X.columns}


def dataset(cfg: dict, src: dict, row_type: str, latency_minutes: float | None = None,
            include_curated: bool = False) -> dict:
    latency = pd.Timedelta(minutes=cfg["latency_minutes"] if latency_minutes is None else latency_minutes)
    rows = session_rows(src, latency) if row_type == "session" else event_rows(cfg, src, latency, include_curated)
    rows = rows.reset_index(drop=True)
    X, groups = features(cfg, src, rows)
    Y = lab.make(cfg, src, rows, X["nifty_rv60"])
    return {"rows": rows, "X": X, "Y": Y, "groups": groups}
