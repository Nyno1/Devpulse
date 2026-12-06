from datetime import datetime

from sqlalchemy import Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, Monitor, MonitorCheck, User


class PublicStatusRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_user_by_slug(self, slug: str) -> User | None:
        stmt: Select[tuple[User]] = select(User).where(
            User.status_slug == slug, User.is_active.is_(True)
        )
        return await self._session.scalar(stmt)

    async def visible_monitors(self, user_id: int) -> list[Monitor]:
        stmt = (
            select(Monitor)
            .where(Monitor.user_id == user_id, Monitor.show_on_status_page.is_(True))
            .order_by(Monitor.name, Monitor.id)
        )
        return list((await self._session.scalars(stmt)).all())

    async def uptime_since(self, monitor_ids: list[int], since: datetime) -> dict[int, tuple[int, int]]:
        """Mengembalikan {monitor_id: (total_cek, cek_berhasil)} sejak waktu tertentu."""
        if not monitor_ids:
            return {}
        stmt = (
            select(
                MonitorCheck.monitor_id,
                func.count(MonitorCheck.id),
                func.sum(case((MonitorCheck.is_success.is_(True), 1), else_=0)),
            )
            .where(MonitorCheck.monitor_id.in_(monitor_ids), MonitorCheck.checked_at >= since)
            .group_by(MonitorCheck.monitor_id)
        )
        rows = (await self._session.execute(stmt)).all()
        return {monitor_id: (int(total), int(ok or 0)) for monitor_id, total, ok in rows}

    async def open_incidents(self, monitor_ids: list[int]) -> list[tuple[str, datetime]]:
        if not monitor_ids:
            return []
        stmt = (
            select(Monitor.name, Incident.started_at)
            .join(Incident, Incident.monitor_id == Monitor.id)
            .where(Incident.monitor_id.in_(monitor_ids), Incident.resolved_at.is_(None))
            .order_by(Incident.started_at.desc())
        )
        return [(name, started) for name, started in (await self._session.execute(stmt)).all()]
