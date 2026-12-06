import asyncio

from redis.asyncio import Redis

from app.core.config import get_settings


async def main() -> None:
    client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    await client.set("tes", "halo", ex=10)
    print("get:", await client.get("tes"))
    print("ttl:", await client.ttl("tes"))
    await client.aclose()


asyncio.run(main())
