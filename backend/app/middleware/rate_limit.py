"""Request rate limiting.

Two fixed-window limiters are used: a strict one for authentication endpoints
(brute-force protection) and a general one for the rest of the API. The counter
store is in-process memory by default. When ``RATE_LIMIT_REDIS_URL`` is set,
counters are kept in Redis so that several API workers share the same limits.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings

logger = logging.getLogger("procuremind.ratelimit")

_AUTH_PATHS = ("/auth/login", "/auth/register")

_SKIP_PREFIXES = ("/docs", "/redoc", "/openapi.json", "/api/v1/health")


@dataclass(frozen=True)
class Limit:
    requests: int
    window_seconds: int


class _MemoryStore:
    """Fixed-window counters guarded by a lock. Suitable for one process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, tuple[float, int]] = {}
        self._last_cleanup = time.monotonic()

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        now = time.monotonic()
        with self._lock:
            reset_at, count = self._counters.get(key, (0.0, 0))
            if now >= reset_at:
                reset_at = now + window_seconds
                count = 0
            count += 1
            self._counters[key] = (reset_at, count)
            self._maybe_cleanup(now)
            return count, max(0, int(reset_at - now) + 1)

    def _maybe_cleanup(self, now: float) -> None:
        if now - self._last_cleanup < 60:
            return
        self._last_cleanup = now
        expired = [key for key, (reset_at, _) in self._counters.items() if reset_at <= now]
        for key in expired:
            self._counters.pop(key, None)


class _RedisStore:
    """Fixed-window counters stored in Redis (shared across workers)."""

    def __init__(self, url: str) -> None:
        import redis  # imported lazily so Redis stays optional

        self._client = redis.Redis.from_url(url, socket_timeout=1.0, socket_connect_timeout=1.0)

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        pipe = self._client.pipeline()
        pipe.incr(key)
        pipe.ttl(key)
        count, ttl = pipe.execute()
        if int(ttl) < 0:
            self._client.expire(key, window_seconds)
            ttl = window_seconds
        return int(count), int(ttl)


def _build_store():
    settings = get_settings()
    if settings.rate_limit_redis_url:
        try:
            return _RedisStore(settings.rate_limit_redis_url)
        except Exception:  # missing package or bad URL: degrade, do not fail requests
            logger.warning(
                "rate_limit.redis_unavailable",
                extra={"event": "rate_limit.redis_unavailable"},
            )
    return _MemoryStore()


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        *,
        enabled: bool | None = None,
        general: Limit | None = None,
        auth: Limit | None = None,
        store=None,
    ) -> None:
        super().__init__(app)
        settings = get_settings()
        self.enabled = settings.rate_limit_enabled if enabled is None else enabled
        self.general = general or Limit(
            requests=settings.rate_limit_requests,
            window_seconds=settings.rate_limit_window_seconds,
        )
        self.auth = auth or Limit(
            requests=settings.rate_limit_auth_requests,
            window_seconds=settings.rate_limit_auth_window_seconds,
        )
        self._store = (store or _build_store()) if self.enabled else None

    def _limit_for(self, path: str) -> Limit:
        return self.auth if path.endswith(_AUTH_PATHS) else self.general

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not self.enabled or request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        if path.startswith(_SKIP_PREFIXES):
            return await call_next(request)

        limit = self._limit_for(path)
        bucket = "auth" if limit is self.auth else "general"
        client_ip = request.client.host if request.client else "unknown"
        key = f"procuremind:ratelimit:{bucket}:{client_ip}"
        try:
            count, reset_seconds = self._store.hit(key, limit.window_seconds)
        except Exception:  # never fail a request because the limiter is down
            logger.warning("rate_limit.store_error", extra={"event": "rate_limit.store_error"})
            return await call_next(request)

        remaining = max(0, limit.requests - count)
        headers = {
            "X-RateLimit-Limit": str(limit.requests),
            "X-RateLimit-Remaining": str(remaining),
            "X-RateLimit-Reset": str(reset_seconds),
        }
        if count > limit.requests:
            headers["Retry-After"] = str(reset_seconds)
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": "Too many requests. Wait and try again.",
                    }
                },
                headers=headers,
            )
        response = await call_next(request)
        for name, value in headers.items():
            response.headers[name] = value
        return response
