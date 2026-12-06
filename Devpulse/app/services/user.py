from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import (
    access_token_expires_in,
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.models import User
from app.repositories.user import UserRepository
from app.schemas.token import Token
from app.schemas.user import UserCreate

INVALID_CREDENTIALS = "Email atau password salah"

# Dipakai agar waktu respons login tetap mirip walau email tidak terdaftar.
_DUMMY_HASH = hash_password("dummy-password-for-timing-only")


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._users = UserRepository(session)

    async def register(self, data: UserCreate) -> User:
        if await self._users.get_by_email(data.email) is not None:
            raise ConflictError("Email sudah terdaftar")

        user = User(
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
        )
        try:
            await self._users.add(user)
            await self._session.commit()
        except IntegrityError:
            # Dua request dengan email sama masuk bersamaan: pengecekan di atas
            # lolos untuk keduanya, tapi constraint UNIQUE di database menolak yang kedua.
            await self._session.rollback()
            raise ConflictError("Email sudah terdaftar") from None
        return user

    async def authenticate(self, email: str, password: str) -> User:
        user = await self._users.get_by_email(email)
        if user is None:
            verify_password(password, _DUMMY_HASH)
            raise AuthenticationError(INVALID_CREDENTIALS)

        if not verify_password(password, user.hashed_password) or not user.is_active:
            raise AuthenticationError(INVALID_CREDENTIALS)

        if password_needs_rehash(user.hashed_password):
            user.hashed_password = hash_password(password)
            await self._session.commit()
        return user

    async def login(self, email: str, password: str) -> Token:
        user = await self.authenticate(email, password)
        return Token(
            access_token=create_access_token(user.id),
            expires_in=access_token_expires_in(),
        )

    async def get_by_id(self, user_id: int) -> User | None:
        return await self._users.get_by_id(user_id)
