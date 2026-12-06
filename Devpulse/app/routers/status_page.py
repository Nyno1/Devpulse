from typing import Annotated

from fastapi import APIRouter, Path

from app.routers.deps import CurrentUser, StatusPageServiceDep
from app.schemas.status_page import (
    MonitorVisibilityRead,
    MonitorVisibilityUpdate,
    StatusPageSettingsRead,
    StatusSlugUpdate,
)

router = APIRouter(prefix="/status-page", tags=["status-page"])

MonitorId = Annotated[int, Path(ge=1, le=2_147_483_647, description="ID monitor")]


@router.get("/settings", response_model=StatusPageSettingsRead, summary="Pengaturan halaman status")
async def get_settings(user: CurrentUser, service: StatusPageServiceDep) -> StatusPageSettingsRead:
    return await service.get_settings(user)


@router.put(
    "/settings",
    response_model=StatusPageSettingsRead,
    summary="Atur slug halaman status (null untuk menonaktifkan)",
)
async def set_slug(
    data: StatusSlugUpdate, user: CurrentUser, service: StatusPageServiceDep
) -> StatusPageSettingsRead:
    await service.set_slug(user, data.slug)
    return await service.get_settings(user)


@router.put(
    "/monitors/{monitor_id}",
    response_model=MonitorVisibilityRead,
    summary="Tampilkan atau sembunyikan monitor di halaman status",
)
async def set_visibility(
    monitor_id: MonitorId,
    data: MonitorVisibilityUpdate,
    user: CurrentUser,
    service: StatusPageServiceDep,
) -> MonitorVisibilityRead:
    return await service.set_monitor_visibility(user, monitor_id, data.show)
