import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.exceptions import TooManyRequestsError
from app.core.redis import get_redis

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after: int  # detik sampai jendela waktu berakhir


class RateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def hit(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        redis_key = f"ratelimit:{key}"
        async with self._redis.pipeline(transaction=True) as pipe:
            # SET ... NX EX: buat counter bersama TTL-nya dalam satu perintah.
            # Jadi counter tidak pernah ada tanpa masa berlaku (tidak mungkin "terkunci selamanya").
            pipe.set(redis_key, 0, ex=window_seconds, nx=True)
            pipe.incr(redis_key)
            pipe.ttl(redis_key)
            _, count, ttl = await pipe.execute()

        return RateLimitResult(
            allowed=count <= limit,
            remaining=max(limit - count, 0),
            retry_after=ttl if ttl > 0 else window_seconds,
        )


def rate_limit(
    name: str, limit: int, window_seconds: int = 60
) -> Callable[..., Awaitable[None]]:
    """Membuat dependency FastAPI: Depends(rate_limit("login", 10, 60))."""

    async def dependency(request: Request, redis: Annotated[Redis, Depends(get_redis)]) -> None:
        client_ip = request.client.host if request.client else "unknown"
        try:
            result = await RateLimiter(redis).hit(f"{name}:{client_ip}", limit, window_seconds)
        except RedisError:
            # Fail-open: rate limit hanya lapisan tambahan. Kalau Redis mati,
            # login tetap berjalan, dan kegagalannya dicatat di log.
            logger.exception("Rate limiter tidak bisa menghubungi Redis")
            return
        if not result.allowed:
            raise TooManyRequestsError(headers={"Retry-After": str(result.retry_after)})

    return dependency
