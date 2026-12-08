import asyncio
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

WINDOW_SECONDS = 3600


class InMemoryRateLimiter:
    """Sliding-window per-IP rate limiter with bounded bucket cleanup."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - WINDOW_SECONDS

        async with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(WINDOW_SECONDS - (ts - bucket[0])))
                return False, retry_after

            bucket.append(ts)
            return True, 0

    async def reset(self) -> None:
        async with self._lock:
            self._buckets.clear()


rate_limiter = InMemoryRateLimiter()


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _bucket_policy(request: Request) -> tuple[str, int] | None:
    path = request.url.path
    method = request.method.upper()

    if method == "POST" and path == "/api/projects":
        return ("ingest", settings.rate_limit_ingest_per_hour)
    if method == "POST" and path.startswith("/api/sessions"):
        return ("viva", settings.rate_limit_viva_per_hour)
    if path.startswith("/api/github/"):
        return ("github", settings.rate_limit_viva_per_hour)
    return None


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Protect costly repo-ingestion, LLM, and STT endpoints from abuse."""

    async def dispatch(self, request: Request, call_next):
        if not settings.rate_limit_enabled:
            return await call_next(request)

        policy = _bucket_policy(request)
        if policy is None:
            return await call_next(request)

        bucket_name, limit = policy
        key = f"{bucket_name}:{_client_ip(request)}"
        allowed, retry_after = await rate_limiter.check(key, limit=limit)
        if not allowed:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                content={
                    "detail": (
                        f"Rate limit exceeded for {bucket_name} ({limit}/hour). "
                        f"Try again in {retry_after}s."
                    )
                },
            )

        return await call_next(request)
