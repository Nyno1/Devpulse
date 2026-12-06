from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, Monitor, MonitorCheck, User
from app.repositories.analytics import AnalyticsRepository

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
START = NOW - timedelta(hours=24)


async def _monitor(session: AsyncSession) -> int:
    user = User(email="a@example.com", hashed_password="x", full_name="T")
    session.add(user)
    await session.flush()
    monitor = Monitor(user_id=user.id, name="API", url="https://example.com")
    session.add(monitor)
    await session.flush()
    return monitor.id


async def _check(
    session: AsyncSession, monitor_id: int, ago_minutes: int, ok: bool = True, ms: float | None = None
) -> None:
    session.add(
        MonitorCheck(
            monitor_id=monitor_id,
            checked_at=NOW - timedelta(minutes=ago_minutes),
            status_code=200 if ok else None,
            response_time_ms=ms,
            is_success=ok,
        )
    )
    await session.flush()


async def test_check_stats(db_session: AsyncSession) -> None:
    mid = await _monitor(db_session)
    for i, ms in enumerate([10, 20, 30, 40, 50]):
        await _check(db_session, mid, 10 + i, ms=ms)
    await _check(db_session, mid, 5, ok=False, ms=None)
    await _check(db_session, mid, 24 * 60 + 1)  # sebelum jendela

    s = await AnalyticsRepository(db_session).check_stats(mid, START, NOW)

    assert (s.total, s.successful) == (6, 5)
    assert (s.avg_ms, s.min_ms, s.max_ms, s.p50_ms) == (30.0, 10.0, 50.0, 30.0)
    assert round(s.p95_ms, 3) == 48.0
    assert round(s.p99_ms, 3) == 49.6


async def test_check_stats_for_monitor_without_checks(db_session: AsyncSession) -> None:
    mid = await _monitor(db_session)

    s = await AnalyticsRepository(db_session).check_stats(mid, START, NOW)

    assert (s.total, s.successful, s.avg_ms, s.p95_ms) == (0, 0, None, None)


async def test_window_is_half_open(db_session: AsyncSession) -> None:
    mid = await _monitor(db_session)
    await _check(db_session, mid, 24 * 60)  # tepat di START: masuk
    await _check(db_session, mid, 0)  # tepat di NOW: tidak masuk

    s = await AnalyticsRepository(db_session).check_stats(mid, START, NOW)

    assert s.total == 1


async def test_incident_stats_clips_to_window(db_session: AsyncSession) -> None:
    mid = await _monitor(db_session)
    db_session.add_all(
        [
            # seluruhnya di jendela: 600 detik
            Incident(
                monitor_id=mid,
                started_at=NOW - timedelta(hours=5),
                resolved_at=NOW - timedelta(hours=5) + timedelta(seconds=600),
                duration_seconds=600,
            ),
            # mulai sebelum jendela, selesai 1 jam setelah START: hanya 3600 detik yang dihitung
            Incident(
                monitor_id=mid,
                started_at=START - timedelta(hours=3),
                resolved_at=START + timedelta(hours=1),
                duration_seconds=4 * 3600,
            ),
            # sepenuhnya sebelum jendela: tidak dihitung
            Incident(
                monitor_id=mid,
                started_at=START - timedelta(hours=9),
                resolved_at=START - timedelta(hours=8),
                duration_seconds=3600,
            ),
            # masih terbuka sejak 30 menit lalu: dihitung sampai NOW = 1800 detik
            Incident(monitor_id=mid, started_at=NOW - timedelta(minutes=30)),
        ]
    )
    await db_session.flush()

    s = await AnalyticsRepository(db_session).incident_stats(mid, START, NOW)

    assert s.count == 3
    assert s.downtime_seconds == 600 + 3600 + 1800


async def test_incident_stats_without_incidents(db_session: AsyncSession) -> None:
    mid = await _monitor(db_session)

    s = await AnalyticsRepository(db_session).incident_stats(mid, START, NOW)

    assert (s.count, s.downtime_seconds) == (0, 0)


async def test_bucketed_checks_align_to_window_start(db_session: AsyncSession) -> None:
    mid = await _monitor(db_session)
    await _check(db_session, mid, 24 * 60 - 5, ms=10)  # bucket pertama
    await _check(db_session, mid, 24 * 60 - 10, ok=False)  # bucket pertama
    await _check(db_session, mid, 30, ms=100)  # bucket terakhir

    rows = await AnalyticsRepository(db_session).bucketed_checks(mid, START, NOW, 3600)

    assert [(r.bucket_start, r.total, r.successful, r.avg_ms) for r in rows] == [
        (START, 2, 1, 10.0),
        (NOW - timedelta(hours=1), 1, 1, 100.0),
    ]


async def test_other_monitors_are_excluded(db_session: AsyncSession) -> None:
    a = await _monitor(db_session)
    owner_id = (await db_session.get(Monitor, a)).user_id
    other = Monitor(user_id=owner_id, name="B", url="https://b.example.com")
    db_session.add(other)
    await db_session.flush()
    await _check(db_session, a, 10, ms=10)
    await _check(db_session, other.id, 10, ms=999)

    s = await AnalyticsRepository(db_session).check_stats(a, START, NOW)

    assert (s.total, s.max_ms) == (1, 10.0)
