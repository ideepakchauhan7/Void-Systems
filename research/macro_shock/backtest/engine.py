"""Event-driven backtest over walk-forward (out-of-sample) predictions only.

Decisions from every enabled style are merged into one timeline and taken in
order, so the styles compete for the same exposure caps and loss limits, as they
would live. For each decision: signal -> size -> risk check -> fill -> path.

* Instrument: strategy/fno.py turns each index signal into NIFTY futures or a
  bought NIFTY option, sized by the adaptive risk budget on current equity.
  Stop, target and time exit are set on the INDEX path; the position's price at
  entry, exit and each daily close is the futures level (basis ignored) or the
  calibrated Black-Scholes option value (data/options.py), plus half-spread.
* Entry: first bar at or after decision + latency (built into the dataset).
* Partial fills: floor(lots x fill_ratio); zero fills are recorded as unfilled.
* Exit: stop and target checked on every bar after entry, minute bars on
  sessions that have them, daily bars otherwise. A gap through a level fills at
  the open, and a bar touching both assumes the stop first. Otherwise the time
  exit at the horizon (open of the exit session, or the exit minute), and
  intraday-only styles are flat by the session's last bar.
* Costs: data.research.india_costs per side (futures on notional, options on
  premium), times cost_mult for stress.
* P&L is marked to market at each daily close, so drawdowns include open trades.
  Sizes compound: each trade is sized off equity = capital + realised P&L.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from macro_shock import TZ
from macro_shock.data import option_history as oh
from macro_shock.data import options as opt
from macro_shock.features.labels import sigma_scale
from macro_shock.strategy import fno
from macro_shock.strategy import signals as sg


@dataclass
class Params:
    cost_mult: float = 1.0
    fill_ratio: float | None = None
    themes: tuple[str, ...] | None = None          # only decisions triggered by these themes
    exclude: tuple[tuple[str, str], ...] = ()       # (start, end) periods removed
    styles: tuple[str, ...] | None = None
    real_options: bool = True                        # real Upstox option bars where the history covers a trade
    enforce_halt: bool = False                       # research: record drawdown halts, keep trading (live enforces)


def _path(src: dict, entry_ts: pd.Timestamp, exit_ts: pd.Timestamp) -> pd.DataFrame:
    """Bars from entry to exit: minute bars where they exist, daily bars (stamped
    at 09:15) elsewhere. The exit bar itself is excluded: we leave at its open."""
    m = src["minute"]
    mins = m[(m.index >= entry_ts) & (m.index < exit_ts)]
    d = src["nifty"]
    days = d[(d.index >= entry_ts.tz_localize(None).normalize()) & (d.index < exit_ts.tz_localize(None).normalize())]
    covered = set(mins.index.tz_localize(None).normalize())
    days = days[~days.index.isin(covered)]
    days = days.set_axis(pd.DatetimeIndex(days.index).tz_localize(TZ) + pd.Timedelta(hours=9, minutes=15))
    if len(days) and days.index[0] < entry_ts:        # entry after that day's open: no daily bar for it
        days = days.iloc[1:]
    return pd.concat([mins, days]).sort_index()


def _exit(src: dict, side: int, entry_ts, exit_ts, stop: float, target: float, exit_px: float, take_profit=None):
    """Walk the index path for the stop and target; otherwise the time exit.
    `take_profit(ts, S) -> bool` (options) fires when the option, valued at the
    bar's favourable extreme, reaches its profit target."""
    for ts, bar in _path(src, entry_ts, exit_ts).iterrows():
        lo, hi, op = bar["low"], bar["high"], bar["open"]
        if take_profit is not None and take_profit(ts, hi if side > 0 else lo):
            return ts, (hi if side > 0 else lo), "take profit"
        hit_stop = lo <= stop if side > 0 else hi >= stop
        hit_tgt = hi >= target if side > 0 else lo <= target
        if hit_stop:
            gap = op < stop if side > 0 else op > stop
            return ts, (op if gap and ts > entry_ts else stop), "stop"
        if hit_tgt:
            gap = op > target if side > 0 else op < target
            return ts, (op if gap and ts > entry_ts else target), "target"
    return exit_ts, exit_px, "time"


def _vix_asof(src: dict, ts) -> float:
    """India VIX close of the last session before `ts` (pricing input only)."""
    v = src["vix"]["close"]
    i = v.index.searchsorted(pd.Timestamp(ts).tz_convert(TZ).tz_localize(None).normalize(), "left") - 1
    return float(v.iloc[max(i, 0)])


def _mtm(src: dict, pos: dict, qty: float, entry_ts, entry_px, exit_ts, exit_px, calib, real=None) -> pd.Series:
    """Daily P&L of one position, marked at each session close between entry and
    exit: futures at the index close; options at the contract's real last trade
    when `real` minute bars cover the day, else repriced with that day's VIX."""
    closes = src["nifty"]["close"]
    d0, d1 = entry_ts.tz_localize(None).normalize(), exit_ts.tz_localize(None).normalize()
    marks = closes[(closes.index >= d0) & (closes.index < d1)]
    if pos["kind"] == "option" and len(marks):
        ts = marks.index + pd.Timedelta(hours=15, minutes=30)
        vix = src["vix"]["close"].reindex(marks.index).ffill().to_numpy()
        model = pd.Series(fno.value(pos, ts, marks.to_numpy(), vix, calib), index=marks.index)
        marks = oh.daily_closes(real).reindex(marks.index).fillna(model) if real is not None else model
    prices = pd.concat([pd.Series([entry_px], index=[d0]), marks, pd.Series([exit_px], index=[d1])])
    direction = pos["side"] if pos["kind"] == "future" else 1      # a bought option gains when it rises
    return (direction * qty * prices.diff().iloc[1:]).groupby(level=0).sum()


def run(cfg: dict, src: dict, decisions: pd.DataFrame, params: Params = Params()) -> dict:
    """`decisions`: one row per (style, decision) with ts, entry_ts, entry_px,
    trigger_theme, vix, rv60 and, per horizon h the style reads, p0_h..p4_h and
    exp_ret_h / ret_sd_h (out-of-sample)."""
    inst = cfg["instrument"]
    fill_ratio = inst["fill_ratio"] if params.fill_ratio is None else params.fill_ratio
    sessions = src["nifty"].index
    calib = opt.load_calibration(cfg)
    expiries = opt.expiries(cfg, sessions, src.get("option_chain"))
    vix_pct = src["vix"]["close"].rolling(250, min_periods=120).rank(pct=True)
    book = sg.RiskBook(cfg, enforce_halt=params.enforce_halt)
    trades, skipped, daily = [], [], []
    d = decisions.sort_values("ts")
    if params.themes:
        d = d[d["trigger_theme"].isin(params.themes)]
    if params.styles:
        d = d[d["style"].isin(params.styles)]
    for a, b in params.exclude:
        d = d[~d["ts"].between(pd.Timestamp(a, tz=TZ), pd.Timestamp(b, tz=TZ))]
    m_index = src["minute"].index
    for _, r in d.iterrows():
        style = r["style"]
        s = cfg["styles"][style]
        preds = {}
        for h in [s["primary"], *s.get("confirm", [])]:
            if f"p0_{h}" in r and pd.notna(r[f"p0_{h}"]):
                preds[h] = pd.Series({**{f"p{k}": r[f"p{k}_{h}"] for k in range(5)},
                                      "exp_ret": r[f"exp_ret_{h}"], "ret_sd": r[f"ret_sd_{h}"],
                                      "sigma_h": r["rv60"] * sigma_scale(cfg["horizons"][h])})
        sig, why = sg.decide(cfg, style, preds, r["vix"], r["entry_px"], params.cost_mult, r["trigger_theme"], r["ts"])
        if sig is None:
            skipped.append({"ts": r["ts"], "style": style, "reason": why})
            continue
        entry_ts = pd.Timestamp(r["entry_ts"])
        if "entry_window" in s:
            hhmm = entry_ts.strftime("%H:%M")
            if not (s["entry_window"][0] <= hhmm <= s["entry_window"][1]):
                skipped.append({"ts": r["ts"], "style": style, "reason": "outside entry window"})
                continue
        ok, why = book.allow(entry_ts)
        if not ok:
            skipped.append({"ts": r["ts"], "style": style, "reason": why})
            continue
        spec = cfg["horizons"][sig.horizon]
        if "sessions" in spec:
            j = sessions.searchsorted(pd.Timestamp(r["entry_session"])) + spec["sessions"]
            if j >= len(sessions):
                continue
            exit_ts = pd.Timestamp(sessions[j]).tz_localize(TZ) + pd.Timedelta(hours=9, minutes=15)
            exit_S = src["nifty"]["open"].iloc[j]
        else:
            k = m_index.searchsorted(entry_ts) + spec["minutes"]
            if k >= len(m_index):
                continue
            exit_ts, exit_S = m_index[k], src["minute"]["open"].iloc[k]
        if s.get("intraday_only"):
            day_bars = m_index[m_index.normalize() == entry_ts.normalize()]
            if len(day_bars) and exit_ts > day_bars[-1]:
                exit_ts, exit_S = day_bars[-1], src["minute"]["close"].loc[day_bars[-1]]
        S0 = float(r["entry_px"])
        stop_S, target_S = sg.brackets(cfg, sig, S0)
        vix0 = _vix_asof(src, entry_ts)
        cap = cfg["fno"].get("option_max_hold_sessions", {}).get(style)
        opt_exit_ts, opt_exit_S = exit_ts, exit_S
        if cap and "sessions" in spec and cap < spec["sessions"]:
            jc = sessions.searchsorted(pd.Timestamp(r["entry_session"])) + cap
            opt_exit_ts = pd.Timestamp(sessions[jc]).tz_localize(TZ) + pd.Timedelta(hours=9, minutes=15)
            opt_exit_S = src["nifty"]["open"].iloc[jc]
        pos, why = fno.plan(cfg, sig, style, entry_ts, S0, stop_S, opt_exit_ts, vix0,
                            float(vix_pct.asof(entry_ts.tz_localize(None).normalize())), book.equity,
                            book.drawdown_pct(), expiries, calib, book.open_risk())
        if pos is None:
            skipped.append({"ts": r["ts"], "style": style, "reason": why})
            continue
        lots = min(pos["lots"], s["max_lots"])
        filled = int(np.floor(lots * fill_ratio))
        if filled == 0:
            skipped.append({"ts": r["ts"], "style": style, "reason": "unfilled"})
            continue
        qty = filled * inst["lot_size"]
        # options carry no stop (the premium is the risk): target, take-profit and time exit them,
        # and an option style with option_max_hold_sessions leaves early to cut time decay
        stop_used = stop_S if pos["kind"] == "future" else (-np.inf if sig.side > 0 else np.inf)
        tp_pct = cfg["fno"].get("option_take_profit_pct")
        # real Upstox minute bars for this contract when the history covers the entry
        real = oh.contract(cfg, pos["expiry"], pos["strike"], pos["cp"]) if pos["kind"] == "option" and params.real_options else None
        real_entry = oh.price_at(real, entry_ts)
        real = real if np.isfinite(real_entry) else None
        prem0 = real_entry if real is not None else float(fno.value(pos, entry_ts, S0, vix0, calib))
        tp = None
        if pos["kind"] == "option":
            exit_ts, exit_S = opt_exit_ts, opt_exit_S
            if tp_pct:
                lvl = prem0 * (1 + tp_pct / 100)
                if real is not None:
                    def tp(ts, S, real=real, lvl=lvl):
                        return oh.price_at(real, ts, "high", pd.Timedelta(0)) >= lvl
                else:
                    def tp(ts, S, pos=pos, lvl=lvl):
                        return fno.value(pos, ts, S, _vix_asof(src, ts), calib) >= lvl
        x_ts, x_S, reason = _exit(src, sig.side, entry_ts, exit_ts, stop_used, target_S, exit_S, tp)
        entry_px = fno.slip(cfg, pos, prem0, True, params.cost_mult)
        pricing = "real" if real is not None else ("model" if pos["kind"] == "option" else "index")
        exit_raw = oh.price_at(real, x_ts) if real is not None else np.nan
        if not np.isfinite(exit_raw):
            if real is not None:
                pricing = "real entry, model exit"
            exit_raw = float(fno.value(pos, x_ts, x_S, _vix_asof(src, x_ts), calib))
        if reason == "take profit":
            exit_raw = prem0 * (1 + tp_pct / 100)          # resting limit order fills at its price
        exit_px = fno.slip(cfg, pos, exit_raw, False, params.cost_mult)
        costs = fno.trade_costs(cfg, pos, qty, entry_px, exit_px, params.cost_mult)
        direction = pos["side"] if pos["kind"] == "future" else 1
        gross = direction * qty * (exit_px - entry_px)
        net = gross - costs
        risk = pos["risk_inr"] * filled / pos["lots"]
        book.add(x_ts, net, risk)
        pnl = _mtm(src, pos, qty, entry_ts, entry_px, x_ts, exit_px, calib, real)
        pnl.iloc[-1] -= costs
        daily.append(pnl.rename(len(trades)))
        trades.append({**{k: v for k, v in sig.as_dict().items() if k != "probs"},
                       "instrument": pos["kind"] if pos["kind"] == "future" else ("CE" if pos["cp"] > 0 else "PE"),
                       "strike": pos.get("strike"), "expiry": pos.get("expiry"), "lots": filled,
                       "entry_ts": entry_ts, "index_entry": S0, "entry_px": entry_px, "exit_ts": x_ts,
                       "index_exit": x_S, "exit_px": exit_px, "exit_reason": reason, "risk_inr": risk,
                       "capital_used_inr": pos["margin_inr"] * filled / pos["lots"], "gross_inr": gross,
                       "cost_inr": costs, "net_inr": net, "return_on_risk": net / risk if risk else np.nan,
                       "equity_at_entry": book.equity, "index_move_pct": (x_S / S0 - 1) * 100 * sig.side,
                       "row_type": r["row_type"], "vix": vix0, "pricing": pricing})
    trades = pd.DataFrame(trades)
    daily_pnl = (pd.concat(daily, axis=1).sum(axis=1).groupby(level=0).sum() if daily else pd.Series(dtype=float))
    if len(decisions):
        idx = sessions[sessions >= pd.Timestamp(decisions["entry_session"].min())]
        daily_pnl = daily_pnl.reindex(idx, fill_value=0.0) if len(daily_pnl) else pd.Series(0.0, index=idx)
    return {"trades": trades, "skipped": pd.DataFrame(skipped), "daily_pnl": daily_pnl,
            "equity": cfg["capital_inr"] + daily_pnl.cumsum(), "halts": book.halts}


def decisions_frame(cfg: dict, datasets: dict, oos: dict[tuple[str, str], pd.DataFrame]) -> pd.DataFrame:
    """One row per (enabled style, decision row with an out-of-sample prediction
    at the style's primary horizon), carrying every horizon the style reads."""
    frames = []
    for style, s in cfg["styles"].items():
        if not s["enabled"]:
            continue
        ds = datasets[s["rows"]]
        base = ds["rows"][["ts", "entry_ts", "entry_px", "entry_session", "trigger_theme", "row_type"]].copy()
        base["vix"] = ds["X"]["vix"]
        base["rv60"] = ds["X"]["nifty_rv60"]
        base["style"] = style
        have = False
        for h in [s["primary"], *s.get("confirm", [])]:
            o = oos.get((s["rows"], h))
            if o is None:
                continue
            cols = [f"p{k}" for k in range(5)] + ["exp_ret", "ret_sd"]
            # joined on the decision time, so a dataset rebuilt with another
            # latency (a stress test) reuses the same predictions
            o = o.drop_duplicates("ts").set_index("ts")[cols].add_suffix(f"_{h}")
            base = base.merge(o, left_on="ts", right_index=True, how="left")
            have = have or h == s["primary"]
        if have:
            frames.append(base[base[f"p0_{s['primary']}"].notna()])
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
