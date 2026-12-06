from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, User
from app.repositories.incident import IncidentRepository
from app.schemas.monitor import MonitorCreate
from app.services.health_checker import CheckResult
from app.services.incident import IncidentEventKind
from app.services.monitor import MonitorService
from app.services.monitor_check import MonitorCheckService

OK = CheckResult(True, 200, 12.5, None)
SERVER_ERROR = CheckResult(False, 500, 20.0, "Status 500, diharapkan 200")
TIMEOUT = CheckResult(False, None, None, "Timeout setelah 10 detik")


class FakeChecker:
    def __init__(self, *results: CheckResult) -> None:
        self._results = list(results)

    async def __call__(self, **kwargs: object) -> CheckResult:
        return self._results.pop(0) if len(self._results) > 1 else self._results[0]


async def _setup(session: AsyncSession) -> tuple[User, int]:
    user = User(email="akram@example.com", hashed_password="x", full_name="Test")
    session.add(user)
    await session.flush()
    monitor = await MonitorService(session).create(
        user, MonitorCreate(name="API", url="https://example.com")
    )
    return user, monitor.id


async def _incidents(session: AsyncSession, monitor_id: int) -> list[Incident]:
    rows = await session.scalars(
        select(Incident).where(Incident.monitor_id == monitor_id).order_by(Incident.id)
    )
    return list(rows.all())


def _service(session: AsyncSession, *results: CheckResult) -> MonitorCheckService:
    return MonitorCheckService(session, checker=FakeChecker(*results), allow_private=False)


async def test_going_down_opens_an_incident(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)

    outcome = await _service(db_session, SERVER_ERROR).run_and_record(user, monitor_id)

    assert outcome.incident_event is not None
    assert outcome.incident_event.kind is IncidentEventKind.OPENED
    [incident] = await _incidents(db_session, monitor_id)
    assert incident.is_open
    assert incident.started_at == outcome.check.checked_at
    assert incident.cause == "Status 500, diharapkan 200"
    assert incident.duration_seconds is None


async def test_repeated_failures_keep_one_incident_with_the_first_cause(
    db_session: AsyncSession,
) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, SERVER_ERROR, TIMEOUT, SERVER_ERROR)

    events = [(await service.run_and_record(user, monitor_id)).incident_event for _ in range(3)]

    assert events[0] is not None and events[0].kind is IncidentEventKind.OPENED
    assert events[1:] == [None, None]
    [incident] = await _incidents(db_session, monitor_id)
    assert incident.cause == "Status 500, diharapkan 200"


async def test_recovery_resolves_the_incident(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, SERVER_ERROR, OK)

    await service.run_and_record(user, monitor_id)
    outcome = await service.run_and_record(user, monitor_id)

    assert outcome.incident_event is not None
    assert outcome.incident_event.kind is IncidentEventKind.RESOLVED
    [incident] = await _incidents(db_session, monitor_id)
    assert not incident.is_open
    assert incident.resolved_at == outcome.check.checked_at
    assert incident.duration_seconds is not None and incident.duration_seconds >= 0


async def test_first_check_up_creates_no_incident(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)

    outcome = await _service(db_session, OK).run_and_record(user, monitor_id)

    assert outcome.incident_event is None
    assert await _incidents(db_session, monitor_id) == []


async def test_staying_up_creates_no_incident(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, OK, OK)

    await service.run_and_record(user, monitor_id)
    outcome = await service.run_and_record(user, monitor_id)

    assert outcome.incident_event is None
    assert await _incidents(db_session, monitor_id) == []


async def test_a_new_failure_after_recovery_opens_a_second_incident(
    db_session: AsyncSession,
) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, SERVER_ERROR, OK, TIMEOUT)

    for _ in range(3):
        await service.run_and_record(user, monitor_id)

    first, second = await _incidents(db_session, monitor_id)
    assert not first.is_open
    assert second.is_open
    assert second.cause == "Timeout setelah 10 detik"


async def test_duration_is_seconds_between_failure_and_recovery(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, monitor_id = await _setup(db_session)
    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    times = iter([t0, t0 + timedelta(seconds=90)])
    monkeypatch.setattr("app.services.monitor_check.utcnow", lambda: next(times))
    service = _service(db_session, SERVER_ERROR, OK)

    await service.run_and_record(user, monitor_id)
    await service.run_and_record(user, monitor_id)

    [incident] = await _incidents(db_session, monitor_id)
    assert incident.started_at == t0
    assert incident.resolved_at == t0 + timedelta(seconds=90)
    assert incident.duration_seconds == 90


async def test_scheduled_checks_open_incidents_too(db_session: AsyncSession) -> None:
    _, monitor_id = await _setup(db_session)

    outcome = await _service(db_session, TIMEOUT).run_scheduled(monitor_id)

    assert outcome is not None and outcome.incident_event is not None
    assert len(await _incidents(db_session, monitor_id)) == 1


async def test_second_open_incident_for_same_monitor_is_ignored(
    db_session: AsyncSession,
) -> None:
    _, monitor_id = await _setup(db_session)
    repo = IncidentRepository(db_session)
    now = datetime.now(UTC)

    first = await repo.open_incident(monitor_id, started_at=now, cause="a")
    second = await repo.open_incident(monitor_id, started_at=now, cause="b")

    assert first is not None
    assert second is None
    assert len(await _incidents(db_session, monitor_id)) == 1


async def test_deleting_a_monitor_deletes_its_incidents(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    await _service(db_session, SERVER_ERROR).run_and_record(user, monitor_id)

    await MonitorService(db_session).delete(user, monitor_id)

    assert await _incidents(db_session, monitor_id) == []
