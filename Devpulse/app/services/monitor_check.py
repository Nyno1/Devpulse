from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.models import Monitor, MonitorCheck, User
from app.models.enums import HealthState, MonitorStatus
from app.repositories.monitor import MonitorRepository
from app.repositories.monitor_check import MonitorCheckRepository
from app.services.health_checker import CheckResult, run_check
from app.services.incident import IncidentEvent, IncidentService
from app.services.monitor import NOT_FOUND
from app.services.notification import NotificationService
from app.utils.time import utcnow

Checker = Callable[..., Awaitable[CheckResult]]


class MonitorNotRunnableError(Exception):
    """Monitor tidak boleh dicek otomatis (sedang dijeda)."""


@dataclass(frozen=True)
class CheckOutcome:
    check: MonitorCheck
    previous_state: HealthState
    new_state: HealthState
    incident_event: IncidentEvent | None = None

    @property
    def state_changed(self) -> bool:
        return self.previous_state != self.new_state


class MonitorCheckService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        checker: Checker = run_check,
        allow_private: bool | None = None,
    ) -> None:
        self._session = session
        self._monitors = MonitorRepository(session)
        self._checks = MonitorCheckRepository(session)
        self._incidents = IncidentService(session)
        self._notifications = NotificationService(session)
        self._checker = checker  # bisa diganti di test agar tidak butuh jaringan
        self._allow_private = (
            get_settings().allow_private_targets if allow_private is None else allow_private
        )

    async def run_and_record(self, user: User, monitor_id: int) -> CheckOutcome:
        """Pengecekan manual oleh pemilik monitor (boleh pada monitor yang dijeda)."""
        return await self._execute(monitor_id, user.id, only_active=False)

    async def run_scheduled(self, monitor_id: int) -> CheckOutcome | None:
        """Pengecekan otomatis oleh worker. None kalau monitor sudah dihapus atau dijeda."""
        try:
            return await self._execute(monitor_id, None, only_active=True)
        except (NotFoundError, MonitorNotRunnableError):
            return None

    async def history(
        self, user: User, monitor_id: int, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[MonitorCheck], int]:
        await self._load(monitor_id, user.id)
        return await self._checks.list_for_monitor(monitor_id, limit=limit, offset=offset)

    async def _execute(
        self, monitor_id: int, user_id: int | None, *, only_active: bool
    ) -> CheckOutcome:
        monitor = await self._load(monitor_id, user_id)
        if only_active and monitor.status != MonitorStatus.ACTIVE:
            raise MonitorNotRunnableError
        target = {
            "url": monitor.url,
            "method": monitor.http_method.value,
            "headers": dict(monitor.headers) if monitor.headers else None,
            "timeout_seconds": monitor.timeout_seconds,
            "expected_status_code": monitor.expected_status_code,
            "allow_private": self._allow_private,
        }

        # Tutup transaksi baca: koneksi database tidak boleh tertahan selama request jaringan.
        await self._session.commit()
        result = await self._checker(**target)
        checked_at = utcnow()

        # Monitor mungkin dihapus/diubah selama pengecekan berjalan: baca ulang yang terbaru.
        monitor = await self._load(monitor_id, user_id, refresh=True)
        previous_state = monitor.health_state
        new_state = HealthState.UP if result.is_success else HealthState.DOWN

        check = MonitorCheck(
            monitor_id=monitor.id,
            checked_at=checked_at,
            status_code=result.status_code,
            response_time_ms=result.response_time_ms,
            is_success=result.is_success,
            error_message=result.error_message,
        )
        monitor.health_state = new_state
        monitor.last_checked_at = checked_at
        await self._checks.add(check)

        event = await self._incidents.record_transition(
            monitor.id, previous_state, new_state, at=checked_at, cause=result.error_message
        )
        if event is not None:
            await self._notifications.record_incident_event(
                user_id=monitor.user_id,
                monitor_name=monitor.name,
                monitor_url=monitor.url,
                event=event,
            )

        # Satu transaksi: hasil pengecekan, status, incident, dan notifikasi tersimpan bersamaan.
        await self._session.commit()
        await self._session.refresh(check)
        if event is not None:
            await self._session.refresh(event.incident)
        return CheckOutcome(
            check=check,
            previous_state=previous_state,
            new_state=new_state,
            incident_event=event,
        )

    async def _load(
        self, monitor_id: int, user_id: int | None, *, refresh: bool = False
    ) -> Monitor:
        """user_id None = jalur internal (worker) tanpa pemeriksaan kepemilikan."""
        if user_id is None:
            monitor = await self._monitors.get(monitor_id, refresh=refresh)
        else:
            monitor = await self._monitors.get_for_user(monitor_id, user_id, refresh=refresh)
        if monitor is None:
            raise NotFoundError(NOT_FOUND)
        return monitor
