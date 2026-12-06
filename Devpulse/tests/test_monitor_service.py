import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.models import Monitor, User
from app.models.enums import HealthState, HttpMethod, MonitorStatus
from app.repositories.monitor import MonitorRepository
from app.schemas.monitor import MonitorCreate, MonitorUpdate
from app.services.monitor import MonitorService


async def _user(session: AsyncSession, email: str = "akram@example.com") -> User:
    user = User(email=email, hashed_password="x", full_name="Test")
    session.add(user)
    await session.flush()
    return user


def _data(name: str = "API", **overrides: object) -> MonitorCreate:
    values: dict[str, object] = {"name": name, "url": "https://example.com"}
    values.update(overrides)
    return MonitorCreate(**values)


# ------------------------------------------------------------------ create


async def test_create_persists_monitor_for_owner_with_defaults(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    owner_id = user.id

    monitor = await MonitorService(db_session).create(
        user, _data(headers={"X-Trace": "1"})
    )

    assert monitor.id is not None
    assert monitor.user_id == owner_id
    assert monitor.headers == {"X-Trace": "1"}
    assert monitor.http_method is HttpMethod.GET
    assert monitor.status is MonitorStatus.ACTIVE
    assert monitor.health_state is HealthState.UNKNOWN
    assert monitor.last_checked_at is None
    assert monitor.created_at is not None


async def test_create_rejects_duplicate_name_for_same_user(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    await service.create(user, _data("API"))

    with pytest.raises(ConflictError):
        await service.create(user, _data("API"))


async def test_same_name_is_allowed_for_different_users(db_session: AsyncSession) -> None:
    alice = await _user(db_session, "alice@example.com")
    bob = await _user(db_session, "bob@example.com")
    service = MonitorService(db_session)

    await service.create(alice, _data("API"))
    monitor = await service.create(bob, _data("API"))

    assert monitor.id is not None


async def test_create_name_race_becomes_conflict_error(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await _user(db_session)
    owner_id = user.id
    service = MonitorService(db_session)
    await service.create(user, _data("API"))

    async def _never_found(self: MonitorRepository, *_: object, **__: object) -> bool:
        return False

    # Simulasi: pengecekan di kode lolos, tapi constraint database yang menolak.
    monkeypatch.setattr(MonitorRepository, "name_exists", _never_found)
    with pytest.raises(ConflictError):
        await service.create(user, _data("API"))
    monkeypatch.undo()

    items, total = await MonitorRepository(db_session).list_for_user(owner_id)
    assert total == 1


# --------------------------------------------------------------- ownership


async def test_get_returns_own_monitor(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    created = await service.create(user, _data())

    found = await service.get(user, created.id)

    assert found.id == created.id


async def test_other_users_monitor_looks_exactly_like_a_missing_one(
    db_session: AsyncSession,
) -> None:
    alice = await _user(db_session, "alice@example.com")
    bob = await _user(db_session, "bob@example.com")
    service = MonitorService(db_session)
    alice_monitor = await service.create(alice, _data())

    with pytest.raises(NotFoundError) as other:
        await service.get(bob, alice_monitor.id)
    with pytest.raises(NotFoundError) as missing:
        await service.get(bob, 999_999)

    assert str(other.value) == str(missing.value)


async def test_cannot_update_delete_or_toggle_other_users_monitor(
    db_session: AsyncSession,
) -> None:
    alice = await _user(db_session, "alice@example.com")
    bob = await _user(db_session, "bob@example.com")
    service = MonitorService(db_session)
    monitor = await service.create(alice, _data("Milik Alice"))
    monitor_id = monitor.id

    with pytest.raises(NotFoundError):
        await service.update(bob, monitor_id, MonitorUpdate(name="Dibajak"))
    with pytest.raises(NotFoundError):
        await service.set_status(bob, monitor_id, MonitorStatus.PAUSED)
    with pytest.raises(NotFoundError):
        await service.delete(bob, monitor_id)

    untouched = await service.get(alice, monitor_id)
    assert untouched.name == "Milik Alice"
    assert untouched.status is MonitorStatus.ACTIVE


# -------------------------------------------------------------------- list


async def test_list_returns_only_own_monitors_newest_first(db_session: AsyncSession) -> None:
    alice = await _user(db_session, "alice@example.com")
    bob = await _user(db_session, "bob@example.com")
    service = MonitorService(db_session)
    for name in ("A", "B", "C"):
        await service.create(alice, _data(name))
    await service.create(bob, _data("Milik Bob"))

    items, total = await service.list(alice)

    assert total == 3
    assert [m.name for m in items] == ["C", "B", "A"]


async def test_list_pagination(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    for name in ("A", "B", "C"):
        await service.create(user, _data(name))

    first, total = await service.list(user, limit=2, offset=0)
    second, _ = await service.list(user, limit=2, offset=2)

    assert total == 3
    assert [m.name for m in first] == ["C", "B"]
    assert [m.name for m in second] == ["A"]


async def test_list_filters_by_status(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    await service.create(user, _data("A"))
    b = await service.create(user, _data("B"))
    await service.set_status(user, b.id, MonitorStatus.PAUSED)

    paused, total = await service.list(user, status=MonitorStatus.PAUSED)

    assert total == 1
    assert [m.name for m in paused] == ["B"]


# ------------------------------------------------------------------ update


async def test_update_changes_only_given_fields(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    monitor = await service.create(user, _data("Lama", expected_status_code=204))

    updated = await service.update(user, monitor.id, MonitorUpdate(name="Baru"))

    assert updated.name == "Baru"
    assert updated.expected_status_code == 204
    assert updated.url == "https://example.com"
    assert updated.updated_at is not None


async def test_update_can_clear_headers(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    monitor = await service.create(user, _data(headers={"X-A": "1"}))

    updated = await service.update(user, monitor.id, MonitorUpdate(headers=None))

    assert updated.headers is None


async def test_update_rejects_timeout_above_stored_interval(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    monitor = await service.create(
        user, _data(check_interval_seconds=60, timeout_seconds=40)
    )

    with pytest.raises(ValidationFailedError):
        await service.update(user, monitor.id, MonitorUpdate(check_interval_seconds=30))


async def test_update_rejects_name_used_by_another_monitor(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    await service.create(user, _data("A"))
    b = await service.create(user, _data("B"))

    with pytest.raises(ConflictError):
        await service.update(user, b.id, MonitorUpdate(name="A"))


async def test_update_allows_keeping_own_name(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    monitor = await service.create(user, _data("A"))

    updated = await service.update(user, monitor.id, MonitorUpdate(name="A", http_method="HEAD"))

    assert updated.http_method is HttpMethod.HEAD


# ----------------------------------------------------------- status/delete


async def test_pause_and_resume_are_idempotent(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    monitor = await service.create(user, _data())

    first = (await service.set_status(user, monitor.id, MonitorStatus.PAUSED)).status
    second = (await service.set_status(user, monitor.id, MonitorStatus.PAUSED)).status
    third = (await service.set_status(user, monitor.id, MonitorStatus.ACTIVE)).status

    assert first is second is MonitorStatus.PAUSED
    assert third is MonitorStatus.ACTIVE

async def test_delete_removes_monitor(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = MonitorService(db_session)
    monitor = await service.create(user, _data())
    monitor_id = monitor.id

    await service.delete(user, monitor_id)

    with pytest.raises(NotFoundError):
        await service.get(user, monitor_id)
    assert await db_session.get(Monitor, monitor_id) is None
