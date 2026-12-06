from datetime import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AlertLevel = Literal["all", "incidents", "critical"]


class NotificationPreferenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_level: AlertLevel
    email_enabled: bool
    push_enabled: bool
    chat_enabled: bool
    pager_enabled: bool
    quiet_hours_enabled: bool
    quiet_start: time
    quiet_end: time
    timezone: str


class NotificationPreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_level: AlertLevel
    email_enabled: bool
    push_enabled: bool
    chat_enabled: bool
    pager_enabled: bool
    quiet_hours_enabled: bool
    quiet_start: time
    quiet_end: time
    timezone: str = Field(min_length=1, max_length=64)
