import enum
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models import Incident, User
from app.models.enums import HealthState
from app.repositories.incident import IncidentRepository
from app.schemas.incident import IncidentStatus

NOT_FOUND = "Incident tidak ditemukan"
DEFAULT_CAUSE = "Pengecekan gagal"
MAX_CAUSE_LENGTH = 500

class IncidentEventKind(enum.StrEnum):
    OPENED = "opened"
    RESOLVED = "resolved"


@dataclass(frozen=True)
class IncidentEvent:
    kind: IncidentEventKind
    incident: Incident


class IncidentService:
    """Mengikuti perubahan status monitor. Hanya flush: commit dilakukan oleh pemanggil,
    supaya incident, riwayat pengecekan, dan status monitor tersimpan dalam satu transaksi."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._incidents = IncidentRepository(session)

    async def record_transition(
        self,
        monitor_id: int,
        previous: HealthState,
        new: HealthState,
        *,
        at: datetime,
        cause: str | None,
    ) -> IncidentEvent | None:
        if new == HealthState.DOWN and previous != HealthState.DOWN:
            incident = await self._incidents.open_incident(
                monitor_id,
                started_at=at,
                cause=(cause or DEFAULT_CAUSE)[:MAX_CAUSE_LENGTH],
            )
            if incident is None:  # pengecekan lain sudah membukanya lebih dulu
                return None
            return IncidentEvent(IncidentEventKind.OPENED, incident)

        if new == HealthState.UP and previous == HealthState.DOWN:
            incident = await self._incidents.get_open_for_update(monitor_id)
            if incident is None:  # pengecekan lain sudah menutupnya
                return None
            # max(): dua pengecekan bersamaan bisa selesai tidak berurutan, sedangkan
            # constraint database mewajibkan resolved_at >= started_at.
            resolved_at = max(at, incident.started_at)
            incident.resolved_at = resolved_at
            incident.duration_seconds = int((resolved_at - incident.started_at).total_seconds())
            await self._session.flush()
            return IncidentEvent(IncidentEventKind.RESOLVED, incident)

        return None

    async def list(
            self,
            user: User,
            *,
            monitor_id: int | None = None,
            status: IncidentStatus | None = None,
            limit: int = 20,
            offset: int = 0,
        ) -> tuple[list[Incident], int]:
            is_open = None if status is None else status is IncidentStatus.OPEN
            return await self._incidents.list_for_user(
                user.id, monitor_id=monitor_id, is_open=is_open, limit=limit, offset=offset
            )

    async def get(self, user: User, incident_id: int) -> Incident:
            incident = await self._incidents.get_for_user(incident_id, user.id)
            if incident is None:
                raise NotFoundError(NOT_FOUND)  # sama untuk "tidak ada" dan "bukan milikmu"
            return incident
