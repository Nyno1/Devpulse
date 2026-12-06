from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Interval, func, literal_column, or_, select

from datetime import datetime
from app.models import Monitor
from app.models.enums import MonitorStatus


class MonitorRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_for_user(
        self, monitor_id: int, user_id: int, *, refresh: bool = False
        ) -> Monitor | None:
            """Hanya mengembalikan monitor kalau memang milik user_id.

            refresh=True memaksa atribut objek yang sudah ada di session ikut dimuat ulang
            dari database (dipakai kalau datanya mungkin berubah sejak dibaca).
            """
            stmt = select(Monitor).where(Monitor.id == monitor_id, Monitor.user_id == user_id)
            if refresh:
                stmt = stmt.execution_options(populate_existing=True)
            return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get(self, monitor_id: int, *, refresh: bool = False) -> Monitor | None:
        """Tanpa pemeriksaan kepemilikan. Hanya untuk proses internal (worker), jangan dipakai di router."""
        stmt = select(Monitor).where(Monitor.id == monitor_id)
        if refresh:
            stmt = stmt.execution_options(populate_existing=True)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def name_exists(self, user_id: int, name: str, exclude_id: int | None = None) -> bool:
        stmt = select(Monitor.id).where(Monitor.user_id == user_id, Monitor.name == name)
        if exclude_id is not None:
            stmt = stmt.where(Monitor.id != exclude_id)
        return (await self._session.execute(stmt.limit(1))).first() is not None

    async def list_for_user(
        self,
        user_id: int,
        *,
        status: MonitorStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Monitor], int]:
        conditions = [Monitor.user_id == user_id]
        if status is not None:
            conditions.append(Monitor.status == status)

        total = await self._session.scalar(
            select(func.count()).select_from(Monitor).where(*conditions)
        )
        rows = await self._session.scalars(
            select(Monitor)
            .where(*conditions)
            # id sebagai penentu urutan kedua: urutan jadi deterministik walau created_at sama
            .order_by(Monitor.created_at.desc(), Monitor.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(rows.all()), total or 0

    async def add(self, monitor: Monitor) -> Monitor:
        self._session.add(monitor)
        await self._session.flush()
        return monitor

    async def delete(self, monitor: Monitor) -> None:
        await self._session.delete(monitor)
        await self._session.flush()

    async def list_due(self, now: datetime, *, limit: int) -> list[Monitor]:
        """Monitor aktif yang harus dicek sekarang, dari yang paling lama menunggu.

        Lintas semua user: hanya dipakai scheduler (proses internal), bukan router.
        """
        next_check_at = Monitor.last_checked_at + Monitor.check_interval_seconds * literal_column(
            "interval '1 second'", type_=Interval
        )
        stmt = (
            select(Monitor)
            .where(
                Monitor.status == MonitorStatus.ACTIVE,
                or_(Monitor.last_checked_at.is_(None), next_check_at <= now),
            )
            .order_by(Monitor.last_checked_at.asc().nulls_first(), Monitor.id)
            .limit(limit)
        )
        return list((await self._session.scalars(stmt)).all())
