from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, Monitor


class IncidentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def open_incident(
        self, monitor_id: int, *, started_at: datetime, cause: str | None
    ) -> Incident | None:
        """Buka incident baru. None kalau monitor ini sudah punya incident terbuka.

        ON CONFLICT pada unique index parsial membuat race antar dua pengecekan aman:
        yang kalah tidak error, hanya tidak membuat apa-apa.
        """
        stmt = (
            insert(Incident.__table__)
            .values(monitor_id=monitor_id, started_at=started_at, cause=cause)
            .on_conflict_do_nothing(
                index_elements=["monitor_id"], index_where=text("resolved_at IS NULL")
            )
            .returning(Incident.__table__.c.id)
        )
        incident_id = await self._session.scalar(stmt)
        if incident_id is None:
            return None
        return await self._session.get(Incident, incident_id)

    async def get_open_for_update(self, monitor_id: int) -> Incident | None:
        """Incident terbuka milik monitor, dikunci supaya hanya satu transaksi yang menutupnya."""
        stmt = (
            select(Incident)
            .where(Incident.monitor_id == monitor_id, Incident.resolved_at.is_(None))
            .with_for_update()
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_user(
            self,
            user_id: int,
            *,
            monitor_id: int | None = None,
            is_open: bool | None = None,
            limit: int = 20,
            offset: int = 0,
        ) -> tuple[list[Incident], int]:
            conditions = [Monitor.user_id == user_id]  # kepemilikan dijaga di SQL
            if monitor_id is not None:
                conditions.append(Incident.monitor_id == monitor_id)
            if is_open is not None:
                conditions.append(
                    Incident.resolved_at.is_(None) if is_open else Incident.resolved_at.is_not(None)
                )

            total = await self._session.scalar(
                select(func.count())
                .select_from(Incident)
                .join(Monitor, Monitor.id == Incident.monitor_id)
                .where(*conditions)
            )
            rows = await self._session.scalars(
                select(Incident)
                .join(Monitor, Monitor.id == Incident.monitor_id)
                .where(*conditions)
                .order_by(Incident.started_at.desc(), Incident.id.desc())
                .limit(limit)
                .offset(offset)
            )
            return list(rows.all()), total or 0

    async def get_for_user(self, incident_id: int, user_id: int) -> Incident | None:
            stmt = (
                select(Incident)
                .join(Monitor, Monitor.id == Incident.monitor_id)
                .where(Incident.id == incident_id, Monitor.user_id == user_id)
            )
            return (await self._session.execute(stmt)).scalar_one_or_none()
