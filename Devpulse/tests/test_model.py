import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, Monitor, User
from app.models.enums import HealthState, HttpMethod, MonitorStatus
from app.utils.time import utcnow


async def _user(session: AsyncSession, email: str = "a@example.com") -> User:
    user = User(email=email, hashed_password="x", full_name="Test")
    session.add(user)
    await session.flush()
    return user


async def _monitor(session: AsyncSession, user: User, **kw: object) -> Monitor:
    data: dict[str, object] = {"user_id": user.id, "name": "API", "url": "https://example.com"}
    data.update(kw)
    monitor = Monitor(**data)
    session.add(monitor)
    await session.flush()
    return monitor


async def test_monitor_defaults(db_session: AsyncSession) -> None:
    monitor = await _monitor(db_session, await _user(db_session))
    await db_session.refresh(monitor)

    assert monitor.http_method is HttpMethod.GET
    assert monitor.check_interval_seconds == 60
    assert monitor.timeout_seconds == 10
    assert monitor.expected_status_code == 200
    assert monitor.status is MonitorStatus.ACTIVE
    assert monitor.health_state is HealthState.UNKNOWN


async def test_duplicate_email_rejected(db_session: AsyncSession) -> None:
    await _user(db_session, "dup@example.com")
    await db_session.commit()

    with pytest.raises(IntegrityError, match="uq_users_email"):
        await _user(db_session, "dup@example.com")


async def test_monitor_name_unique_per_user(db_session: AsyncSession) -> None:
    alice = await _user(db_session, "alice@example.com")
    bob = await _user(db_session, "bob@example.com")
    await _monitor(db_session, alice)
    await _monitor(db_session, bob)  # nama sama, user lain: boleh
    await db_session.commit()

    with pytest.raises(IntegrityError, match="uq_monitors_user_id_name"):
        await _monitor(db_session, alice)


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"check_interval_seconds": 29}, "ck_monitors_interval_range"),
        ({"timeout_seconds": 0}, "ck_monitors_timeout_range"),
        ({"check_interval_seconds": 30, "timeout_seconds": 31}, "ck_monitors_timeout_le_interval"),
        ({"expected_status_code": 600}, "ck_monitors_expected_status_range"),
    ],
)
async def test_monitor_check_constraints(
    db_session: AsyncSession, overrides: dict[str, int], constraint: str
) -> None:
    user = await _user(db_session)
    await db_session.commit()

    with pytest.raises(IntegrityError, match=constraint):
        await _monitor(db_session, user, **overrides)


async def test_only_one_open_incident_per_monitor(db_session: AsyncSession) -> None:
    monitor = await _monitor(db_session, await _user(db_session))
    db_session.add(Incident(monitor_id=monitor.id, started_at=utcnow()))
    await db_session.commit()

    with pytest.raises(IntegrityError, match="uq_incidents_monitor_id_open"):
        db_session.add(Incident(monitor_id=monitor.id, started_at=utcnow()))
        await db_session.flush()
