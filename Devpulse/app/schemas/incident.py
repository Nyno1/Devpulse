import enum
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class IncidentStatus(enum.StrEnum):
    """Filter daftar incident (bukan kolom database)."""

    OPEN = "open"
    RESOLVED = "resolved"


class IncidentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    monitor_id: int
    started_at: datetime
    resolved_at: datetime | None
    duration_seconds: int | None
    cause: str | None
    is_open: bool


class IncidentPage(BaseModel):
    items: list[IncidentRead]
    total: int
    limit: int
    offset: int
