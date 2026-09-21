from __future__ import annotations

import os
from pathlib import Path
from typing import Awaitable, Callable


class TelegramBot:
    PREFIX = {
        "CRITICAL": "CRITICAL",
        "WARNING": "WARNING",
        "WARN": "WARNING",
        "INFO": "INFO",
        "DEBUG": "DEBUG",
    }

    def __init__(self) -> None:
        self.bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
        self.commands: dict[str, Callable[..., Awaitable[None] | None]] = {}

    async def send(self, message: str, level: str = "INFO") -> bool:
        level_name = self.PREFIX.get(level.upper(), level.upper())
        text = f"[{level_name}] {message}"
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        if not self.bot_token or not self.chat_id:
            return False
        try:
            try:
                from telegram import Bot
                bot = Bot(self.bot_token)
                await bot.send_message(chat_id=self.chat_id, text=text[:4096])
                return True
            except ImportError:
                import httpx
                url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
                async with httpx.AsyncClient(timeout=10.0) as client:
                    response = await client.post(url, data={"chat_id": self.chat_id, "text": text[:4096]})
                    return response.status_code < 400
        except Exception:
            return False

    async def send_report(self, filepath: str, caption: str) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        if not self.bot_token or not self.chat_id:
            return False
        path = Path(filepath)
        if not path.exists():
            return False
        try:
            try:
                from telegram import Bot
                bot = Bot(self.bot_token)
                with path.open("rb") as f:
                    await bot.send_document(chat_id=self.chat_id, document=f, caption=caption[:1024])
                return True
            except ImportError:
                import httpx
                url = f"https://api.telegram.org/bot{self.bot_token}/sendDocument"
                async with httpx.AsyncClient(timeout=30.0) as client:
                    with path.open("rb") as f:
                        response = await client.post(
                            url,
                            data={"chat_id": self.chat_id, "caption": caption[:1024]},
                            files={"document": (path.name, f.read())},
                        )
                return response.status_code < 400
        except Exception:
            return False

    def register_command(self, command: str, handler: Callable[..., Awaitable[None] | None]) -> None:
        self.commands[command.lstrip("/")] = handler
