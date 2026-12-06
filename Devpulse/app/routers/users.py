from fastapi import APIRouter

from app.models import User
from app.routers.deps import CurrentUser
from app.schemas.user import UserRead

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead, summary="Profil user yang sedang login")
async def read_me(user: CurrentUser) -> User:
    return user
