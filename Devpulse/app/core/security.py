import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.utils.time import utcnow

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return _hasher.verify(hashed_password, password)
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(hashed_password: str) -> bool:
    return _hasher.check_needs_rehash(hashed_password)


# --------------------------------------------------------------------- JWT

INVALID_TOKEN = "Token tidak valid atau sudah kedaluwarsa"
_REQUIRED_CLAIMS = ["exp", "iat", "sub", "jti"]


@dataclass(frozen=True)
class TokenPayload:
    user_id: int
    jti: str
    expires_at: datetime


def access_token_expires_in() -> int:
    """Umur access token dalam detik."""
    return get_settings().access_token_expire_minutes * 60


def create_access_token(user_id: int, *, now: datetime | None = None) -> str:
    settings = get_settings()
    issued_at = now or utcnow()
    payload = {
        "sub": str(user_id),  # standar JWT: sub berupa string
        "jti": uuid.uuid4().hex,
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(
        payload, settings.secret_key.get_secret_value(), algorithm=settings.jwt_algorithm
    )


def decode_access_token(token: str) -> TokenPayload:
    """Verifikasi token. Semua kegagalan menjadi satu AuthenticationError yang sama."""
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],  # daftar eksplisit: tolak alg lain
            options={"require": _REQUIRED_CLAIMS},
        )
        return TokenPayload(
            user_id=int(claims["sub"]),
            jti=str(claims["jti"]),
            expires_at=datetime.fromtimestamp(claims["exp"], UTC),
        )
    except (jwt.PyJWTError, ValueError, TypeError):
        raise AuthenticationError(INVALID_TOKEN) from None
