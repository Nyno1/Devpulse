from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email import EmailDeliveryError
from app.models import Incident, Notification, User
from app.models.enums import NotificationChannel, NotificationStatus, NotificationType
from app.services.notification_delivery import (
    MAX_ATTEMPTS,
    NotificationDeliveryService,
    next_attempt_delay,
)

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


class FakeSender:
    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.fail_with = fail_with
        self.sent: list[tuple[str, str, str]] = []

    async def send(self, to: str, subject: str, body: str) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append((to, subject, body))


async def _notification(session: AsyncSession, *, active: bool = True) -> Notification:
    user = User(email=f"u{NOW.timestamp()}-{active}@example.com", hashed_password="x", full_name="T", is_active=active)
    session.add(user)
    await session.flush()
    from app.models import Monitor

    monitor = Monitor(user_id=user.id, name="API", url="https://example.com")
    session.add(monitor)
    await session.flush()
    incident = Incident(monitor_id=monitor.id, started_at=NOW)
    session.add(incident)
    await session.flush()
    notification = Notification(
        user_id=user.id,
        incident_id=incident.id,
        type=NotificationType.INCIDENT_OPENED,
        channel=NotificationChannel.EMAIL,
        status=NotificationStatus.PENDING,
        subject="[DevPulse] API DOWN",
        body="isi",
    )
    session.add(notification)
    await session.flush()
    return notification


def _clock(at: datetime):
    return lambda: at


async def test_pending_notification_is_sent(db_session: AsyncSession) -> None:
    notification = await _notification(db_session)
    sender = FakeSender()

    report = await NotificationDeliveryService(db_session, sender, clock=_clock(NOW)).deliver_due()

    assert report.sent == 1
    assert sender.sent[0][1] == "[DevPulse] API DOWN"
    await db_session.refresh(notification)
    assert notification.status is NotificationStatus.SENT
    assert notification.sent_at == NOW
    assert notification.next_attempt_at is None


async def test_transient_failure_is_scheduled_for_retry(db_session: AsyncSession) -> None:
    notification = await _notification(db_session)
    sender = FakeSender(fail_with=EmailDeliveryError("connection refused"))

    report = await NotificationDeliveryService(db_session, sender, clock=_clock(NOW)).deliver_due()

    assert report.retrying == 1
    await db_session.refresh(notification)
    assert notification.status is NotificationStatus.PENDING
    assert notification.attempts == 1
    assert notification.error_message == "connection refused"
    assert notification.next_attempt_at == NOW + timedelta(minutes=1)


async def test_notification_not_due_yet_is_skipped(db_session: AsyncSession) -> None:
    notification = await _notification(db_session)
    notification.next_attempt_at = NOW + timedelta(minutes=10)
    await db_session.flush()
    sender = FakeSender()

    report = await NotificationDeliveryService(db_session, sender, clock=_clock(NOW)).deliver_due()

    assert report.sent == 0
    assert sender.sent == []


async def test_permanent_failure_after_max_attempts(db_session: AsyncSession) -> None:
    notification = await _notification(db_session)
    notification.attempts = MAX_ATTEMPTS - 1
    await db_session.flush()
    sender = FakeSender(fail_with=EmailDeliveryError("auth failed"))

    report = await NotificationDeliveryService(db_session, sender, clock=_clock(NOW)).deliver_due()

    assert report.failed == 1
    await db_session.refresh(notification)
    assert notification.status is NotificationStatus.FAILED
    assert notification.next_attempt_at is None
    assert notification.error_message == "auth failed"


async def test_unexpected_exception_is_retried_not_fatal(db_session: AsyncSession) -> None:
    notification = await _notification(db_session)
    sender = FakeSender(fail_with=RuntimeError("bug tak terduga"))

    report = await NotificationDeliveryService(db_session, sender, clock=_clock(NOW)).deliver_due()

    assert report.retrying == 1
    await db_session.refresh(notification)
    assert notification.error_message.startswith("RuntimeError")


async def test_inactive_user_is_not_emailed(db_session: AsyncSession) -> None:
    notification = await _notification(db_session, active=False)
    sender = FakeSender()

    report = await NotificationDeliveryService(db_session, sender, clock=_clock(NOW)).deliver_due()

    assert sender.sent == []
    assert report.retrying == 1
    await db_session.refresh(notification)
    assert "tidak ditemukan atau nonaktif" in notification.error_message


async def test_already_sent_notifications_are_not_resent(db_session: AsyncSession) -> None:
    notification = await _notification(db_session)
    notification.status = NotificationStatus.SENT
    await db_session.flush()
    sender = FakeSender()

    report = await NotificationDeliveryService(db_session, sender, clock=_clock(NOW)).deliver_due()

    assert report.sent == 0
    assert sender.sent == []


@pytest.mark.parametrize(
    ("failed_attempts", "minutes"),
    [(1, 1), (2, 5), (3, 15), (4, 60), (5, 240), (9, 240)],
)
def test_backoff_schedule(failed_attempts: int, minutes: int) -> None:
    assert next_attempt_delay(failed_attempts) == timedelta(minutes=minutes)
