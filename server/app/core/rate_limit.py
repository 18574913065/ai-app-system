import asyncio
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import HTTPException, Request


@dataclass(eq=False)
class RateLimiter:
    """Single-process fixed-window-independent sliding log rate limiter."""

    limit: int
    window_seconds: int = 60
    key_func: Callable[[Request], str] = lambda request: (
        request.client.host if request.client else "unknown"
    )
    _hits: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque))
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def __call__(self, request: Request) -> None:
        key = self.key_func(request)
        now = time.monotonic()
        async with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window_seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                raise HTTPException(
                    status_code=429,
                    detail="请求过于频繁，请稍后重试",
                    headers={"Retry-After": str(self.window_seconds)},
                )
            hits.append(now)


def user_key(request: Request) -> str:
    user_id = getattr(request.state, "user_id", None)
    if user_id is not None:
        return f"user:{user_id}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


login_rate_limiter = RateLimiter(limit=10)
ai_rate_limiter = RateLimiter(limit=20, key_func=user_key)
