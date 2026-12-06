from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, Notification, User
from app.models.enums import NotificationStatus, NotificationType
from app.schemas.monitor import MonitorCreate
from app.services.health_checker import CheckResult
from app.services.monitor import MonitorService
from app.services.monitor_check import MonitorCheckService

OK = CheckResult(True, 200, 12.5, None)
SERVER_ERROR = CheckResult(False, 500, 20.0, "Status 500, diharapkan 200")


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
        user,
        MonitorCreate(name="Payments API", url="https://api.example.com/health"),
    )
    return user, monitor.id


def _service(session: AsyncSession, *results: CheckResult) -> MonitorCheckService:
    return MonitorCheckService(session, checker=FakeChecker(*results), allow_private=False)


async def _notifications(session: AsyncSession, monitor_id: int) -> list[Notification]:
    rows = await session.scalars(
        select(Notification)
        .join(Incident, Incident.id == Notification.incident_id)
        .where(Incident.monitor_id == monitor_id)
        .order_by(Notification.id)
    )
    return list(rows.all())


async def test_going_down_creates_a_pending_opened_notification(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)

    await _service(db_session, SERVER_ERROR).run_and_record(user, monitor_id)

    [notification] = await _notifications(db_session, monitor_id)
    assert notification.type is NotificationType.INCIDENT_OPENED
    assert notification.status is NotificationStatus.PENDING
    assert notification.user_id == user.id
    assert notification.subject == "[DevPulse] Payments API DOWN"
    assert "Penyebab : Status 500, diharapkan 200" in notification.body
    assert notification.sent_at is None


async def test_recovery_creates_a_resolved_notification(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, SERVER_ERROR, OK)

    await service.run_and_record(user, monitor_id)
    await service.run_and_record(user, monitor_id)

    opened, resolved = await _notifications(db_session, monitor_id)
    assert opened.type is NotificationType.INCIDENT_OPENED
    assert resolved.type is NotificationType.INCIDENT_RESOLVED
    assert resolved.subject == "[DevPulse] Payments API pulih"
    assert "Durasi" in resolved.body
    assert opened.incident_id == resolved.incident_id


async def test_repeated_failures_create_only_one_notification(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, SERVER_ERROR, SERVER_ERROR, SERVER_ERROR)

    for _ in range(3):
        await service.run_and_record(user, monitor_id)

    assert len(await _notifications(db_session, monitor_id)) == 1


async def test_first_successful_check_creates_no_notification(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)

    await _service(db_session, OK).run_and_record(user, monitor_id)

    assert await _notifications(db_session, monitor_id) == []


async def test_scheduled_checks_create_notifications_too(db_session: AsyncSession) -> None:
    _, monitor_id = await _setup(db_session)

    await _service(db_session, SERVER_ERROR).run_scheduled(monitor_id)

    [notification] = await _notifications(db_session, monitor_id)
    assert notification.type is NotificationType.INCIDENT_OPENED
