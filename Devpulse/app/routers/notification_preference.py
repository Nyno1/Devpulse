from fastapi import APIRouter

from app.routers.deps import CurrentUser, NotificationPreferenceServiceDep
from app.schemas.notification_preference import (
    NotificationPreferenceRead,
    NotificationPreferenceUpdate,
)

router = APIRouter(prefix="/notification-preferences", tags=["notification-preferences"])


@router.get("", response_model=NotificationPreferenceRead, summary="Preferensi notifikasi")
async def get_preferences(
    user: CurrentUser, service: NotificationPreferenceServiceDep
) -> NotificationPreferenceRead:
    return await service.get(user.id)


@router.put(
    "",
    response_model=NotificationPreferenceRead,
    summary="Ganti seluruh preferensi notifikasi",
)
async def update_preferences(
    data: NotificationPreferenceUpdate,
    user: CurrentUser,
    service: NotificationPreferenceServiceDep,
) -> NotificationPreferenceRead:
    return await service.update(user.id, data)
