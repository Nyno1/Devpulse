import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    register_exception_handlers,
)


def _make_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/conflict")
    async def conflict() -> None:
        raise ConflictError("Sudah ada")

    @app.get("/unauthorized")
    async def unauthorized() -> None:
        raise AuthenticationError()

    @app.get("/forbidden")
    async def forbidden() -> None:
        raise PermissionDeniedError()

    @app.get("/missing")
    async def missing() -> None:
        raise NotFoundError()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret-internal-detail")

    return app


@pytest.fixture
async def http() -> AsyncClient:
    # raise_app_exceptions=False: biarkan handler menjawab, seperti server sungguhan.
    transport = ASGITransport(app=_make_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/conflict", 409, "conflict"),
        ("/unauthorized", 401, "authentication_failed"),
        ("/forbidden", 403, "forbidden"),
        ("/missing", 404, "not_found"),
    ],
)
async def test_app_errors_use_consistent_format(
    http: AsyncClient, path: str, status: int, code: str
) -> None:
    response = await http.get(path)

    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


async def test_401_includes_www_authenticate_header(http: AsyncClient) -> None:
    response = await http.get("/unauthorized")

    assert response.headers["www-authenticate"] == "Bearer"


async def test_unexpected_error_returns_generic_500_without_details(http: AsyncClient) -> None:
    response = await http.get("/boom")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret-internal-detail" not in response.text
