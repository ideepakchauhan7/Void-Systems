from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore


class OrderManagementAgent(AgentBase):
    TOUCHES_CONTROL_PLANE = True  # MFT-104: run_once() can call self.api.cancel_order()

    def __init__(self) -> None:
        super().__init__("order_management_agent", 30, market_hours_only=True)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        orders = await self.api.get_orders()
        now_ns = time.time_ns()
        stuck = []
        duplicates = []
        seen = set()
        for order in orders:
            order_id = order.get("id", order.get("client_order_id", ""))
            symbol = order.get("symbol", "")
            side = order.get("side", "")
            price = round(float(order.get("price", 0) or 0), 2)
            age = self._age_seconds(order, now_ns)
            if age > 60 and str(order.get("type", "")).upper() == "LIMIT":
                stuck.append({"id": order_id, "symbol": symbol, "age_seconds": age})
            if age > 120 and order_id:
                await self.api.cancel_order(order_id, "stuck_limit_order")
            key = (symbol, side, price)
            if key in seen:
                duplicates.append({"symbol": symbol, "side": side, "price": price})
            seen.add(key)
        if stuck:
            await self.alert(f"Stuck limit orders: {stuck[:3]}", "WARNING")
        if duplicates:
            await self.alert(f"Duplicate orders detected: {duplicates[:3]}", "WARNING")
        stats = {"orders_open": len(orders), "stuck": len(stuck), "duplicates": len(duplicates)}
        self.store.insert_metric(self.name, "order_management", len(orders), stats)
        self.log("INFO", "order_management", **stats)

    @staticmethod
    def _age_seconds(order: dict, now_ns: int) -> float:
        ts = float(order.get("created_at_ns", order.get("timestamp_ns", now_ns)) or now_ns)
        if ts < 10_000_000_000:
            return max(0.0, time.time() - ts)
        return max(0.0, (now_ns - ts) / 1_000_000_000.0)


if __name__ == "__main__":
    run_agent_cli(OrderManagementAgent())

