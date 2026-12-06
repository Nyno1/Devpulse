from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.routers.deps import AnalyticsServiceDep, CurrentUser
from app.schemas.analytics import AnalyticsPeriod, MonitorAnalytics, MonitorTimeseries

router = APIRouter(prefix="/monitors", tags=["analytics"])

MonitorId = Annotated[int, Path(ge=1, le=2_147_483_647, description="ID monitor")]
Period = Annotated[AnalyticsPeriod, Query(description="Rentang waktu: 24h, 7d, atau 30d")]


@router.get(
    "/{monitor_id}/analytics",
    response_model=MonitorAnalytics,
    summary="Ringkasan uptime, waktu respons, dan incident",
)
async def get_analytics(
    monitor_id: MonitorId,
    user: CurrentUser,
    service: AnalyticsServiceDep,
    period: Period = AnalyticsPeriod.DAY,
) -> MonitorAnalytics:
    return await service.summary(user, monitor_id, period)


@router.get(
    "/{monitor_id}/analytics/timeseries",
    response_model=MonitorTimeseries,
    summary="Data grafik: uptime dan waktu respons per bucket",
)
async def get_timeseries(
    monitor_id: MonitorId,
    user: CurrentUser,
    service: AnalyticsServiceDep,
    period: Period = AnalyticsPeriod.DAY,
) -> MonitorTimeseries:
    return await service.timeseries(user, monitor_id, period)
