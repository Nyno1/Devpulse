from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.routers.deps import PublicStatusServiceDep
from app.schemas.public_status import PublicStatusPage
# Import rate_limit dan konstanta limit sama persis seperti di app/routers/monitors.py
from app.core.rate_limit import rate_limit  # sesuaikan path jika berbeda

router = APIRouter(prefix="/public/status", tags=["public-status"])

_PUBLIC_LIMIT = 60  # per IP per menit

Slug = Annotated[
    str,
    Path(min_length=1, max_length=63, pattern=r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"),
]


@router.get(
    "/{slug}",
    response_model=PublicStatusPage,
    summary="Halaman status publik (tanpa login)",
    dependencies=[Depends(rate_limit("public_status", _PUBLIC_LIMIT))],
)
async def get_public_status(slug: Slug, service: PublicStatusServiceDep) -> PublicStatusPage:
    return await service.get_page(slug)
