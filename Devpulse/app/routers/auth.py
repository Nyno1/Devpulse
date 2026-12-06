from fastapi import APIRouter, Depends, Response

from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.models import User
from app.routers.deps import BlocklistDep, TokenPayloadDep, UserServiceDep
from app.schemas.token import Token
from app.schemas.user import UserCreate, UserLogin, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])

_AUTH_LIMIT = get_settings().auth_rate_limit_per_minute


@router.post(
    "/register",
    response_model=UserRead,
    status_code=201,
    summary="Daftar akun baru",
    dependencies=[Depends(rate_limit("register", _AUTH_LIMIT))],
)
async def register(data: UserCreate, service: UserServiceDep) -> User:
    return await service.register(data)


@router.post(
    "/login",
    response_model=Token,
    summary="Login dan dapatkan access token",
    dependencies=[Depends(rate_limit("login", _AUTH_LIMIT))],
)
async def login(data: UserLogin, service: UserServiceDep) -> Token:
    return await service.login(data.email, data.password)


@router.post("/logout", status_code=204, summary="Logout (token dibatalkan)")
async def logout(payload: TokenPayloadDep, blocklist: BlocklistDep) -> Response:
    await blocklist.block(payload.jti, payload.expires_at)
    return Response(status_code=204)
