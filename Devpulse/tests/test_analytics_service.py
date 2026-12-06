from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models import Incident, Monitor, MonitorCheck, User
from app.repositories.analytics import BucketStats
from app.schemas.analytics import AnalyticsPeriod
from app.services.analytics import AnalyticsService, fill_buckets, uptime_percentage

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


# ------------------------------------------------------------------ fungsi murni


@pytest.mark.parametrize(
    ("successful", "total", "expected"),
    [(0, 0, None), (4, 4, 100.0), (0, 5, 0.0), (3, 4, 75.0), (1, 3, 33.333), (2, 3, 66.667)],
)
def test_uptime_percentage(successful: int, total: int, expected: float | None) -> None:
    assert uptime_percentage(successful, total) == expected


def test_fill_buckets_adds_empty_buckets_and_rounds() -> None:
    start = NOW - timedelta(hours=4)
    rows = [BucketStats(start + timedelta(hours=1), total=3, successful=2, avg_ms=123.456)]

    points = fill_buckets(rows, start, 3600, 4)

    assert [p.bucket_start for p in points] == [start + timedelta(hours=i) for i in range(4)]
    assert [p.total_checks for p in points] == [0, 3, 0, 0]
    assert points[1].uptime_percentage == 66.667
    assert points[1].avg_response_time_ms == 123.46
    assert points[0].uptime_percentage is None
    assert points[0].avg_response_time_ms is None


@pytest.mark.parametrize(
    ("period", "points", "bucket_seconds"),
    [
        (AnalyticsPeriod.DAY, 24, 3600),
        (AnalyticsPeriod.WEEK, 28, 21600),
        (AnalyticsPeriod.MONTH, 30, 86400),
    ],
)
def test_every_period_divides_evenly_into_buckets(
    period: AnalyticsPeriod, points: int, bucket_seconds: int
) -> None:
    assert period.bucket_seconds == bucket_seconds
    assert period.duration.total_seconds() / bucket_seconds == points


# ----------------------------------------------------------------- dengan database


async def _user(session: AsyncSession, email: str = "a@example.com") -> User:
    user = User(email=email, hashed_password="x", full_name="T")
    session.add(user)
    await session.flush()
    return user


async def _monitor(session: AsyncSession, user: User) -> int:
    monitor = Monitor(user_id=user.id, name="API", url="https://example.com")
    session.add(monitor)
    await session.flush()
    return monitor.id


async def _check(
    session: AsyncSession, monitor_id: int, ago: timedelta, ok: bool, ms: float | None
) -> None:
    session.add(
        MonitorCheck(
            monitor_id=monitor_id,
            checked_at=NOW - ago,
            status_code=200 if ok else None,
            response_time_ms=ms,
            is_success=ok,
        )
    )
    await session.flush()


async def test_summary_combines_checks_and_incidents(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    monitor_id = await _monitor(db_session, user)
    for minutes, ms in [(10, 100.0), (20, 200.0), (30, 300.0)]:
        await _check(db_session, monitor_id, timedelta(minutes=minutes), True, ms)
    await _check(db_session, monitor_id, timedelta(minutes=40), False, None)
    await _check(db_session, monitor_id, timedelta(days=3), True, 5.0)  # di luar 24h
    db_session.add(
        Incident(
            monitor_id=monitor_id,
            started_at=NOW - timedelta(minutes=45),
            resolved_at=NOW - timedelta(minutes=35),
            duration_seconds=600,
        )
    )
    await db_session.flush()

    result = await AnalyticsService(db_session).summary(
        user, monitor_id, AnalyticsPeriod.DAY, now=NOW
    )

    assert (result.total_checks, result.successful_checks, result.failed_checks) == (4, 3, 1)
    assert result.uptime_percentage == 75.0
    assert result.response_time.avg_ms == 200.0
    assert (result.response_time.min_ms, result.response_time.max_ms) == (100.0, 300.0)
    assert (result.response_time.p50_ms, result.response_time.p95_ms) == (200.0, 290.0)
    assert (result.incident_count, result.downtime_seconds) == (1, 600)
    assert result.window_end - result.window_start == timedelta(hours=24)


async def test_longer_period_includes_older_checks(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    monitor_id = await _monitor(db_session, user)
    await _check(db_session, monitor_id, timedelta(days=3), True, 5.0)
    service = AnalyticsService(db_session)

    day = await service.summary(user, monitor_id, AnalyticsPeriod.DAY, now=NOW)
    week = await service.summary(user, monitor_id, AnalyticsPeriod.WEEK, now=NOW)

    assert (day.total_checks, week.total_checks) == (0, 1)


async def test_summary_of_monitor_without_data(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    monitor_id = await _monitor(db_session, user)

    result = await AnalyticsService(db_session).summary(
        user, monitor_id, AnalyticsPeriod.DAY, now=NOW
    )

    assert result.total_checks == 0
    assert result.uptime_percentage is None
    assert result.response_time.avg_ms is None
    assert (result.incident_count, result.downtime_seconds) == (0, 0)


async def test_timeseries_places_checks_in_the_right_buckets(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    monitor_id = await _monitor(db_session, user)
    await _check(db_session, monitor_id, timedelta(minutes=30), True, 100.0)  # bucket terakhir
    await _check(db_session, monitor_id, timedelta(minutes=40), False, None)  # bucket terakhir
    await _check(db_session, monitor_id, timedelta(minutes=90), True, 50.0)  # bucket sebelumnya

    result = await AnalyticsService(db_session).timeseries(
        user, monitor_id, AnalyticsPeriod.DAY, now=NOW
    )

    assert result.bucket_seconds == 3600
    assert len(result.points) == 24
    last, before = result.points[-1], result.points[-2]
    assert (last.total_checks, last.successful_checks, last.uptime_percentage) == (2, 1, 50.0)
    assert last.avg_response_time_ms == 100.0
    assert (before.total_checks, before.uptime_percentage) == (1, 100.0)
    assert sum(p.total_checks for p in result.points) == 3
    assert result.points[0].bucket_start == NOW - timedelta(hours=24)


async def test_analytics_of_other_users_monitor_is_not_found(db_session: AsyncSession) -> None:
    owner = await _user(db_session)
    other = await _user(db_session, "other@example.com")
    monitor_id = await _monitor(db_session, owner)
    service = AnalyticsService(db_session)

    with pytest.raises(NotFoundError):
        await service.summary(other, monitor_id, AnalyticsPeriod.DAY)
    with pytest.raises(NotFoundError):
        await service.timeseries(other, monitor_id, AnalyticsPeriod.DAY)
    with pytest.raises(NotFoundError):
        await service.summary(owner, 999_999, AnalyticsPeriod.DAY)
