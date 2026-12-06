from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.models import Monitor
from app.models.enums import MonitorStatus
from app.routers.deps import CurrentUser, MonitorCheckServiceDep, MonitorServiceDep
from app.schemas.monitor import MonitorCreate, MonitorPage, MonitorRead, MonitorUpdate
from app.schemas.monitor_check import CheckRunRead, MonitorCheckPage, MonitorCheckRead

router = APIRouter(prefix="/monitors", tags=["monitors"])

# Batas atas = nilai maksimum INTEGER di PostgreSQL. Tanpa ini, ID seperti 99999999999
# lolos validasi FastAPI lalu membuat database error (500) alih-alih 422.
MonitorId = Annotated[int, Path(ge=1, le=2_147_483_647, description="ID monitor")]
_CHECK_LIMIT = get_settings().manual_check_rate_limit_per_minute

@router.post("", response_model=MonitorRead, status_code=201, summary="Buat monitor")
async def create_monitor(
    data: MonitorCreate, user: CurrentUser, service: MonitorServiceDep
) -> Monitor:
    return await service.create(user, data)


@router.get("", response_model=MonitorPage, summary="Daftar monitor milik saya")
async def list_monitors(
    user: CurrentUser,
    service: MonitorServiceDep,
    status: MonitorStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> MonitorPage:
    items, total = await service.list(user, status=status, limit=limit, offset=offset)
    return MonitorPage(
        items=[MonitorRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{monitor_id}", response_model=MonitorRead, summary="Detail monitor")
async def get_monitor(
    monitor_id: MonitorId, user: CurrentUser, service: MonitorServiceDep
) -> Monitor:
    return await service.get(user, monitor_id)


@router.patch("/{monitor_id}", response_model=MonitorRead, summary="Ubah sebagian field monitor")
async def update_monitor(
    monitor_id: MonitorId,
    data: MonitorUpdate,
    user: CurrentUser,
    service: MonitorServiceDep,
) -> Monitor:
    return await service.update(user, monitor_id, data)


@router.delete("/{monitor_id}", status_code=204, summary="Hapus monitor")
async def delete_monitor(
    monitor_id: MonitorId, user: CurrentUser, service: MonitorServiceDep
) -> Response:
    await service.delete(user, monitor_id)
    return Response(status_code=204)


@router.post("/{monitor_id}/enable", response_model=MonitorRead, summary="Aktifkan monitoring")
async def enable_monitor(
    monitor_id: MonitorId, user: CurrentUser, service: MonitorServiceDep
) -> Monitor:
    return await service.set_status(user, monitor_id, MonitorStatus.ACTIVE)


@router.post("/{monitor_id}/disable", response_model=MonitorRead, summary="Jeda monitoring")
async def disable_monitor(
    monitor_id: MonitorId, user: CurrentUser, service: MonitorServiceDep
) -> Monitor:
    return await service.set_status(user, monitor_id, MonitorStatus.PAUSED)

@router.post(
    "/{monitor_id}/check",
    response_model=CheckRunRead,
    summary="Jalankan pengecekan sekarang",
    dependencies=[Depends(rate_limit("manual_check", _CHECK_LIMIT))],
)
async def check_monitor(
    monitor_id: MonitorId, user: CurrentUser, service: MonitorCheckServiceDep
) -> CheckRunRead:
    outcome = await service.run_and_record(user, monitor_id)
    return CheckRunRead(
        check=MonitorCheckRead.model_validate(outcome.check),
        previous_state=outcome.previous_state,
        new_state=outcome.new_state,
        state_changed=outcome.state_changed,
    )


@router.get(
    "/{monitor_id}/checks",
    response_model=MonitorCheckPage,
    summary="Riwayat pengecekan (terbaru dulu)",
)
async def list_checks(
    monitor_id: MonitorId,
    user: CurrentUser,
    service: MonitorCheckServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> MonitorCheckPage:
    items, total = await service.history(user, monitor_id, limit=limit, offset=offset)
    return MonitorCheckPage(
        items=[MonitorCheckRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
