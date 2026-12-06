import enum
from datetime import datetime, timedelta

from pydantic import BaseModel


class AnalyticsPeriod(enum.StrEnum):
    DAY = "24h"
    WEEK = "7d"
    MONTH = "30d"

    @property
    def duration(self) -> timedelta:
        return _DURATIONS[self]

    @property
    def bucket_seconds(self) -> int:
        """Lebar bucket untuk grafik: 24 titik (24h), 28 titik (7d), 30 titik (30d)."""
        return _BUCKET_SECONDS[self]


_DURATIONS = {
    AnalyticsPeriod.DAY: timedelta(hours=24),
    AnalyticsPeriod.WEEK: timedelta(days=7),
    AnalyticsPeriod.MONTH: timedelta(days=30),
}
_BUCKET_SECONDS = {
    AnalyticsPeriod.DAY: 3600,
    AnalyticsPeriod.WEEK: 6 * 3600,
    AnalyticsPeriod.MONTH: 24 * 3600,
}


class ResponseTimeStats(BaseModel):
    avg_ms: float | None
    min_ms: float | None
    max_ms: float | None
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None


class MonitorAnalytics(BaseModel):
    monitor_id: int
    period: AnalyticsPeriod
    window_start: datetime
    window_end: datetime
    total_checks: int
    successful_checks: int
    failed_checks: int
    uptime_percentage: float | None  # None kalau belum ada pengecekan di jendela ini
    response_time: ResponseTimeStats
    incident_count: int
    downtime_seconds: int


class TimeseriesPoint(BaseModel):
    bucket_start: datetime
    total_checks: int
    successful_checks: int
    uptime_percentage: float | None
    avg_response_time_ms: float | None


class MonitorTimeseries(BaseModel):
    monitor_id: int
    period: AnalyticsPeriod
    bucket_seconds: int
    points: list[TimeseriesPoint]
