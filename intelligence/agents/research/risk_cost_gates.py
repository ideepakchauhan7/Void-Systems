"""MFT-168 option A: daily risk limits and a 10 bps-per-side cost stress.

Approved 2026-09-27 (MFT-168), implemented 2026-09-30 (MFT-170). A document is
under the new contract when it carries either block (the emitter produced it)
or is dated on or after ADOPTION_DATE, the first day every emitter carries
them; silence then fails. Older documents keep their rule, except the
absolute-book drawdown, which their recorded fields already measure.
"""
from __future__ import annotations

import math
import re
from datetime import date
from pathlib import Path

from agents.research.alpha_statistics import deflated_sharpe_ratio

ADOPTION_DATE = date(2026, 10, 1)
STRESS_BPS = 10.0
# MFT-234 item 2 (approved 2026-10-06): the emitter calls any book that is not
# plain equity delivery "intraday", so an ETF delivery book drew the intraday
# day-loss limit (Rs 15,000 on Rs 5M, -0.3%). The cost class decides the product.
DELIVERY_CLASSES = {"equity_delivery", "equity_etf_delivery"}


def _number(value):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def new_risk_cost_document(evidence) -> bool:
    if evidence.risk is not None or evidence.cost_sensitivity is not None:
        return True
    stamp = str(evidence.generated_at or "")[:10]
    if not stamp:
        match = re.search(r"(20\d{6})", Path(evidence.source).name)
        stamp = f"{match[1][:4]}-{match[1][4:6]}-{match[1][6:]}" if match else ""
    try:
        return date.fromisoformat(stamp) >= ADOPTION_DATE
    except ValueError:
        return False  # undated and silent: written before either block existed


def stressed_deflated_probability(evidence, deflated: dict) -> float | None:
    """Shift the mean; retain the family benchmark and the measured moments."""
    series, cost = evidence.deflation_series, evidence.cost_sensitivity
    if not isinstance(series, dict) or not isinstance(cost, dict):
        return None
    spread = _number(series.get("std_per_observation"))
    base = _number(cost.get("slippage_bps_per_side"))
    turnover = _number(cost.get("fill_turnover_per_observation"))
    benchmark = _number(deflated.get("benchmark_sharpe_from_selection_bias"))
    if (None in (spread, base, turnover, benchmark) or spread <= 0
            or base < 0 or turnover < 0 or deflated.get("lineage_error")):
        return None
    # A run already priced above the stress must never get a cost rebate.
    shift = max(0.0, STRESS_BPS - base) * turnover / 10000.0 / spread
    return deflated_sharpe_ratio(series["sharpe"] - shift, benchmark,
                                series["n"], series["skewness"], series["kurtosis"])


def evaluate_risk_cost_gates(evidence, deflated: dict) -> list:
    from agents.research.alpha_candidate_ranker import (Gate, MIN_DEFLATED_PROBABILITY, margin_fraction,
                                                       required_net_edge_bps)

    gates = []
    new = new_risk_cost_document(evidence)
    basis = str((evidence.deflation_series or {}).get("basis", ""))
    relative = "selection excess" in basis.lower()
    risk = evidence.risk
    if new:
        valid = isinstance(risk, dict)
        capital = _number(risk.get("capital_inr")) if valid else None
        product = risk.get("product") if valid else None
        valid = (valid and capital is not None and capital > 0 and product in {"delivery", "intraday"}
                 and bool(basis) and risk.get("series_basis") == basis
                 and risk.get("book_class") == ("relative" if relative else "absolute")
                 and evidence.gross_notional is not None
                 and math.isclose(capital, evidence.gross_notional, rel_tol=1e-9))
        if not valid:
            gates.append(Gate("drawdown", False, "missing or inconsistent risk series, product, book class or capital"))
        elif relative:
            worst = _number(risk.get("worst_trailing_252_frac"))
            ok = worst is not None and worst > -.125
            gates.append(Gate("drawdown", ok, f"worst trailing-252-session selection excess {worst}; required > -0.125"))
        else:
            drawdown, worst = _number(risk.get("max_drawdown_frac")), _number(risk.get("worst_session_frac"))
            classes = (evidence.cost_sensitivity or {}).get("instrument_class")
            if isinstance(classes, list) and classes and set(classes) <= DELIVERY_CLASSES:
                product = "delivery"
            limit = .07 if product == "delivery" else 15000.0 / capital
            ok = (drawdown is not None and 0 <= drawdown < .25 and worst is not None and worst > -limit)
            gates.append(Gate("drawdown", ok, f"absolute drawdown {drawdown}, required < 0.25; worst session {worst}, required > {-limit}"))
    elif not relative and evidence.gross_notional is not None and evidence.gross_notional > 0:
        drawdown = _number(evidence.max_drawdown)
        fraction = drawdown / evidence.gross_notional if drawdown is not None else None
        gates.append(Gate("drawdown", fraction is not None and 0 <= fraction < .25,
                          f"retroactive absolute-book drawdown {fraction}; required < 0.25; worst session not scored before adoption"))

    if not new:
        return gates
    cost = evidence.cost_sensitivity
    base = _number(cost.get("slippage_bps_per_side")) if isinstance(cost, dict) else None
    fills = _number(cost.get("fill_per_entry_notional")) if isinstance(cost, dict) else None
    turnover = _number(cost.get("fill_turnover_per_observation")) if isinstance(cost, dict) else None
    probability = stressed_deflated_probability(evidence, deflated)
    if (None in (base, fills, turnover, probability) or base < 0 or fills <= 0 or turnover <= 0
            or _number(evidence.net_edge_bps) is None):
        gates.append(Gate("cost_stress", False, "missing or invalid exact fill ratios, slippage or deflation-series standard deviation"))
        return gates
    stressed_edge = evidence.net_edge_bps - max(0.0, STRESS_BPS - base) * fills
    hurdle, _ = required_net_edge_bps(evidence.holding_period_minutes, margin_fraction(evidence))
    required = float(deflated.get("required_probability", MIN_DEFLATED_PROBABILITY))
    base_probability = float(deflated.get("deflated_probability", 0.0))
    no_flip = base_probability < required or probability >= required
    gates.append(Gate("cost_stress", stressed_edge > hurdle and no_flip,
                      f"at 10 bps/side edge {stressed_edge:.6f} > {hurdle:.6f}; deflated P {probability:.6f}; no full-gate flip={no_flip}; pilot floor evaluated at stress"))
    return gates
