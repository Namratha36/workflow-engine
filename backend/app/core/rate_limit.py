import asyncio
import math
import time
from collections import defaultdict, deque
from typing import Protocol
from uuid import UUID


class RateLimiter(Protocol):
    """Interface for per-tenant rate limiting (swappable for Redis/Postgres)."""

    async def check(self, tenant_id: UUID, limit_per_min: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        ...


class InMemorySlidingWindowRateLimiter:
    """Asyncio-safe in-memory sliding window rate limiter (single-process only)."""

    def __init__(self, window_sec: float = 60.0) -> None:
        self._window_sec = window_sec
        self._hits: dict[UUID, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, tenant_id: UUID, limit_per_min: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self._window_sec
        async with self._lock:
            q = self._hits[tenant_id]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit_per_min:
                retry_after = max(1, math.ceil(q[0] + self._window_sec - now))
                return False, retry_after
            q.append(now)
            return True, 0

    async def reset(self) -> None:
        async with self._lock:
            self._hits.clear()


rate_limiter = InMemorySlidingWindowRateLimiter()
