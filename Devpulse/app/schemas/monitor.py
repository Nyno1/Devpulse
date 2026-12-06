from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.config import get_settings
from app.models.enums import HealthState, HttpMethod, MonitorStatus
from app.utils.http_headers import validate_headers
from app.utils.url_validation import MAX_URL_LENGTH, validate_target_url

MonitorName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]

_NON_NULLABLE_ON_UPDATE = (
    "name",
    "url",
    "http_method",
    "check_interval_seconds",
    "timeout_seconds",
    "expected_status_code",
)


def _check_url(value: str) -> str:
    return validate_target_url(value, allow_private=get_settings().allow_private_targets)


class MonitorCreate(BaseModel):
    # extra="forbid": field tak dikenal (misalnya "user_id" atau "status") ditolak,
    # bukan diam-diam diabaikan. Ini mencegah mass assignment.
    model_config = ConfigDict(extra="forbid")

    name: MonitorName
    url: str = Field(max_length=MAX_URL_LENGTH)
    http_method: HttpMethod = HttpMethod.GET
    headers: dict[str, str] | None = None
    check_interval_seconds: int = Field(default=60, ge=30, le=86400)
    timeout_seconds: int = Field(default=10, ge=1, le=60)
    expected_status_code: int = Field(default=200, ge=100, le=599)

    @field_validator("url")
    @classmethod
    def _url_is_safe(cls, value: str) -> str:
        return _check_url(value)

    @field_validator("headers")
    @classmethod
    def _headers_are_safe(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        return None if value is None else validate_headers(value)

    @model_validator(mode="after")
    def _timeout_within_interval(self) -> "MonitorCreate":
        if self.timeout_seconds > self.check_interval_seconds:
            raise ValueError("timeout_seconds tidak boleh melebihi check_interval_seconds")
        return self


class MonitorUpdate(BaseModel):
    """Update parsial: hanya field yang dikirim yang diubah."""

    model_config = ConfigDict(extra="forbid")

    name: MonitorName | None = None
    url: str | None = Field(default=None, max_length=MAX_URL_LENGTH)
    http_method: HttpMethod | None = None
    headers: dict[str, str] | None = None  # null secara eksplisit = hapus semua header
    check_interval_seconds: int | None = Field(default=None, ge=30, le=86400)
    timeout_seconds: int | None = Field(default=None, ge=1, le=60)
    expected_status_code: int | None = Field(default=None, ge=100, le=599)

    @field_validator("url")
    @classmethod
    def _url_is_safe(cls, value: str | None) -> str | None:
        return None if value is None else _check_url(value)

    @field_validator("headers")
    @classmethod
    def _headers_are_safe(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        return None if value is None else validate_headers(value)

    @model_validator(mode="after")
    def _validate_combination(self) -> "MonitorUpdate":
        if not self.model_fields_set:
            raise ValueError("Minimal satu field harus diisi")
        for name in _NON_NULLABLE_ON_UPDATE:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} tidak boleh null")
        if (
            self.timeout_seconds is not None
            and self.check_interval_seconds is not None
            and self.timeout_seconds > self.check_interval_seconds
        ):
            raise ValueError("timeout_seconds tidak boleh melebihi check_interval_seconds")
        return self


class MonitorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    http_method: HttpMethod
    headers: dict[str, str] | None
    check_interval_seconds: int
    timeout_seconds: int
    expected_status_code: int
    status: MonitorStatus
    health_state: HealthState
    last_checked_at: datetime | None
    created_at: datetime
    updated_at: datetime

class MonitorPage(BaseModel):
    items: list[MonitorRead]
    total: int
    limit: int
    offset: int
