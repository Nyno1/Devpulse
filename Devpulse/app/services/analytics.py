from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models import User
from app.repositories.analytics import AnalyticsRepository, BucketStats
from app.repositories.monitor import MonitorRepository
from app.schemas.analytics import (
    AnalyticsPeriod,
    MonitorAnalytics,
    MonitorTimeseries,
    ResponseTimeStats,
    TimeseriesPoint,
)
from app.services.monitor import NOT_FOUND
from app.utils.time import utcnow


def uptime_percentage(successful: int, total: int) -> float | None:
    """Persentase pengecekan sukses. None (bukan 0 atau 100) kalau belum ada data."""
    if total == 0:
        return None
    return round(successful / total * 100, 3)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def fill_buckets(
    rows: list[BucketStats], start: datetime, bucket_seconds: int, count: int
) -> list[TimeseriesPoint]:
    """Lengkapi bucket yang kosong supaya grafik tidak punya lubang (total_checks = 0)."""
    by_start = {row.bucket_start: row for row in rows}
    step = timedelta(seconds=bucket_seconds)
    points: list[TimeseriesPoint] = []
    for index in range(count):
        bucket_start = start + index * step
        row = by_start.get(bucket_start)
        if row is None:
            points.append(
                TimeseriesPoint(
                    bucket_start=bucket_start,
                    total_checks=0,
                    successful_checks=0,
                    uptime_percentage=None,
                    avg_response_time_ms=None,
                )
            )
        else:
            points.append(
                TimeseriesPoint(
                    bucket_start=bucket_start,
                    total_checks=row.total,
                    successful_checks=row.successful,
                    uptime_percentage=uptime_percentage(row.successful, row.total),
                    avg_response_time_ms=_round(row.avg_ms),
                )
            )
    return points


class AnalyticsService:
    def __init__(self, session: AsyncSession) -> None:
        self._monitors = MonitorRepository(session)
        self._analytics = AnalyticsRepository(session)

    async def summary(
        self,
        user: User,
        monitor_id: int,
        period: AnalyticsPeriod,
        *,
        now: datetime | None = None,
    ) -> MonitorAnalytics:
        await self._require_owned(user.id, monitor_id)
        end = now or utcnow()
        start = end - period.duration
        checks = await self._analytics.check_stats(monitor_id, start, end)
        incidents = await self._analytics.incident_stats(monitor_id, start, end)
        return MonitorAnalytics(
            monitor_id=monitor_id,
            period=period,
            window_start=start,
            window_end=end,
            total_checks=checks.total,
            successful_checks=checks.successful,
            failed_checks=checks.total - checks.successful,
            uptime_percentage=uptime_percentage(checks.successful, checks.total),
            response_time=ResponseTimeStats(
                avg_ms=_round(checks.avg_ms),
                min_ms=_round(checks.min_ms),
                max_ms=_round(checks.max_ms),
                p50_ms=_round(checks.p50_ms),
                p95_ms=_round(checks.p95_ms),
                p99_ms=_round(checks.p99_ms),
            ),
            incident_count=incidents.count,
            downtime_seconds=incidents.downtime_seconds,
        )

    async def timeseries(
        self,
        user: User,
        monitor_id: int,
        period: AnalyticsPeriod,
        *,
        now: datetime | None = None,
    ) -> MonitorTimeseries:
        await self._require_owned(user.id, monitor_id)
        end = now or utcnow()
        start = end - period.duration
        bucket_seconds = period.bucket_seconds
        rows = await self._analytics.bucketed_checks(monitor_id, start, end, bucket_seconds)
        count = int(period.duration.total_seconds()) // bucket_seconds
        return MonitorTimeseries(
            monitor_id=monitor_id,
            period=period,
            bucket_seconds=bucket_seconds,
            points=fill_buckets(rows, start, bucket_seconds, count),
        )

    async def _require_owned(self, user_id: int, monitor_id: int) -> None:
        if await self._monitors.get_for_user(monitor_id, user_id) is None:
            raise NotFoundError(NOT_FOUND)  # sama untuk "tidak ada" dan "bukan milikmu"
