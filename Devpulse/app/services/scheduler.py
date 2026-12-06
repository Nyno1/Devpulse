from collections.abc import Callable
from datetime import datetime

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.monitor import MonitorRepository
from app.utils.time import utcnow

Enqueue = Callable[[int, int], None]


def queued_key(monitor_id: int) -> str:
    return f"scheduler:queued:{monitor_id}"


class CheckScheduler:
    def __init__(
        self,
        session: AsyncSession,
        redis: Redis,
        enqueue: Enqueue,
        *,
        batch_size: int = 500,
    ) -> None:
        self._monitors = MonitorRepository(session)
        self._redis = redis
        self._enqueue = enqueue
        self._batch_size = batch_size

    async def dispatch_due(self, now: datetime | None = None) -> list[int]:
        """Antrekan pengecekan untuk monitor yang jatuh tempo. Mengembalikan ID yang diantrekan."""
        due = await self._monitors.list_due(now or utcnow(), limit=self._batch_size)
        queued: list[int] = []
        for monitor in due:
            monitor_id, interval = monitor.id, monitor.check_interval_seconds
            key = queued_key(monitor_id)
            if not await self._redis.set(key, "1", nx=True, ex=interval):
                continue
            try:
                self._enqueue(monitor_id, interval)
            except Exception:
                await self._redis.delete(key)
                raise
            queued.append(monitor_id)
        return queued
