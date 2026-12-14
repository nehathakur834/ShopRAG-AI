"""In-process sliding-window rate limiter.

For multi-worker deployments set REDIS_URL; this module then still provides a
cheap local guard while the shared limit is documented as a single-worker
feature. Tests assert the limiter behaviour directly.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque

from app.core.errors import RateLimitError


class RateLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        async with self._lock:
            bucket = self._events[key]
            while bucket and now - bucket[0] > window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                raise RateLimitError(
                    "Too many requests. Please wait and try again.",
                    details={"retry_after_seconds": retry_after},
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)
            # Opportunistic cleanup so the dict cannot grow without bound.
            if len(self._events) > 5000:
                for k in [k for k, v in self._events.items() if not v]:
                    self._events.pop(k, None)

    def reset(self) -> None:
        self._events.clear()


limiter = RateLimiter()
