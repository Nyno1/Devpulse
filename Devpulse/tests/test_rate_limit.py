import asyncio
from collections.abc import AsyncIterator

import pytest
from fakeredis import FakeAsyncRedis, FakeServer

from app.core.rate_limit import RateLimiter


@pytest.fixture
async def redis() -> AsyncIterator[FakeAsyncRedis]:
    client = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
def limiter(redis: FakeAsyncRedis) -> RateLimiter:
    return RateLimiter(redis)


async def test_allows_requests_up_to_the_limit(limiter: RateLimiter) -> None:
    for used in range(1, 4):
        result = await limiter.hit("k", limit=3, window_seconds=60)

        assert result.allowed is True
        assert result.remaining == 3 - used


async def test_blocks_after_limit_and_reports_retry_after(limiter: RateLimiter) -> None:
    for _ in range(3):
        await limiter.hit("k", limit=3, window_seconds=60)

    result = await limiter.hit("k", limit=3, window_seconds=60)

    assert result.allowed is False
    assert result.remaining == 0
    assert 0 < result.retry_after <= 60


async def test_keys_are_independent(limiter: RateLimiter) -> None:
    await limiter.hit("a", limit=1, window_seconds=60)

    assert (await limiter.hit("a", limit=1, window_seconds=60)).allowed is False
    assert (await limiter.hit("b", limit=1, window_seconds=60)).allowed is True


async def test_counter_always_has_an_expiry(limiter: RateLimiter, redis: FakeAsyncRedis) -> None:
    await limiter.hit("k", limit=3, window_seconds=60)

    assert 0 < await redis.ttl("ratelimit:k") <= 60


async def test_window_resets_after_expiry(limiter: RateLimiter) -> None:
    assert (await limiter.hit("k", limit=1, window_seconds=1)).allowed is True
    assert (await limiter.hit("k", limit=1, window_seconds=1)).allowed is False

    await asyncio.sleep(1.2)

    assert (await limiter.hit("k", limit=1, window_seconds=1)).allowed is True
