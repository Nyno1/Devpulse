import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models import User
from app.models.enums import HealthState
from app.repositories.monitor_check import MonitorCheckRepository
from app.schemas.monitor import MonitorCreate
from app.services.health_checker import CheckResult
from app.services.monitor import MonitorService
from app.services.monitor_check import MonitorCheckService

OK = CheckResult(True, 200, 12.5, None)
SERVER_ERROR = CheckResult(False, 500, 20.0, "Status 500, diharapkan 200")
TIMEOUT = CheckResult(False, None, None, "Timeout setelah 10 detik")


class FakeChecker:
    """Pengganti run_check: mengembalikan hasil berurutan dan merekam pemanggilan."""

    def __init__(self, *results: CheckResult) -> None:
        self._results = list(results)
        self.calls: list[dict[str, object]] = []
        self.hook = None

    async def __call__(self, **kwargs: object) -> CheckResult:
        self.calls.append(kwargs)
        if self.hook is not None:
            await self.hook()
        return self._results.pop(0) if len(self._results) > 1 else self._results[0]


async def _setup(
    session: AsyncSession, email: str = "akram@example.com", **monitor_fields: object
) -> tuple[User, int]:
    user = User(email=email, hashed_password="x", full_name="Test")
    session.add(user)
    await session.flush()
    monitor = await MonitorService(session).create(
        user, MonitorCreate(name="API", url="https://example.com", **monitor_fields)
    )
    return user, monitor.id


def _service(session: AsyncSession, checker: FakeChecker) -> MonitorCheckService:
    return MonitorCheckService(session, checker=checker, allow_private=False)


# -------------------------------------------------------------------- recording


async def test_successful_check_is_recorded_and_marks_monitor_up(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)

    outcome = await _service(db_session, FakeChecker(OK)).run_and_record(user, monitor_id)

    assert outcome.check.id is not None
    assert outcome.check.is_success is True
    assert outcome.check.status_code == 200
    assert outcome.check.response_time_ms == 12.5
    assert outcome.check.error_message is None
    assert outcome.previous_state is HealthState.UNKNOWN
    assert outcome.new_state is HealthState.UP
    assert outcome.state_changed is True

    monitor = await MonitorService(db_session).get(user, monitor_id)
    assert monitor.health_state is HealthState.UP
    assert monitor.last_checked_at == outcome.check.checked_at


async def test_failed_check_is_recorded_with_error_and_marks_monitor_down(
    db_session: AsyncSession,
) -> None:
    user, monitor_id = await _setup(db_session)

    outcome = await _service(db_session, FakeChecker(TIMEOUT)).run_and_record(user, monitor_id)

    assert outcome.check.is_success is False
    assert outcome.check.status_code is None
    assert outcome.check.response_time_ms is None
    assert outcome.check.error_message == "Timeout setelah 10 detik"
    assert outcome.new_state is HealthState.DOWN


async def test_state_transitions_are_reported(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, FakeChecker(OK, OK, SERVER_ERROR, OK))

    first = await service.run_and_record(user, monitor_id)
    second = await service.run_and_record(user, monitor_id)
    third = await service.run_and_record(user, monitor_id)
    fourth = await service.run_and_record(user, monitor_id)

    assert (first.previous_state, first.new_state) == (HealthState.UNKNOWN, HealthState.UP)
    assert (second.previous_state, second.new_state) == (HealthState.UP, HealthState.UP)
    assert second.state_changed is False
    assert (third.previous_state, third.new_state) == (HealthState.UP, HealthState.DOWN)
    assert (fourth.previous_state, fourth.new_state) == (HealthState.DOWN, HealthState.UP)


async def test_monitor_configuration_is_passed_to_checker(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(
        db_session,
        http_method="POST",
        headers={"X-A": "1"},
        timeout_seconds=20,
        expected_status_code=201,
    )
    checker = FakeChecker(OK)

    await _service(db_session, checker).run_and_record(user, monitor_id)

    assert checker.calls == [
        {
            "url": "https://example.com",
            "method": "POST",
            "headers": {"X-A": "1"},
            "timeout_seconds": 20,
            "expected_status_code": 201,
            "allow_private": False,
        }
    ]


async def test_database_transaction_is_closed_before_network_io(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    checker = FakeChecker(OK)
    seen: dict[str, bool] = {}

    async def hook() -> None:
        seen["in_transaction"] = db_session.in_transaction()

    checker.hook = hook

    await _service(db_session, checker).run_and_record(user, monitor_id)

    assert seen["in_transaction"] is False


async def test_result_is_discarded_if_monitor_was_deleted_during_check(
    db_session: AsyncSession,
) -> None:
    user, monitor_id = await _setup(db_session)
    checker = FakeChecker(OK)

    async def hook() -> None:
        await MonitorService(db_session).delete(user, monitor_id)

    checker.hook = hook

    with pytest.raises(NotFoundError):
        await _service(db_session, checker).run_and_record(user, monitor_id)

    _, total = await MonitorCheckRepository(db_session).list_for_monitor(monitor_id)
    assert total == 0


# ---------------------------------------------------------------------- ownership


async def test_cannot_check_other_users_monitor(db_session: AsyncSession) -> None:
    _, monitor_id = await _setup(db_session, "alice@example.com")
    bob = User(email="bob@example.com", hashed_password="x", full_name="Bob")
    db_session.add(bob)
    await db_session.flush()
    checker = FakeChecker(OK)

    with pytest.raises(NotFoundError):
        await _service(db_session, checker).run_and_record(bob, monitor_id)

    assert checker.calls == []  # tidak ada request keluar ke target milik orang lain


async def test_check_of_missing_monitor_is_not_found(db_session: AsyncSession) -> None:
    user, _ = await _setup(db_session)

    with pytest.raises(NotFoundError):
        await _service(db_session, FakeChecker(OK)).run_and_record(user, 999_999)


# ------------------------------------------------------------------------ history


async def test_history_is_newest_first_and_paginated(db_session: AsyncSession) -> None:
    user, monitor_id = await _setup(db_session)
    service = _service(db_session, FakeChecker(OK, SERVER_ERROR, TIMEOUT))
    for _ in range(3):
        await service.run_and_record(user, monitor_id)

    page1, total = await service.history(user, monitor_id, limit=2, offset=0)
    page2, _ = await service.history(user, monitor_id, limit=2, offset=2)

    assert total == 3
    assert [c.status_code for c in page1] == [None, 500]
    assert [c.status_code for c in page2] == [200]


async def test_history_requires_ownership(db_session: AsyncSession) -> None:
    _, monitor_id = await _setup(db_session, "alice@example.com")
    bob = User(email="bob@example.com", hashed_password="x", full_name="Bob")
    db_session.add(bob)
    await db_session.flush()

    with pytest.raises(NotFoundError):
        await _service(db_session, FakeChecker(OK)).history(bob, monitor_id)
