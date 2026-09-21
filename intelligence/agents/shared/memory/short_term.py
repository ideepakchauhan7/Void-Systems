from __future__ import annotations

from collections import deque
from typing import Deque


class ShortTermMemory:
    def __init__(self, agent_name: str, max_exchanges: int = 5) -> None:
        self.agent_name = agent_name
        self.max_exchanges = max(1, int(max_exchanges))
        self.buffer: Deque[dict[str, str]] = deque(maxlen=self.max_exchanges * 2)

    def add(self, role: str, content: str) -> None:
        normalized_role = role if role in {"user", "assistant", "system"} else "user"
        self.buffer.append({"role": normalized_role, "content": str(content)})

    def get_messages(self) -> list[dict[str, str]]:
        return list(self.buffer)

    def clear(self) -> None:
        self.buffer.clear()
