from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MonitorCheck


class MonitorCheckRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, check: MonitorCheck) -> MonitorCheck:
        self._session.add(check)
        await self._session.flush()
        return check

    async def list_for_monitor(
        self, monitor_id: int, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[MonitorCheck], int]:
        total = await self._session.scalar(
            select(func.count()).select_from(MonitorCheck).where(MonitorCheck.monitor_id == monitor_id)
        )
        rows = await self._session.scalars(
            select(MonitorCheck)
            .where(MonitorCheck.monitor_id == monitor_id)
            .order_by(MonitorCheck.checked_at.desc(), MonitorCheck.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(rows.all()), total or 0
