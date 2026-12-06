import enum
from typing import TypeVar

from sqlalchemy import Enum

E = TypeVar("E", bound=enum.StrEnum)


class HttpMethod(enum.StrEnum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"


class MonitorStatus(enum.StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"


class HealthState(enum.StrEnum):
    UNKNOWN = "unknown"
    UP = "up"
    DOWN = "down"

class NotificationType(enum.StrEnum):
    INCIDENT_OPENED = "incident_opened"
    INCIDENT_RESOLVED = "incident_resolved"


class NotificationChannel(enum.StrEnum):
    EMAIL = "email"


class NotificationStatus(enum.StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"


def enum_column(enum_cls: type[E], name: str) -> Enum:
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=32,
        values_callable=lambda members: [member.value for member in members],
    )
