from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import User
from app.models.enums import MonitorStatus
from app.schemas.monitor import MonitorCreate
from app.services.monitor import MonitorService
from app.services.scheduler import CheckScheduler, queued_key
from app.utils.time import utcnow
from app.worker.celery_app import celery_app
from app.worker.tasks import _enqueue_check, run_dispatch, run_monitor_check


@pytest.fixture
async def redis() -> AsyncIterator[FakeAsyncRedis]:
    client = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    yield client
    await client.aclose()


class Recorder:
    """Pengganti enqueue: merekam (monitor_id, interval) tanpa menyentuh broker."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []
        self.fail = False

    def __call__(self, monitor_id: int, interval: int) -> None:
        if self.fail:
            raise RuntimeError("broker down")
        self.calls.append((monitor_id, interval))


async def _user(session: AsyncSession, email: str = "akram@example.com") -> User:
    user = User(email=email, hashed_password="x", full_name="Test")
    session.add(user)
    await session.flush()
    return user


async def _monitor(
    session: AsyncSession,
    user: User,
    name: str,
    *,
    now: datetime,
    interval: int = 60,
    checked_ago: int | None = None,
    paused: bool = False,
) -> int:
    monitor = await MonitorService(session).create(
        user, MonitorCreate(name=name, url="https://example.com", check_interval_seconds=interval)
    )
    if checked_ago is not None:
        monitor.last_checked_at = now - timedelta(seconds=checked_ago)
    if paused:
        monitor.status = MonitorStatus.PAUSED
    await session.flush()
    return monitor.id


def _scheduler(
    session: AsyncSession, redis: FakeAsyncRedis, recorder: Recorder, batch_size: int = 500
) -> CheckScheduler:
    return CheckScheduler(session, redis, recorder, batch_size=batch_size)


async def test_never_checked_monitor_is_due(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    monitor_id = await _monitor(db_session, await _user(db_session), "A", now=now)

    queued = await _scheduler(db_session, redis, recorder).dispatch_due(now)

    assert queued == [monitor_id]
    assert recorder.calls == [(monitor_id, 60)]


async def test_only_overdue_monitors_are_due(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    user = await _user(db_session)
    await _monitor(db_session, user, "fresh", now=now, checked_ago=10)
    on_boundary = await _monitor(db_session, user, "boundary", now=now, checked_ago=60)
    overdue = await _monitor(db_session, user, "overdue", now=now, checked_ago=3600)

    queued = await _scheduler(db_session, redis, recorder).dispatch_due(now)

    assert sorted(queued) == sorted([on_boundary, overdue])


async def test_paused_monitors_are_never_due(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    await _monitor(db_session, await _user(db_session), "P", now=now, paused=True)

    queued = await _scheduler(db_session, redis, recorder).dispatch_due(now)

    assert queued == []
    assert recorder.calls == []


async def test_monitor_is_not_queued_twice_while_claim_is_active(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    monitor_id = await _monitor(db_session, await _user(db_session), "A", now=now)
    scheduler = _scheduler(db_session, redis, recorder)

    first = await scheduler.dispatch_due(now)
    second = await scheduler.dispatch_due(now)

    assert first == [monitor_id]
    assert second == []
    assert len(recorder.calls) == 1


async def test_claim_expires_with_the_check_interval(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now = utcnow()
    monitor_id = await _monitor(db_session, await _user(db_session), "A", now=now, interval=120)

    await _scheduler(db_session, redis, Recorder()).dispatch_due(now)

    ttl = await redis.ttl(queued_key(monitor_id))
    assert 0 < ttl <= 120


async def test_failed_enqueue_releases_claim_and_propagates(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    monitor_id = await _monitor(db_session, await _user(db_session), "A", now=now)
    scheduler = _scheduler(db_session, redis, recorder)

    recorder.fail = True
    with pytest.raises(RuntimeError):
        await scheduler.dispatch_due(now)
    assert await redis.exists(queued_key(monitor_id)) == 0

    recorder.fail = False
    assert await scheduler.dispatch_due(now) == [monitor_id]


async def test_most_overdue_first_and_batch_is_limited(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    user = await _user(db_session)
    await _monitor(db_session, user, "recent", now=now, checked_ago=100)
    old = await _monitor(db_session, user, "old", now=now, checked_ago=7200)
    never = await _monitor(db_session, user, "never", now=now)

    queued = await _scheduler(db_session, redis, recorder, batch_size=2).dispatch_due(now)

    assert queued == [never, old]  # belum pernah dicek dulu, lalu yang paling lama


async def test_dispatches_monitors_of_all_users(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    a = await _monitor(db_session, await _user(db_session, "a@example.com"), "A", now=now)
    b = await _monitor(db_session, await _user(db_session, "b@example.com"), "B", now=now)

    queued = await _scheduler(db_session, redis, recorder).dispatch_due(now)

    assert sorted(queued) == sorted([a, b])


# ------------------------------------------------------------------------ task & jadwal


async def test_dispatch_task_logic_queues_due_monitors(
    db_session: AsyncSession, redis: FakeAsyncRedis
) -> None:
    now, recorder = utcnow(), Recorder()
    monitor_id = await _monitor(db_session, await _user(db_session), "A", now=now)

    @asynccontextmanager
    async def session_factory() -> AsyncIterator[AsyncSession]:
        yield db_session

    @asynccontextmanager
    async def redis_factory() -> AsyncIterator[FakeAsyncRedis]:
        yield redis

    queued = await run_dispatch(
        session_factory=session_factory,
        redis_factory=redis_factory,
        enqueue=recorder,
        now=now,
    )

    assert queued == [monitor_id]


def test_enqueue_sets_expiry_to_the_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(run_monitor_check, "apply_async", lambda **kwargs: calls.append(kwargs))

    _enqueue_check(5, 60)

    assert calls == [{"args": [5], "expires": 60}]


def test_beat_schedule_points_to_a_registered_task() -> None:
    entry = celery_app.conf.beat_schedule["dispatch-due-checks"]

    assert entry["task"] in celery_app.tasks
    assert entry["schedule"] == get_settings().scheduler_tick_seconds
