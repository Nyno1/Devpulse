import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Monitor, User


async def _user(session: AsyncSession, email: str, slug: str | None = None) -> User:
    user = User(email=email, hashed_password="x", full_name="T", status_slug=slug)
    session.add(user)
    await session.flush()
    return user


async def test_monitor_is_hidden_from_status_page_by_default(db_session: AsyncSession) -> None:
    user = await _user(db_session, "a@example.com")
    monitor = Monitor(user_id=user.id, name="API", url="https://example.com")
    db_session.add(monitor)
    await db_session.flush()
    await db_session.refresh(monitor)

    assert monitor.show_on_status_page is False


@pytest.mark.parametrize("slug", ["akram", "my-team-2", "a", "x" * 63])
async def test_valid_slugs_are_accepted(db_session: AsyncSession, slug: str) -> None:
    await _user(db_session, "a@example.com", slug)


@pytest.mark.parametrize("slug", ["Akram", "-akram", "akram-", "ak ram", "a/b", "x" * 64])
async def test_invalid_slugs_are_rejected(db_session: AsyncSession, slug: str) -> None:
    with pytest.raises(DBAPIError):
        await _user(db_session, "a@example.com", slug)
        await db_session.flush()


async def test_slugs_are_unique(db_session: AsyncSession) -> None:
    await _user(db_session, "a@example.com", "akram")
    with pytest.raises(DBAPIError):
        await _user(db_session, "b@example.com", "akram")
        await db_session.flush()
