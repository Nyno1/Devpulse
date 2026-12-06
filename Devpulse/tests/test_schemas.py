import pytest
from pydantic import ValidationError

from app.models import User
from app.schemas.user import UserCreate, UserLogin, UserRead


def test_user_create_normalizes_email_and_name() -> None:
    data = UserCreate(email="  Akram@Example.COM ", password="rahasia123", full_name="  Akram  ")

    assert data.email == "akram@example.com"
    assert data.full_name == "Akram"


@pytest.mark.parametrize(
    "password",
    ["short1", "hanyahuruf", "12345678", "a" * 129 + "1"],
)
def test_user_create_rejects_weak_or_oversized_password(password: str) -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="a@example.com", password=password, full_name="A")


@pytest.mark.parametrize("email", ["bukan-email", "a@", "@example.com", ""])
def test_user_create_rejects_invalid_email(email: str) -> None:
    with pytest.raises(ValidationError):
        UserCreate(email=email, password="rahasia123", full_name="A")


def test_user_create_rejects_blank_name() -> None:
    with pytest.raises(ValidationError):
        UserCreate(email="a@example.com", password="rahasia123", full_name="   ")


def test_user_login_normalizes_email() -> None:
    assert UserLogin(email="A@Example.com", password="x").email == "a@example.com"


def test_user_read_never_exposes_password_hash() -> None:
    assert "hashed_password" not in UserRead.model_fields


def test_user_read_builds_from_orm_object() -> None:
    from datetime import UTC, datetime

    user = User(
        id=1,
        email="a@example.com",
        hashed_password="secret-hash",
        full_name="A",
        is_active=True,
        created_at=datetime.now(UTC),
    )
    dumped = UserRead.model_validate(user).model_dump()

    assert dumped["email"] == "a@example.com"
    assert "hashed_password" not in dumped
