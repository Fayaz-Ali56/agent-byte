"""Agent Byte's goldfish pad - Level 2: short-term memory.

A simple conversation buffer: the last N messages are re-sent with
every LLM call. Level 2's design challenge: find the smallest N that
passes the Goldfish Test and state what you trade away.
"""
from __future__ import annotations

from collections import deque


class ConversationBuffer:
    """Short-term memory holding the most recent N messages."""

    def __init__(self, max_messages: int = 8):
        self.max_messages = max_messages
        self._messages: deque[dict] = deque(maxlen=max_messages)

    def add(self, role: str, content: str) -> None:
        self._messages.append({"role": role, "content": content})

    @property
    def messages(self) -> list[dict]:
        return list(self._messages)

    def __len__(self) -> int:
        return len(self._messages)

    def clear(self) -> None:
        self._messages.clear()
