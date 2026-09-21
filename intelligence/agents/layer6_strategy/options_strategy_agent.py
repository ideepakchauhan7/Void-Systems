from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.strategy_capability import is_constructible
from agents.shared.utils import read_json, write_json
from data.research.black_scholes import (
    call_delta,
    gamma,
    implied_vol_from_price,
    put_delta,
    theta_call,
    theta_put,
    vega,
)


# MFT-079: matches void-systems/intelligence/agents/trading/strategy_lifecycle_manager.py's
# DEFAULT_REGISTRY entry "options_theta" (also disabled there). No options
# strategy exists in strategy_factory.h -- this agent's output describes a
# risk exposure worth monitoring, not a strategy the engine can trade.
STRATEGY_NAME = "options_theta"

# MFT-109: the index underlyings this desk's own options research has ever
# covered (A11/A11b/A12's straddle studies, basis_arb_monitor_agent.py,
# config.yaml's own instrument lists) -- and, not coincidentally, exactly
# the four Upstox carries as INDEX-type rows in the instrument master
# (see _resolve_underlying_key()). A position on an underlying outside this
# set is real, but resolving ITS spot price would need a second join this
# repo's options research has never needed (symbol-to-ISIN, through
# void-systems/intelligence/agents/signals/signals.json's NSE_EQ-keyed equity prices, for a
# single-stock option) -- explicitly out of scope here, not silently
# guessed at. See _greeks()'s own "positions_skipped" accounting.
KNOWN_UNDERLYINGS = ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY")


class OptionsStrategyAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("options_strategy_agent", 300, market_hours_only=True)

    async def run_once(self) -> None:
        positions = await self.api.get_positions()
        health = await self.api.get_health()
        greeks = self._greeks(positions, health)
        hedges = []
        max_delta = float(read_json("config.yaml", {}).get("max_delta_limit", 500) or 500)
        if abs(greeks["net_delta"]) > max_delta:
            hedges.append({"instrument": "NSE_FO|NIFTY_FUT", "side": "SELL" if greeks["net_delta"] > 0 else "BUY", "delta": greeks["net_delta"]})
            await self.alert(f"Options delta hedge required net_delta={greeks['net_delta']:.2f}", "WARNING")
        constructible = is_constructible(STRATEGY_NAME)
        write_json(
            "void-systems/intelligence/agents/signals/hedge_orders.json",
            {"ts_ns": time.time_ns(), "orders": hedges, "strategy": STRATEGY_NAME, "strategy_constructible": constructible},
        )
        write_json(
            "void-systems/intelligence/agents/signals/rolls.json",
            {"ts_ns": time.time_ns(), "rolls": [], "strategy": STRATEGY_NAME, "strategy_constructible": constructible},
        )
        self.log("INFO", "options_strategy", **greeks, hedge_orders=len(hedges))

    def _greeks(self, positions: object, health: object) -> dict:
        """MFT-109: real Black-Scholes Greeks from actual open option
        positions, via void-systems/research/data/research/black_scholes.py (built for A11b's
        delta-hedged straddle study; extended alongside this fix with
        gamma/vega/theta/put_delta and a single-leg implied-vol solver,
        none of which existed before this -- A11b only ever needed a
        straddle's combined delta and price).

        Each position's own quoted mark price is used to back out an
        implied volatility (no external vol source exists on this desk),
        fed back into the same model for delta/gamma/vega/theta -- the same
        "quoted price -> implied vol -> Greek" pipeline A11b/
        intraday_straddle_study.py already established, for a single leg
        here instead of a straddle's combined price.

        A position this cannot compute a real Greek for is SKIPPED, never
        silently folded into the total as a zero: an underlying outside
        KNOWN_UNDERLYINGS, missing/expired reference-data metadata, no
        resolvable spot price, or a quote the model cannot reproduce at any
        volatility (implied_vol_from_price() returning None). Counted in
        `positions_skipped` rather than left invisible, so a partial
        net_delta is never mistaken for a complete one.
        """
        net = {
            "net_delta": 0.0,
            "net_gamma": 0.0,
            "net_vega": 0.0,
            "net_theta": 0.0,
            "positions_used": 0,
            "positions_skipped": 0,
        }
        if not isinstance(positions, dict) or not positions:
            return net

        instruments = read_json("void-systems/research/data/reference_data/instruments.json", {})
        rows = instruments.get("instruments", []) if isinstance(instruments, dict) else []
        by_key: dict[str, dict] = {}
        underlying_keys: dict[str, str] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            key = row.get("instrument_key")
            if not key:
                continue
            by_key[key] = row
            if row.get("type") == "INDEX" and row.get("symbol") in KNOWN_UNDERLYINGS:
                underlying_keys[row["symbol"]] = key

        health_instruments = health.get("instruments", {}) if isinstance(health, dict) else {}

        for instrument_key, pos in positions.items():
            if not isinstance(pos, dict):
                continue
            qty = self._as_float(pos.get("qty") if pos.get("qty") is not None else pos.get("quantity"))
            if qty == 0.0:
                continue
            meta = by_key.get(instrument_key)
            option_type = meta.get("type") if meta else None
            if option_type not in ("CE", "PE"):
                continue  # not an option position (equity/futures/unknown) -- nothing to hedge
            underlying = self._underlying_name(meta.get("symbol", ""))
            spot = self._spot_price(health_instruments, underlying_keys.get(underlying)) if underlying else 0.0
            years = self._years_to_expiry(meta.get("expiry"))
            strike = self._as_float(meta.get("strike"))
            mark = self._as_float(pos.get("mark_price") if pos.get("mark_price") is not None else pos.get("price"))
            if spot <= 0.0 or years is None or strike <= 0.0 or mark <= 0.0:
                net["positions_skipped"] += 1
                continue
            vol = implied_vol_from_price(option_type, mark, spot, strike, years)
            if vol is None:
                net["positions_skipped"] += 1
                continue
            if option_type == "CE":
                net["net_delta"] += qty * call_delta(spot, strike, years, vol)
                net["net_theta"] += qty * theta_call(spot, strike, years, vol)
            else:
                net["net_delta"] += qty * put_delta(spot, strike, years, vol)
                net["net_theta"] += qty * theta_put(spot, strike, years, vol)
            net["net_gamma"] += qty * gamma(spot, strike, years, vol)
            net["net_vega"] += qty * vega(spot, strike, years, vol)
            net["positions_used"] += 1
        return net

    @staticmethod
    def _underlying_name(symbol: str) -> str | None:
        """Upstox's own instrument-master convention for an option's symbol
        is "<UNDERLYING> <STRIKE> <CE|PE> <DD MON YY>" (space-separated,
        e.g. "MIDCPNIFTY 15225 PE 27 OCT 26") -- the first word is an EXACT
        underlying name, matched against KNOWN_UNDERLYINGS by equality, not
        a substring/prefix search. A substring search would be a real bug
        here: "BANKNIFTY" contains "NIFTY", so searching for "NIFTY" as a
        substring would wrongly match a BANKNIFTY position."""
        first_word = str(symbol).split(" ", 1)[0].upper() if symbol else ""
        return first_word if first_word in KNOWN_UNDERLYINGS else None

    @staticmethod
    def _spot_price(health_instruments: object, underlying_instrument_key: str | None) -> float:
        if not underlying_instrument_key or not isinstance(health_instruments, dict):
            return 0.0
        row = health_instruments.get(underlying_instrument_key)
        if not isinstance(row, dict):
            return 0.0
        price = row.get("ltp")
        if not price:
            price = row.get("last_price") or row.get("mid")
        return OptionsStrategyAgent._as_float(price)

    @staticmethod
    def _years_to_expiry(expiry: object) -> float | None:
        """Instrument-master expiry is epoch MILLISECONDS as a string
        (void-systems/intelligence/agents/layer3_data/reference_data_agent.py writes it that way from
        the raw Upstox feed) -- not a date string, and not seconds."""
        try:
            expiry_ms = float(expiry)
        except (TypeError, ValueError):
            return None
        if expiry_ms <= 0.0:
            return None
        seconds_left = expiry_ms / 1000.0 - time.time()
        return seconds_left / (365.0 * 86400.0) if seconds_left > 0.0 else None

    @staticmethod
    def _as_float(value: object) -> float:
        try:
            return float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return 0.0


if __name__ == "__main__":
    run_agent_cli(OptionsStrategyAgent())
