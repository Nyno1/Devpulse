from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import DateTime, extract, func, literal, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import BindParameter

from app.models import Incident, MonitorCheck


def _ts(value: datetime) -> BindParameter[datetime]:
    """Parameter bertipe timestamptz. Tanpa tipe eksplisit, asyncpg memperlakukan datetime
    di dalam argumen fungsi SQL sebagai TIMESTAMP tanpa zona waktu dan menolak datetime aware."""
    return literal(value, DateTime(timezone=True))


@dataclass(frozen=True)
class CheckStats:
    total: int
    successful: int
    avg_ms: float | None
    min_ms: float | None
    max_ms: float | None
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None


@dataclass(frozen=True)
class IncidentStats:
    count: int
    downtime_seconds: int


@dataclass(frozen=True)
class BucketStats:
    bucket_start: datetime
    total: int
    successful: int
    avg_ms: float | None


def _opt(value: object) -> float | None:
    return None if value is None else float(value)  # type: ignore[arg-type]


class AnalyticsRepository:
    """Query agregasi. Semua rentang waktu setengah terbuka: [start, end)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def check_stats(self, monitor_id: int, start: datetime, end: datetime) -> CheckStats:
        rt = MonitorCheck.response_time_ms
        stmt = select(
            func.count(),
            func.count().filter(MonitorCheck.is_success.is_(True)),
            func.avg(rt),
            func.min(rt),
            func.max(rt),
            func.percentile_cont(0.5).within_group(rt),
            func.percentile_cont(0.95).within_group(rt),
            func.percentile_cont(0.99).within_group(rt),
        ).where(
            MonitorCheck.monitor_id == monitor_id,
            MonitorCheck.checked_at >= start,
            MonitorCheck.checked_at < end,
        )
        row = (await self._session.execute(stmt)).one()
        return CheckStats(
            total=row[0],
            successful=row[1],
            avg_ms=_opt(row[2]),
            min_ms=_opt(row[3]),
            max_ms=_opt(row[4]),
            p50_ms=_opt(row[5]),
            p95_ms=_opt(row[6]),
            p99_ms=_opt(row[7]),
        )

    async def incident_stats(self, monitor_id: int, start: datetime, end: datetime) -> IncidentStats:
        """Incident yang beririsan dengan jendela waktu. Downtime dihitung hanya untuk bagian
        yang masuk jendela; incident yang masih terbuka dihitung sampai `end`."""
        overlap_end = func.least(
            func.coalesce(Incident.resolved_at, _ts(end)), _ts(end), type_=DateTime(timezone=True)
        )
        overlap_start = func.greatest(Incident.started_at, _ts(start), type_=DateTime(timezone=True))
        seconds = extract("epoch", overlap_end - overlap_start)
        stmt = select(func.count(), func.coalesce(func.sum(seconds), 0)).where(
            Incident.monitor_id == monitor_id,
            Incident.started_at < end,
            or_(Incident.resolved_at.is_(None), Incident.resolved_at > start),
        )
        count, downtime = (await self._session.execute(stmt)).one()
        return IncidentStats(count=count, downtime_seconds=int(round(float(downtime))))

    async def bucketed_checks(
        self, monitor_id: int, start: datetime, end: datetime, bucket_seconds: int
    ) -> list[BucketStats]:
        """Ringkasan per bucket. Hanya bucket yang punya data; gap diisi oleh service.

        date_bin membagi waktu menjadi bucket selebar `bucket_seconds` yang diratakan ke
        `start`, jadi batas bucket cocok dengan batas jendela (tidak seperti date_trunc).
        """
        bucket = func.date_bin(
            literal_column(f"interval '{int(bucket_seconds)} seconds'"),
            MonitorCheck.checked_at,
            _ts(start),
        ).label("bucket")
        stmt = (
            select(
                bucket,
                func.count(),
                func.count().filter(MonitorCheck.is_success.is_(True)),
                func.avg(MonitorCheck.response_time_ms),
            )
            .where(
                MonitorCheck.monitor_id == monitor_id,
                MonitorCheck.checked_at >= start,
                MonitorCheck.checked_at < end,
            )
            .group_by(bucket)
            .order_by(bucket)
        )
        rows = (await self._session.execute(stmt)).all()
        return [
            BucketStats(bucket_start=r[0], total=r[1], successful=r[2], avg_ms=_opt(r[3]))
            for r in rows
        ]
