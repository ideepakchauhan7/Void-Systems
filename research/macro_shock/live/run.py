"""Near-real-time loop, every `live.interval_sec`:

1. refresh inputs: FRED once a day, the last 3 days of GDELT slots (15-minute),
   today's Upstox 1-minute NIFTY and India VIX, and the RSS headline log;
2. rebuild the event table and find events that arrived since the last cycle;
   at 09:05-09:14 add the day's pre-open decision row;
3. build features for those rows with the SAME code as the backtest, and run the
   final models for every horizon the enabled styles read;
4. decide, size and risk-check each style's signal, send entries through the
   broker (paper / Upstox sandbox / gated live), and manage stops, targets and
   time exits for open positions;
5. log signals, orders, fills, P&L and alerts under runtime/macro_shock/live/,
   and write status.json.

Alerts: drawdown beyond live.drawdown_alert_pct, exposure above the caps, stale
required inputs (then no new entries), and model degradation (the rolling
log-loss of resolved live predictions exceeds the walk-forward log-loss by
live.degradation_ratio).
"""
from __future__ import annotations

import json
import time
import traceback

import numpy as np
import pandas as pd

from macro_shock import REPO, TZ
from macro_shock.data import macro, market, news, nse_fo, nsdl
from macro_shock.features import build
from macro_shock.features.labels import sigma_scale
from macro_shock.data import options as opt
from macro_shock.live.broker import Broker, contract_for, last_price, nifty_contracts
from macro_shock.models import train
from macro_shock.strategy import fno
from macro_shock.strategy import signals as sg


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz=TZ)


def session_calendar(start: pd.Timestamp, n: int) -> pd.DatetimeIndex:
    """The next sessions from `start`, weekdays less NSE's announced holidays."""
    hol = json.loads((REPO / "research/data/universe/nse_holidays_announced.json").read_text())["holidays"]
    days = pd.bdate_range(start.tz_localize(None).normalize(), periods=n * 2 + 20)
    return days[~days.isin(pd.to_datetime(hol))][: n + 1]


def exit_due(cfg: dict, horizon: str, now: pd.Timestamp) -> pd.Timestamp:
    spec = {"sessions": int(horizon[4:])} if horizon.startswith("_cap") else cfg["horizons"][horizon]
    if "minutes" in spec:
        return now + pd.Timedelta(minutes=spec["minutes"])
    day = session_calendar(now, spec["sessions"])[spec["sessions"]]
    return pd.Timestamp(day).tz_localize(TZ) + pd.Timedelta(hours=9, minutes=15)


def overlay_today(cfg: dict, src: dict) -> dict:
    """Append today's Upstox 1-minute bars to the lake history."""
    for key, name in ((cfg["market"]["nifty"], "minute"),):
        today = market.intraday_today(cfg, key)
        src[name] = pd.concat([src[name], today[~today.index.isin(src[name].index)]]).sort_index()
    vix = market.intraday_today(cfg, cfg["market"]["vix"])
    src["vix_live"] = float(vix["close"].iloc[-1]) if len(vix) else np.nan
    return src


def staleness(cfg: dict, src: dict) -> list[str]:
    now = _now()
    stale = []
    last = {"nifty": src["minute"].index.max(), "india_vix": pd.Timestamp(src["vix"].index.max()).tz_localize(TZ)}
    for name in cfg["live"]["required"]:
        if now - last[name] > pd.Timedelta(days=cfg["live"]["stale_days"]):
            stale.append(f"{name} last seen {last[name]}")
    return stale


def decision_rows(cfg: dict, src: dict, since: pd.Timestamp, now: pd.Timestamp, preopen_done: bool) -> pd.DataFrame:
    rows = []
    ev = src["events"][(src["events"]["ts"] > since) & (src["events"]["ts"] <= now) & (src["events"]["source"] != "curated")]
    if len(ev):
        top = ev.sort_values(["severity", "ts"]).iloc[-1]
        rows.append({"ts": now, "row_type": "event", "trigger_theme": top["theme"], "trigger_sub_theme": top["sub_theme"],
                     "trigger_source": top["source"], "trigger_severity": top["severity"],
                     "trigger_direction": top["direction"], "n_events": len(ev), "trigger_description": top["description"]})
    if not preopen_done and now.hour == 9 and 5 <= now.minute < 15:
        rows.append({"ts": now, "row_type": "session", "trigger_theme": "none", "trigger_sub_theme": "none",
                     "trigger_source": "none", "trigger_severity": 0, "trigger_direction": 0, "n_events": 0})
    return pd.DataFrame(rows)


def predictions(cfg: dict, src: dict, row: pd.Series) -> tuple[dict[str, pd.Series], pd.Series]:
    rows = pd.DataFrame([row])
    X, _ = build.features(cfg, src, rows)
    feats = X.iloc[0]
    preds = {}
    model = cfg["model"]["signal_model"]
    needed = {h for s in cfg["styles"].values() if s["enabled"] and s["rows"] == row["row_type"]
              for h in [s["primary"], *s.get("confirm", [])]}
    for h in needed:
        try:
            bundle = train.load_final(cfg, row["row_type"], h, model)
        except FileNotFoundError:
            continue
        p = train.predict(bundle, X).iloc[0]
        p["sigma_h"] = feats.get("nifty_rv60", np.nan) * sigma_scale(cfg["horizons"][h])
        preds[h] = p
    return preds, feats


def log_prediction(broker: Broker, row: pd.Series, preds: dict, price: float, cfg: dict) -> None:
    for h, p in preds.items():
        broker.log("predictions", {"ts": str(row["ts"]), "row_type": row["row_type"], "horizon": h,
                                   "probs": [float(p[f"p{k}"]) for k in range(5)], "exp_ret": float(p["exp_ret"]),
                                   "sigma_h": float(p["sigma_h"]), "index_px": price,
                                   "due": str(exit_due(cfg, h, pd.Timestamp(row["ts"])))})


def degradation(cfg: dict, broker: Broker, src: dict) -> dict:
    """Rolling live log-loss of resolved predictions vs the walk-forward log-loss."""
    path = broker.dir / "predictions.jsonl"
    if not path.exists():
        return {}
    preds = pd.DataFrame([json.loads(x) for x in path.read_text().splitlines()])
    preds["due"] = pd.to_datetime(preds["due"])
    due = preds[preds["due"] <= _now()]
    if due.empty:
        return {}
    px = src["minute"]["close"]
    out = {}
    for (rt, h), g in due.groupby(["row_type", "horizon"]):
        g = g.tail(cfg["live"]["degradation_window"])
        realised = px.reindex(pd.to_datetime(g["due"]), method="ffill").to_numpy()
        z = np.log(realised / g["index_px"].to_numpy()) / g["sigma_h"].to_numpy()
        y = np.digitize(z, cfg["buckets"]["edges_sigma"])
        P = np.vstack(g["probs"].to_numpy())
        ll = float(-np.mean(np.log(np.clip(P[np.arange(len(y)), y], 1e-12, None))))
        try:
            ref = json.loads((cfg["runtime"] / "models" / rt / h / cfg["model"]["signal_model"] / "metrics.json").read_text())["log_loss"]
        except FileNotFoundError:
            continue
        out[f"{rt}/{h}"] = {"n": len(g), "live_log_loss": ll, "walk_forward_log_loss": ref,
                            "degraded": len(g) >= 10 and ll > ref * cfg["live"]["degradation_ratio"]}
    return out


def cycle(cfg: dict, broker: Broker, state: dict) -> dict:
    now = _now()
    if now.date() != pd.Timestamp(state.get("fred_at", "2000-01-01")).date() and now.hour >= 7:
        market.global_levels(cfg, refresh=True)
        macro.releases(cfg, refresh=True)
        nsdl.backfill(cfg, start=str((now - pd.Timedelta(days=35)).date()))   # last night's FPI flows
        nse_fo.backfill(cfg, start=str((now - pd.Timedelta(days=10)).date()))   # last night's F&O bhavcopy and participant OI
        state["fred_at"] = str(now)
    news.poll_latest(cfg)
    src = overlay_today(cfg, build.load_sources(cfg))
    alerts = [f"stale input: {s}" for s in staleness(cfg, src)]
    contracts = nifty_contracts(cfg)
    expiries = pd.DatetimeIndex(contracts.loc[contracts["instrument_type"] != "FUT", "expiry"]
                                .dt.tz_localize(None).dt.normalize().unique()).sort_values()
    calib = opt.load_calibration(cfg)
    index_px = float(src["minute"]["close"].iloc[-1])
    prices = {k: last_price(cfg, k) for k in {p["instrument_key"] for p in broker.state["positions"]}}
    closed = broker.manage(prices, index_px)
    since = pd.Timestamp(state.get("last_cycle", str(now - pd.Timedelta(seconds=cfg["live"]["interval_sec"]))))
    preopen_done = state.get("preopen_date") == str(now.date())
    rows = decision_rows(cfg, src, since, now, preopen_done)
    vix = src.get("vix_live", np.nan)
    vix_hist = src["vix"]["close"]
    vix_pctile = float((vix_hist.tail(250) < vix).mean()) if np.isfinite(vix) else np.nan
    equity = cfg["capital_inr"] + broker.state["closed_pnl"]
    state["peak"] = max(state.get("peak", equity), equity)
    dd_pct = (state["peak"] - equity) / state["peak"] * 100
    signals = []
    for _, row in rows.iterrows():
        if row["row_type"] == "session":
            state["preopen_date"] = str(now.date())
        preds, feats = predictions(cfg, src, row)
        log_prediction(broker, row, preds, index_px, cfg)
        for style, s in cfg["styles"].items():
            if not s["enabled"] or s["rows"] != row["row_type"]:
                continue
            v = vix if np.isfinite(vix) else feats.get("vix", np.nan)
            sig, why = sg.decide(cfg, style, preds, v, index_px, theme=row["trigger_theme"], ts=now)
            record = {"style": style, "row_type": row["row_type"], "trigger": row.get("trigger_description", ""),
                      "decision": why, **({} if sig is None else sig.as_dict())}
            window = s.get("entry_window")
            if sig is not None and window and not (window[0] <= now.strftime("%H:%M") <= window[1]):
                sig, record["decision"] = None, "outside entry window"
            if sig is not None:
                due = exit_due(cfg, sig.horizon, now)
                cap = cfg["fno"].get("option_max_hold_sessions", {}).get(style)
                spec = cfg["horizons"][sig.horizon]
                opt_due = exit_due(cfg, f"_cap{cap}", now) if cap and "sessions" in spec and cap < spec["sessions"] else due
                stop_S, target_S = sg.brackets(cfg, sig, index_px)
                open_risk = sum(p.get("risk_inr", 0.0) for p in broker.state["positions"])
                plan, why = fno.plan(cfg, sig, style, now, index_px, stop_S, opt_due, v, vix_pctile, equity, dd_pct,
                                     expiries, calib, open_risk)
                if plan is not None and plan["kind"] == "option":
                    due = opt_due
                contract = None if plan is None else contract_for(contracts, plan, due)
                record.update({"plan": plan, "index_stop": stop_S, "index_target": target_S})
                if alerts:
                    record["decision"] = "blocked: " + "; ".join(alerts)
                elif plan is None:
                    record["decision"] = why
                elif contract is None:
                    record["decision"] = "no listed contract for the plan"
                elif risk_block := live_risk(cfg, broker, prices, equity):
                    record["decision"] = risk_block
                else:
                    px = last_price(cfg, contract["instrument_key"])
                    pos = broker.open(sig, plan, contract, px, index_px, stop_S, target_S, due)
                    record.update({"contract": contract["trading_symbol"], "contract_px": px,
                                   "decision": "entered" if pos else "refused by broker checks (see orders.jsonl)"})
            broker.log("signals", record)
            signals.append(record)
    unreal = broker.unrealised(prices)
    marked = cfg["capital_inr"] + broker.state["closed_pnl"] + unreal
    mdd = (state["peak"] - marked) / state["peak"] * 100
    if mdd > cfg["live"]["drawdown_alert_pct"]:
        alerts.append(f"drawdown {mdd:.2f}% from equity peak")
    if len(broker.state["positions"]) > cfg["risk"]["max_positions"]:
        alerts.append(f"{len(broker.state['positions'])} positions above max_positions")
    open_risk = sum(p.get("risk_inr", 0.0) for p in broker.state["positions"])
    if open_risk > marked * cfg["risk"]["max_open_risk_pct"] / 100:
        alerts.append(f"open risk INR {open_risk:,.0f} above cap")
    deg = degradation(cfg, broker, src)
    alerts += [f"model degraded: {k}" for k, v in deg.items() if v["degraded"]]
    for a in alerts:
        broker.log("alerts", {"alert": a})
    state["last_cycle"] = str(now)
    status = {"at": str(now), "mode": cfg["live"]["mode"], "index_px": index_px, "india_vix": vix,
              "capital": cfg["capital_inr"],
              "positions": broker.state["positions"], "closed_pnl": broker.state["closed_pnl"],
              "unrealised": unreal, "equity": marked, "drawdown_pct": mdd, "signals": signals, "closed_now": closed,
              "alerts": alerts, "degradation": deg}
    (broker.dir / "status.json").write_text(json.dumps(status, indent=2, default=str))
    broker.log("pnl", {"closed_pnl": broker.state["closed_pnl"], "unrealised": unreal, "equity": marked})
    return status


def live_risk(cfg: dict, broker: Broker, prices: dict, equity: float) -> str | None:
    """No new entries once today's realised + open loss reaches daily_loss_pct of
    equity, or the drawdown halt is hit."""
    fills = broker.dir / "fills.jsonl"
    today = str(_now().date())
    realised = 0.0
    if fills.exists():
        for line in fills.read_text().splitlines():
            r = json.loads(line)
            if r.get("event") == "exit" and r["at"].startswith(today):
                realised += r["net_inr"]
    if realised + broker.unrealised(prices) <= -equity * cfg["risk"]["daily_loss_pct"] / 100:
        return "daily loss stop"
    if equity < cfg["capital_inr"] * (1 - cfg["risk"]["max_drawdown_pct"] / 100):
        return "drawdown halt"
    return None


def loop(cfg: dict, once: bool = False) -> None:
    broker = Broker(cfg)
    state_path = cfg["runtime"] / "live" / "loop_state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    while True:
        now = _now()
        if now.weekday() < 5 and (9 * 60 + 5) <= now.hour * 60 + now.minute <= (15 * 60 + 30) or once:
            try:
                status = cycle(cfg, broker, state)
                print(f"{now:%H:%M} mode={status['mode']} px={status['index_px']:.1f} pos={len(status['positions'])} "
                      f"signals={len(status['signals'])} alerts={status['alerts']}", flush=True)
            except Exception:  # a bad cycle must not kill the loop; it is logged and retried
                broker.log("alerts", {"alert": "cycle failed", "trace": traceback.format_exc()[-2000:]})
                print(traceback.format_exc(), flush=True)
            state_path.write_text(json.dumps(state, indent=2, default=str))
        if once:
            return
        time.sleep(cfg["live"]["interval_sec"])
