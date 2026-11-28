"""Small in-memory TTL cache with a size cap.

Good enough for a single-process server. Anything multi-instance would need Redis,
but on serverless each warm instance simply keeps its own cache.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Any

from joyory_mcp import config


class TTLCache:
    def __init__(self, ttl_seconds: int = 600, max_entries: int = 1000) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._store: OrderedDict[str, tuple[Any, float]] = OrderedDict()

    def get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        if time.monotonic() > expires_at:
            del self._store[key]
            return None
        self._store.move_to_end(key)  # mark as recently used
        return value

    def set(self, key: str, value: Any) -> None:
        self._store[key] = (value, time.monotonic() + self._ttl)
        self._store.move_to_end(key)
        while len(self._store) > self._max:
            self._store.popitem(last=False)  # evict least recently used

    def delete(self, key: str) -> None:
        self._store.pop(key, None)

    def clear(self) -> None:
        self._store.clear()

    def size(self) -> int:
        now = time.monotonic()
        return sum(1 for _, expires_at in self._store.values() if expires_at > now)


cache = TTLCache(ttl_seconds=config.CACHE_TTL_SECONDS)
"""Process-wide cache shared by all tools."""
