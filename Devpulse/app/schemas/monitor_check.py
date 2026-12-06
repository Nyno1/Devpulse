from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import HealthState


class MonitorCheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    monitor_id: int
    checked_at: datetime
    status_code: int | None
    response_time_ms: float | None
    is_success: bool
    error_message: str | None


class CheckRunRead(BaseModel):
    """Hasil pengecekan manual, plus perubahan status monitor."""

    check: MonitorCheckRead
    previous_state: HealthState
    new_state: HealthState
    state_changed: bool


class MonitorCheckPage(BaseModel):
    items: list[MonitorCheckRead]
    total: int
    limit: int
    offset: int
