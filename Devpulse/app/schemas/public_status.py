from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import HealthState


class PublicMonitorStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    name: str
    health_state: HealthState
    uptime_24h_percent: float | None  # None jika belum ada cek dalam 24 jam
    last_checked_at: datetime | None


class PublicOpenIncident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monitor_name: str
    started_at: datetime


class PublicStatusPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str
    monitors: list[PublicMonitorStatus]
    open_incidents: list[PublicOpenIncident]
