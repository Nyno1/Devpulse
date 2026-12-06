from collections.abc import AsyncIterator

from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.main import app


async def test_health_ok(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}


async def test_health_returns_503_without_leaking_details_when_db_down() -> None:
    class BrokenSession:
        async def execute(self, *_: object, **__: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("secret-host:5432 refused"))

    async def _broken_db() -> AsyncIterator[AsyncSession]:
        yield BrokenSession()  # type: ignore[misc]

    app.dependency_overrides[get_db] = _broken_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "down"}
    assert "secret-host" not in response.text
