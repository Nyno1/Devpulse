from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, Monitor, NotificationPreference, User
from app.services.digest import DigestItem, DigestService, render_digest

NOW = datetime.now(UTC)


class RecordingSender:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def send(self, recipient: str, subject: str, body: str) -> None:
        self.calls.append((recipient, subject, body))


def test_render_digest_lists_each_incident() -> None:
    item = DigestItem(
        monitor_name="API",
        monitor_url="https://api.example.com",
        started_at=NOW,
        duration_seconds=120,
        cause="Timeout",
    )

    message = render_digest([item])

    assert message.subject == "[DevPulse] Ringkasan harian: 1 insiden singkat"
    assert "- API (https://api.example.com)" in message.body
    assert "Durasi   : 2 menit" in message.body


async def _user(session: AsyncSession, email: str, **prefs: object) -> User:
    user = User(email=email, hashed_password="x", full_name="Digest User")
    session.add(user)
    await session.flush()
    if prefs:
        session.add(NotificationPreference(user_id=user.id, **prefs))  # type: ignore[arg-type]
        await session.flush()
    return user


async def _incident(
    session: AsyncSession,
    user: User,
    *,
    name: str,
    resolved_at: datetime,
    duration_seconds: int,
) -> None:
    monitor = Monitor(user_id=user.id, name=name, url=f"https://{name.lower()}.example.com")
    session.add(monitor)
    await session.flush()
    started = resolved_at - timedelta(seconds=duration_seconds)
    session.add(
        Incident(
            monitor_id=monitor.id,
            started_at=started,
            resolved_at=resolved_at,
            duration_seconds=duration_seconds,
            cause="Timeout",
        )
    )
    await session.flush()


@pytest.mark.asyncio
async def test_daily_digest_only_for_critical_users_with_short_incidents(
    db_session: AsyncSession,
) -> None:
    critical = await _user(db_session, "digest-critical@example.com", alert_level="critical")
    await _incident(
        db_session, critical, name="Short", resolved_at=NOW - timedelta(hours=1), duration_seconds=120
    )
    await _incident(
        db_session, critical, name="Long", resolved_at=NOW - timedelta(hours=2), duration_seconds=900
    )

    default_user = await _user(db_session, "digest-default@example.com")
    await _incident(
        db_session,
        default_user,
        name="Other",
        resolved_at=NOW - timedelta(hours=1),
        duration_seconds=120,
    )

    old_user = await _user(db_session, "digest-old@example.com", alert_level="critical")
    await _incident(
        db_session,
        old_user,
        name="Old",
        resolved_at=NOW - timedelta(hours=30),
        duration_seconds=120,
    )

    sender = RecordingSender()
    sent = await DigestService(db_session, sender).send_daily(NOW)

    assert sent == 1
    assert len(sender.calls) == 1
    recipient, _subject, body = sender.calls[0]
    assert recipient == "digest-critical@example.com"
    assert "- Short" in body
    assert "- Long" not in body
