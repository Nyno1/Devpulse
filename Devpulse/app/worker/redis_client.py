from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis

from app.core.config import get_settings


@asynccontextmanager
async def worker_redis() -> AsyncIterator[Redis]:
    """Klien Redis per task. Klien singleton milik API terikat ke event loop-nya,
    sedangkan setiap task worker memakai asyncio.run() dengan loop baru."""
    client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()
