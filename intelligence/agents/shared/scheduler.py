from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable


class AgentScheduler:
    def __init__(self, timezone: str = "Asia/Kolkata") -> None:
        self.timezone = timezone
        try:
            from apscheduler.schedulers.asyncio import AsyncIOScheduler
            self.scheduler = AsyncIOScheduler(timezone=timezone)
        except Exception:
            self.scheduler = None
            self.jobs: list[tuple[int, Callable[[], Awaitable[None] | None]]] = []

    def every_seconds(self, seconds: int, func: Callable[[], Awaitable[None] | None]) -> None:
        if self.scheduler:
            self.scheduler.add_job(func, "interval", seconds=max(1, seconds), max_instances=1)
        else:
            self.jobs.append((max(1, seconds), func))

    async def start(self) -> None:
        if self.scheduler:
            self.scheduler.start()
            while True:
                await asyncio.sleep(3600)
        else:
            async def loop(seconds: int, func: Callable[[], Awaitable[None] | None]) -> None:
                while True:
                    result = func()
                    if asyncio.iscoroutine(result):
                        await result
                    await asyncio.sleep(seconds)
            await asyncio.gather(*(loop(seconds, func) for seconds, func in self.jobs))

