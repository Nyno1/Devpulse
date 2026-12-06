import logging
from datetime import datetime
from math import ceil

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.exceptions import ServiceUnavailableError
from app.utils.time import utcnow

logger = logging.getLogger(__name__)


class TokenBlocklist:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    @staticmethod
    def key(jti: str) -> str:
        return f"blocklist:jti:{jti}"

    async def block(self, jti: str, expires_at: datetime) -> None:
        """Blokir token sampai waktu kedaluwarsanya, lalu Redis menghapusnya sendiri."""
        ttl = ceil((expires_at - utcnow()).total_seconds())
        if ttl <= 0:
            return  # token sudah kedaluwarsa, tidak perlu disimpan
        try:
            await self._redis.set(self.key(jti), "1", ex=ttl)
        except RedisError:
            logger.exception("Redis error saat memblokir token")
            raise ServiceUnavailableError() from None

    async def is_blocked(self, jti: str) -> bool:
        try:
            return bool(await self._redis.exists(self.key(jti)))
        except RedisError:
            logger.exception("Redis error saat mengecek blocklist")
            raise ServiceUnavailableError() from None
