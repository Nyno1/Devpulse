from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, Monitor, Notification, NotificationPreference, User
from app.models.enums import NotificationChannel, NotificationStatus, NotificationType
from app.services.notification_delivery import DeliveryReport, NotificationDeliveryService

NOW = datetime.now(UTC)
RECIPIENT = "pref-delivery@example.com"


class RecordingSender:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def send(self, recipient: str, subject: str, body: str) -> None:
        self.calls.append((recipient, subject, body))


async def _seed(
    session: AsyncSession,
    *,
    started_at: datetime,
    **prefs: Any,
) -> Notification:
    user = User(email=RECIPIENT, hashed_password="x", full_name="Pref Delivery")
    session.add(user)
    await session.flush()

    monitor = Monitor(user_id=user.id, name="API", url="https://api.example.com")
    session.add(monitor)
    await session.flush()

    incident = Incident(monitor_id=monitor.id, started_at=started_at, cause="Timeout")
    session.add(incident)
    await session.flush()

    if prefs:
        session.add(NotificationPreference(user_id=user.id, **prefs))

    notification = Notification(
        user_id=user.id,
        incident_id=incident.id,
        type=NotificationType.INCIDENT_OPENED,
        channel=NotificationChannel.EMAIL,
        status=NotificationStatus.PENDING,
        subject="[DevPulse] API DOWN",
        body="body",
    )
    session.add(notification)
    await session.flush()
    return notification


@pytest.mark.asyncio
async def test_default_preferences_send_immediately(db_session: AsyncSession) -> None:
    notification = await _seed(db_session, started_at=NOW - timedelta(minutes=1))
    sender = RecordingSender()
    service = NotificationDeliveryService(db_session, sender, clock=lambda: NOW)

    report = await service.deliver_due()

    assert report == DeliveryReport(sent=1, retrying=0, failed=0)
    assert sender.calls[0][0] == RECIPIENT
    await db_session.refresh(notification)
    assert notification.status is NotificationStatus.SENT


@pytest.mark.asyncio
async def test_critical_defers_until_outage_reaches_five_minutes(db_session: AsyncSession) -> None:
    started = NOW - timedelta(minutes=1)
    notification = await _seed(db_session, started_at=started, alert_level="critical")
    sender = RecordingSender()
    service = NotificationDeliveryService(db_session, sender, clock=lambda: NOW)

    report = await service.deliver_due()

    assert report == DeliveryReport(sent=0, retrying=0, failed=0)
    assert sender.calls == []
    await db_session.refresh(notification)
    assert notification.status is NotificationStatus.PENDING
    assert notification.next_attempt_at == started + timedelta(minutes=5)
    assert notification.attempts == 0


@pytest.mark.asyncio
async def test_critical_sends_once_outage_is_old_enough(db_session: AsyncSession) -> None:
    await _seed(db_session, started_at=NOW - timedelta(minutes=10), alert_level="critical")
    sender = RecordingSender()
    service = NotificationDeliveryService(db_session, sender, clock=lambda: NOW)

    report = await service.deliver_due()

    assert report.sent == 1
    assert len(sender.calls) == 1


@pytest.mark.asyncio
async def test_disabled_email_deletes_notification_without_sending(
    db_session: AsyncSession,
) -> None:
    notification = await _seed(
        db_session, started_at=NOW - timedelta(minutes=10), email_enabled=False
    )
    notification_id = notification.id
    sender = RecordingSender()
    service = NotificationDeliveryService(db_session, sender, clock=lambda: NOW)

    report = await service.deliver_due()

    assert report == DeliveryReport(sent=0, retrying=0, failed=0)
    assert sender.calls == []
    remaining = await db_session.scalar(
        select(Notification.id).where(Notification.id == notification_id)
    )
    assert remaining is None
