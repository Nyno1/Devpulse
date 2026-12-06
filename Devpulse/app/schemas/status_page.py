from pydantic import BaseModel, ConfigDict


class StatusSlugUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str | None  # null untuk menonaktifkan halaman status


class MonitorVisibilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    show: bool


class MonitorVisibilityRead(BaseModel):
    id: int
    name: str
    show_on_status_page: bool


class StatusPageSettingsRead(BaseModel):
    slug: str | None
    monitors: list[MonitorVisibilityRead]
