from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.models.enums import HealthState, MonitorStatus
from app.repositories.monitor_check import MonitorCheckRepository
from app.schemas.monitor import MonitorCreate
from app.services.health_checker import CheckResult
from app.services.monitor import MonitorService
from app.worker.celery_app import celery_app
from app.worker.tasks import run_scheduled_check

OK = CheckResult(True, 200, 12.5, None)


class FakeChecker:
    def __init__(self, result: CheckResult = OK) -> None:
        self.result = result
        self.calls: list[dict[str, object]] = []
        self.hook: Callable[[], Awaitable[None]] | None = None

    async def __call__(self, **kwargs: object) -> CheckResult:
        self.calls.append(kwargs)
        if self.hook is not None:
            await self.hook()
        return self.result


def _factory(session: AsyncSession) -> Callable[[], object]:
    @asynccontextmanager
    async def factory() -> AsyncIterator[AsyncSession]:
        yield session

    return factory  # type: ignore[return-value]


async def _setup(session: AsyncSession) -> tuple[User, int]:
    user = User(email="akram@example.com", hashed_password="x", full_name="Test")
    session.add(user)
    await session.flush()
    monitor = await MonitorService(session).create(
        user, MonitorCreate(name="API", url="https://example.com")
    )
    return user, monitor.id


async def test_scheduled_check_records_result_without_a_user(db_session: AsyncSession) -> None:
    _, monitor_id = await _setup(db_session)
    checker = FakeChecker()

    outcome = await run_scheduled_check(
        monitor_id, session_factory=_factory(db_session), checker=checker
    )

    assert outcome is not None
    assert outcome.new_state is HealthState.UP
    assert outcome.check.status_code == 200
    assert len(checker.calls) == 1
    _, total = await MonitorCheckRepository(db_session).list_for_monitor(monitor_id)
    assert total == 1


async def test_paused_monitor_is_skipped(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    await MonitorService(db_session).set_status(user, monitor_id, MonitorStatus.PAUSED)
    checker = FakeChecker()

    outcome = await run_scheduled_check(
        monitor_id, session_factory=_factory(db_session), checker=checker
    )

    assert outcome is None
    assert checker.calls == []  # tidak ada request keluar
    _, total = await MonitorCheckRepository(db_session).list_for_monitor(monitor_id)
    assert total == 0


async def test_missing_monitor_is_skipped(db_session: AsyncSession) -> None:
    checker = FakeChecker()

    outcome = await run_scheduled_check(
        999_999, session_factory=_factory(db_session), checker=checker
    )

    assert outcome is None
    assert checker.calls == []


async def test_monitor_deleted_during_check_is_skipped_quietly(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    checker = FakeChecker()

    async def delete_monitor() -> None:
        await MonitorService(db_session).delete(user, monitor_id)

    checker.hook = delete_monitor

    outcome = await run_scheduled_check(
        monitor_id, session_factory=_factory(db_session), checker=checker
    )

    assert outcome is None
    _, total = await MonitorCheckRepository(db_session).list_for_monitor(monitor_id)
    assert total == 0


def test_task_is_registered_under_a_stable_name() -> None:
    assert "devpulse.run_monitor_check" in celery_app.tasks
