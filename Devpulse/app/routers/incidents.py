from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.models import Incident
from app.routers.deps import CurrentUser, IncidentServiceDep
from app.schemas.incident import IncidentPage, IncidentRead, IncidentStatus

router = APIRouter(prefix="/incidents", tags=["incidents"])

IncidentId = Annotated[int, Path(ge=1, le=2_147_483_647, description="ID incident")]
MonitorIdFilter = Annotated[int | None, Query(ge=1, le=2_147_483_647)]


@router.get("", response_model=IncidentPage, summary="Daftar incident milik saya")
async def list_incidents(
    user: CurrentUser,
    service: IncidentServiceDep,
    monitor_id: MonitorIdFilter = None,
    status: IncidentStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> IncidentPage:
    items, total = await service.list(
        user, monitor_id=monitor_id, status=status, limit=limit, offset=offset
    )
    return IncidentPage(
        items=[IncidentRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{incident_id}", response_model=IncidentRead, summary="Detail incident")
async def get_incident(
    incident_id: IncidentId, user: CurrentUser, service: IncidentServiceDep
) -> Incident:
    return await service.get(user, incident_id)
