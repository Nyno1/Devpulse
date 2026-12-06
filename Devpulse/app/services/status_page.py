import re

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.models import User
from app.repositories.monitor import MonitorRepository
from app.schemas.status_page import (
    MonitorVisibilityRead,
    StatusPageSettingsRead,
)

SLUG_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
RESERVED_SLUGS = frozenset(
    {"api", "admin", "health", "status", "www", "static", "docs", "login", "register", "assets"}
)
INVALID_SLUG = (
    "Slug hanya boleh huruf kecil, angka, dan tanda hubung (1-63 karakter), "
    "dan tidak boleh diawali atau diakhiri tanda hubung"
)
RESERVED_SLUG = "Slug ini tidak bisa dipakai"
SLUG_TAKEN = "Slug sudah dipakai"
MONITOR_NOT_FOUND = "Monitor tidak ditemukan"
MONITOR_LIST_LIMIT = 100


class StatusPageService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._monitors = MonitorRepository(session)

    async def get_settings(self, user: User) -> StatusPageSettingsRead:
        db_user = await self._session.get(User, user.id)
        monitors, _ = await self._monitors.list_for_user(
            user.id, status=None, limit=MONITOR_LIST_LIMIT, offset=0
        )
        return StatusPageSettingsRead(
            slug=db_user.status_slug,
            monitors=[
                MonitorVisibilityRead(
                    id=m.id, name=m.name, show_on_status_page=m.show_on_status_page
                )
                for m in monitors
            ],
        )

    async def set_slug(self, user: User, slug: str | None) -> None:
        db_user = await self._session.get(User, user.id)
        if slug is not None:
            self._validate_slug(slug)
            taken = await self._session.scalar(
                select(User.id).where(User.status_slug == slug, User.id != user.id)
            )
            if taken is not None:
                raise ConflictError(SLUG_TAKEN)

        db_user.status_slug = slug
        try:
            await self._session.commit()
        except IntegrityError:
            # Dua request bersamaan memakai slug sama: constraint UNIQUE menolak yang kedua.
            await self._session.rollback()
            raise ConflictError(SLUG_TAKEN) from None

    async def set_monitor_visibility(
        self, user: User, monitor_id: int, show: bool
    ) -> MonitorVisibilityRead:
        monitor = await self._monitors.get_for_user(monitor_id, user.id)
        if monitor is None:
            raise NotFoundError(MONITOR_NOT_FOUND)  # sama untuk "tidak ada" dan "bukan milikmu"
        monitor.show_on_status_page = show
        await self._session.commit()
        await self._session.refresh(monitor)
        return MonitorVisibilityRead(
            id=monitor.id, name=monitor.name, show_on_status_page=monitor.show_on_status_page
        )

    @staticmethod
    def _validate_slug(slug: str) -> None:
        if SLUG_PATTERN.fullmatch(slug) is None:
            raise ValidationFailedError(INVALID_SLUG)
        if slug in RESERVED_SLUGS:
            raise ValidationFailedError(RESERVED_SLUG)
