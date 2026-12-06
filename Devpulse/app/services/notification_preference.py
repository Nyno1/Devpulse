from datetime import time

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.models.notification_preference import NotificationPreference
from app.schemas.notification_preference import (
    NotificationPreferenceRead,
    NotificationPreferenceUpdate,
)

CONCURRENT_UPDATE = "Preferensi sedang diubah, silakan coba lagi"

DEFAULT_PREFERENCE = NotificationPreferenceRead(
    alert_level="all",
    email_enabled=True,
    push_enabled=True,
    chat_enabled=False,
    pager_enabled=False,
    quiet_hours_enabled=False,
    quiet_start=time(22, 0),
    quiet_end=time(7, 0),
    timezone="UTC",
)


class NotificationPreferenceService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: int) -> NotificationPreferenceRead:
        pref = await self._session.get(NotificationPreference, user_id)
        if pref is None:
            return DEFAULT_PREFERENCE
        return NotificationPreferenceRead.model_validate(pref)

    async def update(
        self, user_id: int, data: NotificationPreferenceUpdate
    ) -> NotificationPreferenceRead:
        pref = await self._session.get(NotificationPreference, user_id)
        if pref is None:
            pref = NotificationPreference(user_id=user_id)
            self._session.add(pref)

        for field, value in data.model_dump().items():
            setattr(pref, field, value)

        try:
            await self._session.commit()
        except IntegrityError:
            # Dua request pertama kali bersamaan: baris PK kedua ditolak.
            await self._session.rollback()
            raise ConflictError(CONCURRENT_UPDATE) from None

        await self._session.refresh(pref)
        return NotificationPreferenceRead.model_validate(pref)
