"""Signals, sizing and risk: one implementation for the backtest and the live loop.

A style (scalp, tactical, swing, positional) reads the model's bucket
probabilities at its primary horizon:

    edge = P(mild up) + P(strong up) - P(mild down) - P(strong down)

It goes long when edge >= min_prob_edge and short when edge <= -min_prob_edge,
but only if (a) no confirm horizon's expected return points the other way,
(b) the expected move beats the round-trip cost plus the hurdle
(max(hurdle_min_bps, risk-free over the hold)), and (c) India VIX is below vix_max.

Instrument choice and size are in strategy/fno.py: the index signal is traded
in NIFTY futures or a bought NIFTY option, sized by an adaptive risk budget.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from data.research.india_costs import InstrumentClass, round_trip_bps

MINUTES_PER_SESSION = 375.0


@dataclass
class Signal:
    ts: pd.Timestamp
    style: str
    horizon: str
    side: int
    edge: float
    exp_ret_bps: float
    ret_sd_bps: float
    cost_bps: float
    hurdle_bps: float
    strength: float
    sigma_h: float
    probs: list = field(default_factory=list)
    theme: str = "none"

    def as_dict(self) -> dict:
        d = asdict(self)
        d["ts"] = str(self.ts)
        return d


def holding_minutes(spec: dict) -> float:
    return spec["sessions"] * MINUTES_PER_SESSION if "sessions" in spec else float(spec["minutes"])


def hurdle_bps(cfg: dict, spec: dict) -> float:
    years = holding_minutes(spec) / (MINUTES_PER_SESSION * 252)
    return max(cfg["risk"]["hurdle_min_bps"], cfg["risk"]["hurdle_rf_annual"] * years * 1e4)


def cost_bps(cfg: dict, notional: float, cost_mult: float = 1.0) -> float:
    inst = cfg["instrument"]
    statutory = round_trip_bps(max(notional, 1.0), InstrumentClass(inst["cost_class"]))
    return cost_mult * (statutory + 2 * inst["slippage_bps"])


def decide(cfg: dict, style: str, preds: dict[str, pd.Series], vix: float, price: float,
           cost_mult: float = 1.0, theme: str = "none", ts=None) -> tuple[Signal | None, str]:
    s = cfg["styles"][style]
    spec = cfg["horizons"][s["primary"]]
    p = preds.get(s["primary"])
    if p is None or p[["p0", "p1", "p2", "p3", "p4"]].isna().any():
        return None, "no prediction"
    edge = float(p["p3"] + p["p4"] - p["p0"] - p["p1"])
    thr = s["min_prob_edge"]
    if abs(edge) < thr:
        return None, f"edge {edge:+.3f} below {thr}"
    side = 1 if edge > 0 else -1
    for h in s.get("confirm", []):
        c = preds.get(h)
        if c is not None and np.sign(c["exp_ret"]) == -side:
            return None, f"{h} disagrees"
    if not np.isfinite(vix) or vix > cfg["risk"]["vix_max"]:
        return None, f"India VIX {vix} above {cfg['risk']['vix_max']}"
    notional = cfg["instrument"]["lot_size"] * price
    exp_bps = side * float(p["exp_ret"]) * 1e4
    cost = cost_mult * s["cost_bps"] if "cost_bps" in s else cost_bps(cfg, notional, cost_mult)
    hurdle = s.get("hurdle_bps", hurdle_bps(cfg, spec))   # per-style overrides, e.g. option round trips
    if exp_bps - cost < hurdle:
        return None, f"expected {exp_bps:.1f} bps - cost {cost:.1f} < hurdle {hurdle:.1f}"
    sigma_h = float(p["ret_sd"]) if "sigma_h" not in p else float(p["sigma_h"])
    return Signal(ts=ts, style=style, horizon=s["primary"], side=side, edge=edge, exp_ret_bps=exp_bps,
                  ret_sd_bps=float(p["ret_sd"]) * 1e4, cost_bps=cost, hurdle_bps=hurdle,
                  strength=float(np.clip((abs(edge) - thr) / (1 - thr), 0, 1)), sigma_h=sigma_h,
                  probs=[float(p[f"p{k}"]) for k in range(5)], theme=theme), "signal"


def brackets(cfg: dict, sig: Signal, entry: float) -> tuple[float, float]:
    s = cfg["styles"][sig.style]
    stop = entry * (1 - sig.side * s["stop_sigma"] * sig.sigma_h)
    target = entry * (1 + sig.side * s["target_sigma"] * sig.sigma_h)
    return stop, target


class RiskBook:
    """Equity (capital + realised P&L), open risk, the daily loss stop and the
    drawdown halt. A trade's P&L is realised only once its exit time has passed.

    With `enforce_halt=False` (research backtests) the halt is only recorded in
    `halts` (ts, drawdown %) each time the drawdown crosses the limit, and trading
    goes on, so the signal is measured across the whole history. Live always
    enforces it."""

    def __init__(self, cfg: dict, enforce_halt: bool = True):
        self.cfg = cfg
        self.enforce_halt = enforce_halt
        self.halts: list[tuple[pd.Timestamp, float]] = []
        self._breached = False
        self.capital = float(cfg["capital_inr"])
        self.open: list[tuple[pd.Timestamp, float, float]] = []    # (exit_ts, net pnl, risk)
        self.realised: dict = {}
        self.equity = self.peak = self.capital
        self.halted = False

    def roll(self, ts: pd.Timestamp) -> None:
        for exit_ts, pnl, _ in sorted(o for o in self.open if o[0] <= ts):
            day = pd.Timestamp(exit_ts).tz_convert("Asia/Kolkata").date()
            self.realised[day] = self.realised.get(day, 0.0) + pnl
            self.equity += pnl
            self.peak = max(self.peak, self.equity)
            breached = self.drawdown_pct() >= self.cfg["risk"]["max_drawdown_pct"]
            if breached and not self._breached:
                self.halts.append((pd.Timestamp(exit_ts), round(self.drawdown_pct(), 2)))
            self._breached = breached
            if breached and self.enforce_halt:
                self.halted = True
        self.open = [o for o in self.open if o[0] > ts]

    def drawdown_pct(self) -> float:
        return (self.peak - self.equity) / self.peak * 100

    def open_risk(self) -> float:
        return sum(o[2] for o in self.open)

    def allow(self, ts: pd.Timestamp) -> tuple[bool, str]:
        r = self.cfg["risk"]
        self.roll(ts)
        if self.halted:
            return False, "drawdown halt"
        if self.equity <= 0:
            return False, "no equity"
        day = pd.Timestamp(ts).tz_convert("Asia/Kolkata").date()
        if self.realised.get(day, 0.0) <= -self.equity * r["daily_loss_pct"] / 100:
            return False, "daily loss stop"
        if len(self.open) >= r["max_positions"]:
            return False, "max positions"
        return True, "ok"

    def add(self, exit_ts: pd.Timestamp, pnl: float, risk: float) -> None:
        self.open.append((exit_ts, pnl, risk))
