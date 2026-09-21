from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any


class AsyncOptimizer:
    @staticmethod
    async def run_parallel(tasks: list[Awaitable[Any]], timeout: float = 5.0) -> list[Any]:
        try:
            result = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=timeout)
            return list(result)
        except asyncio.TimeoutError:
            return [TimeoutError(f"parallel task batch exceeded {timeout}s")]

    @staticmethod
    async def run_with_deadline(task: Awaitable[Any], timeout: float, default: Any = None) -> Any:
        try:
            return await asyncio.wait_for(task, timeout=timeout)
        except Exception:
            return default

    @staticmethod
    async def debounce_events(
        source: Any,
        handler: Callable[[dict[str, Any]], Awaitable[None]],
        min_interval_ms: int = 1,
    ) -> None:
        last_by_type: dict[str, int] = {}
        async for event in source:
            event_type = str(event.get("type", "UNKNOWN"))
            now = time.monotonic_ns()
            last = last_by_type.get(event_type, 0)
            if now - last < min_interval_ms * 1_000_000:
                continue
            last_by_type[event_type] = now
            try:
                await handler(event)
            except Exception:
                continue

    @staticmethod
    async def stream_events(api: Any, handlers: dict[str, Callable[[dict[str, Any]], Awaitable[None]]]) -> None:
        async for event in api.stream_events():
            handler = handlers.get(str(event.get("type", "")))
            if handler is None:
                continue
            try:
                await handler(event)
            except Exception:
                continue
