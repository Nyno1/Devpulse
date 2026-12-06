from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.repositories.public_status import PublicStatusRepository
from app.schemas.public_status import (
    PublicMonitorStatus,
    PublicOpenIncident,
    PublicStatusPage,
)

UPTIME_WINDOW = timedelta(hours=24)
PAGE_NOT_FOUND = "Halaman status tidak ditemukan"


class PublicStatusService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = PublicStatusRepository(session)

    async def get_page(self, slug: str) -> PublicStatusPage:
        user = await self._repo.find_user_by_slug(slug)
        if user is None:
            raise NotFoundError(PAGE_NOT_FOUND)  # sama untuk slug salah dan user nonaktif

        monitors = await self._repo.visible_monitors(user.id)
        ids = [m.id for m in monitors]
        since = datetime.now(UTC) - UPTIME_WINDOW
        stats = await self._repo.uptime_since(ids, since)
        incidents = await self._repo.open_incidents(ids)

        return PublicStatusPage(
            slug=slug,
            monitors=[
                PublicMonitorStatus(
                    name=m.name,
                    health_state=m.health_state,
                    uptime_24h_percent=_uptime(stats.get(m.id)),
                    last_checked_at=m.last_checked_at,
                )
                for m in monitors
            ],
            open_incidents=[
                PublicOpenIncident(monitor_name=name, started_at=started)
                for name, started in incidents
            ],
        )


def _uptime(stat: tuple[int, int] | None) -> float | None:
    if stat is None:
        return None
    total, ok = stat
    if total == 0:
        return None
    return round(ok * 100 / total, 2)
