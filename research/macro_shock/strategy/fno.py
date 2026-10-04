"""From an index signal to an F&O position: instrument, strike, expiry, size.

The index is only analysed, never bought. A signal becomes either:

* NIFTY futures (near contract that outlives the hold): cheapest to trade,
  linear, loss unbounded beyond the stop (a gap goes straight through it); or
* a bought NIFTY option: a call for a long view, a put for a short view, ATM or
  `otm_steps` strikes out, with the first expiry after the planned exit. Sized
  so the premium paid is the risk (<= option_premium_risk_pct of equity); it has
  no stop, so the most it can lose is that premium. Exits: target or time.

`prefer` per style picks: "option", "future", or "auto" (futures when the
capital covers margin with a buffer and one lot's stop loss fits the risk budget,
else an option).

Adaptive risk: rupees at risk on a trade = equity x risk%, where

    risk% = base_risk_pct x (0.5 + strength) x vol_mult x drawdown_mult,
    clipped to [min_risk_pct, max_risk_pct],

strength is the signal's confidence (0..1), vol_mult shrinks size when India VIX
sits in its top quintile, and drawdown_mult shrinks it linearly as the drawdown
approaches max_drawdown_pct. Equity compounds: it is capital plus realised P&L.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from data.research.india_costs import InstrumentClass, one_side
from macro_shock.data import options as opt


def risk_pct(cfg: dict, strength: float, vix_pctile: float, drawdown_pct: float) -> float:
    r = cfg["risk"]
    vol_mult = r["high_vix_mult"] if (np.isfinite(vix_pctile) and vix_pctile >= r["high_vix_pctile"]) else 1.0
    dd_mult = max(0.25, 1 - drawdown_pct / r["max_drawdown_pct"])
    return float(np.clip(r["base_risk_pct"] * (0.5 + strength) * vol_mult * dd_mult, r["min_risk_pct"], r["max_risk_pct"]))


def value(pos: dict, ts, S, vix, calib: dict) -> np.ndarray:
    """Mark of the instrument at index level S (futures ~ index; basis ignored)."""
    if pos["kind"] == "future":
        return np.asarray(S, float)
    px = opt.price(calib, vix, S, pos["strike"], pos["expiry"], ts, pos["cp"])
    return float(np.ravel(px)[0]) if np.ndim(S) == 0 else px


def trade_costs(cfg: dict, pos: dict, qty: float, entry_px: float, exit_px: float, mult: float = 1.0) -> float:
    """Statutory costs both sides (india_costs), times `mult` for stress. Options
    are charged on premium turnover; both are bought-then-sold for options."""
    if pos["kind"] == "future":
        cls = InstrumentClass.EQUITY_FUTURES
        sell_first = pos["side"] < 0
    else:
        cls = InstrumentClass.EQUITY_OPTIONS
        sell_first = False
    return mult * (one_side(qty * entry_px, sell_first, cls).total + one_side(qty * exit_px, not sell_first, cls).total)


def slip(cfg: dict, pos: dict, px: float, opening: bool, mult: float = 1.0) -> float:
    """Price after crossing the spread: futures in bps, options in % of premium."""
    f = cfg["fno"]
    buy = (pos["side"] > 0) if (pos["kind"] == "future") else True
    buy = buy if opening else not buy
    s = (cfg["instrument"]["slippage_bps"] / 1e4) if pos["kind"] == "future" else f["option_slippage_pct"] / 100
    return px * (1 + (1 if buy else -1) * s * mult)


def plan(cfg: dict, sig, style: str, entry_ts: pd.Timestamp, S: float, stop_S: float, hold_until: pd.Timestamp,
         vix: float, vix_pctile: float, equity: float, drawdown_pct: float, expiries: pd.DatetimeIndex,
         calib: dict, open_risk: float) -> tuple[dict | None, str]:
    f, r = cfg["fno"], cfg["risk"]
    lot = cfg["instrument"]["lot_size"]
    budget = equity * risk_pct(cfg, sig.strength, vix_pctile, drawdown_pct) / 100
    budget = min(budget, equity * r["max_open_risk_pct"] / 100 - open_risk)
    if budget <= 0:
        return None, "open-risk cap"
    prefer = f["prefer"].get(style, "auto")

    def future() -> tuple[dict | None, str]:
        margin = S * lot * f["futures_margin_pct"] / 100
        loss = abs(S - stop_S) * lot
        lots = int(min(budget // loss, equity // (margin * f["futures_capital_buffer_x"])))
        if lots < 1:
            return None, f"futures: 1 lot risks INR {loss:,.0f} / needs margin INR {margin:,.0f}"
        return {"kind": "future", "side": sig.side, "lots": lots, "qty": lots * lot, "risk_inr": lots * loss,
                "margin_inr": lots * margin}, "future"

    def option() -> tuple[dict | None, str]:
        """Premium is the risk: buy as many lots as fit in option_premium_risk_pct
        of equity (shrunk by the VIX and drawdown multipliers), no stop, so the
        most a trade can lose is what was paid. Nearest-to-the-money strike
        (preferred steps, then further out) where at least one lot fits."""
        cp = 1 if sig.side > 0 else -1
        mdae = f["min_days_after_exit"]
        expiry = opt.pick_expiry(expiries, entry_ts, hold_until, mdae.get(style, mdae.get("default", 1)) if isinstance(mdae, dict) else mdae)
        mult = risk_pct(cfg, 0.5, vix_pctile, drawdown_pct) / r["base_risk_pct"]      # vol x drawdown only
        spend = min(equity * f["option_premium_risk_pct"] / 100 * min(mult, 1.0),
                    equity * r["max_open_risk_pct"] / 100 - open_risk)
        first = f["otm_steps"].get(style, 0)
        why = "no strike fits"
        for steps in range(first, max(first, f["max_otm_steps"]) + 1):
            pos = {"kind": "option", "side": sig.side, "cp": cp, "strike": opt.atm_strike(S, cp, steps), "expiry": expiry}
            prem = float(value(pos, entry_ts, S, vix, calib))
            if not np.isfinite(prem) or prem < f["min_premium"]:
                why = f"option premium {prem:.2f} below min_premium"
                break
            lots = int(spend // (prem * lot))
            if lots >= 1:
                paid = lots * prem * lot
                return {**pos, "lots": lots, "qty": lots * lot, "premium": prem, "otm_steps": steps,
                        "risk_inr": paid, "margin_inr": paid}, "option"
            why = f"option {steps} OTM: 1 lot premium INR {prem * lot:,.0f} > spend INR {spend:,.0f}"
        return None, why

    if prefer == "option":
        return option()
    if prefer == "future":
        p, why = future()
        return (p, why) if p else option()
    p, why = future()          # auto: futures when they fit, else an option
    return (p, why) if p else option()
