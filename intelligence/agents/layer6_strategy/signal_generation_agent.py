from __future__ import annotations

import math
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.utils import read_json, write_json


class SignalGenerationAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("signal_generation_agent", 60, market_hours_only=True)
        self.history: dict[str, deque[dict]] = defaultdict(lambda: deque(maxlen=512))

    async def run_once(self) -> None:
        health = await self.api.get_health()
        books = health.get("instruments", health.get("books", {}))
        if isinstance(books, list):
            iterable = [(b.get("symbol", b.get("instrument_key", "")), b) for b in books if isinstance(b, dict)]
        elif isinstance(books, dict):
            iterable = books.items()
        else:
            iterable = []
        signals = {}
        for symbol, data in iterable:
            if not isinstance(data, dict) or not symbol:
                continue
            price = float(data.get("ltp", data.get("mid", 0)) or 0)
            volume = float(data.get("volume", data.get("qty", 0)) or 0)
            bid_qty = float(data.get("bid_qty", 0) or 0)
            ask_qty = float(data.get("ask_qty", 0) or 0)
            if price <= 0:
                continue
            self.history[symbol].append({"price": price, "volume": volume, "ts_ns": time.time_ns()})
            prices = [x["price"] for x in self.history[symbol]]
            volumes = [max(0.0, x["volume"]) for x in self.history[symbol]]
            signals[symbol] = {
                "price": price,
                "vwap": self._vwap(prices, volumes),
                "ema9": self._ema(prices, 9),
                "ema21": self._ema(prices, 21),
                "rsi14": self._rsi(prices, 14),
                "order_flow_imbalance": 0.0,
                "bid_ask_skew": (bid_qty - ask_qty) / (bid_qty + ask_qty) if bid_qty + ask_qty > 0 else 0.0,
                "realized_volatility": self._vol(prices[-30:]),
            }
        nan_count = sum(1 for item in signals.values() for value in item.values() if isinstance(value, float) and not math.isfinite(value))
        write_json("void-systems/intelligence/agents/signals/signals.json", {"ts_ns": time.time_ns(), "signals": signals, "nan_count": nan_count})
        if nan_count:
            await self.alert(f"Signal quality warning: {nan_count} NaN/inf values", "WARNING")
        self.log("INFO", "signals_generated", instrument_count=len(signals), nan_count=nan_count)

    @staticmethod
    def _vwap(prices: list[float], volumes: list[float]) -> float:
        total = sum(volumes)
        return sum(p * v for p, v in zip(prices, volumes)) / total if total > 0 else (prices[-1] if prices else 0.0)

    @staticmethod
    def _ema(prices: list[float], period: int) -> float:
        if not prices:
            return 0.0
        alpha = 2.0 / (period + 1)
        ema = prices[0]
        for price in prices[1:]:
            ema += alpha * (price - ema)
        return ema

    @staticmethod
    def _rsi(prices: list[float], period: int) -> float:
        if len(prices) < 2:
            return 50.0
        deltas = [prices[i] - prices[i - 1] for i in range(1, len(prices))][-period:]
        gains = sum(max(0, d) for d in deltas) / max(1, len(deltas))
        losses = sum(max(0, -d) for d in deltas) / max(1, len(deltas))
        if losses == 0:
            return 100.0
        rs = gains / losses
        return 100 - 100 / (1 + rs)

    @staticmethod
    def _vol(prices: list[float]) -> float:
        if len(prices) < 2:
            return 0.0
        returns = [math.log(prices[i] / prices[i - 1]) for i in range(1, len(prices)) if prices[i - 1] > 0]
        if not returns:
            return 0.0
        mean = sum(returns) / len(returns)
        return (sum((r - mean) ** 2 for r in returns) / len(returns)) ** 0.5


if __name__ == "__main__":
    run_agent_cli(SignalGenerationAgent())

