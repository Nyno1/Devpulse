import pytest
from pydantic import ValidationError

from app.models.enums import HealthState, HttpMethod, MonitorStatus
from app.schemas.monitor import MonitorCreate, MonitorRead, MonitorUpdate
from app.utils.http_headers import validate_headers


def _create(**overrides: object) -> MonitorCreate:
    data: dict[str, object] = {"name": "API", "url": "https://example.com"}
    data.update(overrides)
    return MonitorCreate(**data)


# ------------------------------------------------------------------ create


def test_create_applies_defaults() -> None:
    monitor = _create()

    assert monitor.http_method is HttpMethod.GET
    assert monitor.check_interval_seconds == 60
    assert monitor.timeout_seconds == 10
    assert monitor.expected_status_code == 200
    assert monitor.headers is None


def test_create_strips_name() -> None:
    assert _create(name="  API Utama  ").name == "API Utama"


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": "   "},
        {"url": "http://localhost"},
        {"check_interval_seconds": 29},
        {"check_interval_seconds": 86401},
        {"timeout_seconds": 0},
        {"timeout_seconds": 61, "check_interval_seconds": 120},
        {"check_interval_seconds": 30, "timeout_seconds": 31},
        {"expected_status_code": 99},
        {"expected_status_code": 600},
        {"http_method": "TELEPORT"},
    ],
)
def test_create_rejects_invalid_values(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _create(**overrides)


@pytest.mark.parametrize("field", ["user_id", "status", "health_state", "id"])
def test_create_rejects_unknown_or_protected_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        _create(**{field: 1})


def test_create_accepts_valid_headers() -> None:
    monitor = _create(headers={"Authorization": "Bearer abc", "X-Trace": "1"})

    assert monitor.headers == {"Authorization": "Bearer abc", "X-Trace": "1"}


# ------------------------------------------------------------------ update


def test_update_requires_at_least_one_field() -> None:
    with pytest.raises(ValidationError):
        MonitorUpdate()


def test_update_is_partial() -> None:
    update = MonitorUpdate(name="Baru")

    assert update.model_dump(exclude_unset=True) == {"name": "Baru"}


@pytest.mark.parametrize(
    "field",
    ["name", "url", "http_method", "check_interval_seconds", "timeout_seconds", "expected_status_code"],
)
def test_update_rejects_explicit_null_for_required_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        MonitorUpdate(**{field: None})


def test_update_distinguishes_clearing_headers_from_omitting_them() -> None:
    cleared = MonitorUpdate(headers=None)
    omitted = MonitorUpdate(name="Baru")

    assert "headers" in cleared.model_fields_set
    assert "headers" not in omitted.model_fields_set


def test_update_rejects_internal_url() -> None:
    with pytest.raises(ValidationError):
        MonitorUpdate(url="http://169.254.169.254")


def test_update_rejects_timeout_above_interval_when_both_given() -> None:
    with pytest.raises(ValidationError):
        MonitorUpdate(check_interval_seconds=30, timeout_seconds=31)


def test_update_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        MonitorUpdate(user_id=2)


# -------------------------------------------------------------------- read


def test_read_does_not_expose_owner() -> None:
    assert "user_id" not in MonitorRead.model_fields


def test_read_builds_from_orm_object() -> None:
    from datetime import UTC, datetime

    from app.models import Monitor

    now = datetime.now(UTC)
    monitor = Monitor(
        id=1,
        user_id=7,
        name="API",
        url="https://example.com",
        http_method=HttpMethod.GET,
        headers=None,
        check_interval_seconds=60,
        timeout_seconds=10,
        expected_status_code=200,
        status=MonitorStatus.ACTIVE,
        health_state=HealthState.UNKNOWN,
        last_checked_at=None,
        created_at=now,
        updated_at=now,
    )

    dumped = MonitorRead.model_validate(monitor).model_dump()

    assert dumped["name"] == "API"
    assert "user_id" not in dumped


# ----------------------------------------------------------------- headers


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.com"},
        {"content-length": "0"},
        {"Transfer-Encoding": "chunked"},
        {"X-A": "ok\r\nX-Evil: 1"},
        {"X-A": "ok\nX-Evil: 1"},
        {"Bad Name": "x"},
        {"": "x"},
        {"X-Dup": "1", "x-dup": "2"},
        {"X-Long": "a" * 1025},
        {f"X-{i}": "v" for i in range(21)},
    ],
)
def test_rejects_unsafe_headers(headers: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        validate_headers(headers)
