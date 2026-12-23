"""In-process rate limiting (doc 09 §11, 14 §1).

Two bucket shapes:

- `check_bucket` — token bucket (constant refill, bounded burst) for
  source ingest: default 100 events/s sustained, burst 500 (04 §4).
- `check_window` — sliding window for per-minute user limits: 300/min
  default, 30/min on case-open and manual events.

Single-process implementation; multi-replica deployments swap the store
for a Redis token bucket behind this interface (ADR-011).
"""

import time
from collections import deque

from fastapi import Depends, Request

from bagflow.modules.identity.auth import Principal, get_current_user
from bagflow.shared.errors import ApiError


class RateLimiter:
    def __init__(self) -> None:
        self._windows: dict[str, deque[float]] = {}
        self._buckets: dict[str, tuple[float, float]] = {}  # tokens, updated_at
        self._last_sweep = time.monotonic()

    def check_window(
        self, key: str, *, limit: int, window_s: float, cost: int = 1
    ) -> None:
        now = time.monotonic()
        q = self._windows.setdefault(key, deque())
        while q and q[0] <= now - window_s:
            q.popleft()
        if len(q) + cost > limit:
            retry = (q[0] + window_s - now) if q else window_s
            raise _limited(max(1.0, retry))
        q.extend([now] * cost)
        self._sweep(now)

    def check_bucket(
        self, key: str, *, rate_per_s: float, burst: int, cost: float = 1.0
    ) -> None:
        now = time.monotonic()
        tokens, updated = self._buckets.get(key, (float(burst), now))
        tokens = min(float(burst), tokens + (now - updated) * rate_per_s)
        if cost > tokens:
            retry = (cost - tokens) / rate_per_s if rate_per_s > 0 else 60.0
            self._buckets[key] = (tokens, now)
            raise _limited(max(1.0, retry))
        self._buckets[key] = (tokens - cost, now)
        self._sweep(now)

    def _sweep(self, now: float) -> None:
        if now - self._last_sweep < 60:
            return
        for k in [k for k, v in self._windows.items() if not v]:
            del self._windows[k]
        for k in [k for k, (t, ts) in self._buckets.items() if now - ts > 600]:
            del self._buckets[k]
        self._last_sweep = now

    def reset(self) -> None:
        self._windows.clear()
        self._buckets.clear()


def _limited(retry_after: float) -> ApiError:
    return ApiError(
        429,
        "RATE_LIMITED",
        "Rate limit exceeded — retry later.",
        {"retry_after_seconds": round(retry_after)},
    )


_limiter = RateLimiter()


def get_rate_limiter() -> RateLimiter:
    return _limiter


def user_rate_limit(*, per_minute: int | None = None):
    """Dependency factory: sliding-window limit keyed on the caller's
    user id. `per_minute` defaults to the strict bucket in settings and
    is resolved per-request so tests/env can retune without re-import."""

    async def _dep(
        request: Request, principal: Principal = Depends(get_current_user)
    ) -> None:
        from bagflow.shared.config import get_settings

        limit = per_minute or get_settings().rate_limit_strict_per_minute
        get_rate_limiter().check_window(
            f"user:{principal.id}", limit=limit, window_s=60.0
        )

    return _dep
