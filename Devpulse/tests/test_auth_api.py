
from collections.abc import AsyncIterator

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from httpx import AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.redis import get_redis
from app.main import app
from app.models import User

BASE = "/api/v1"


@pytest.fixture
async def api(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """Klien HTTP dengan Redis palsu, supaya test tidak menyentuh Redis sungguhan."""
    fake = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake
    yield client
    app.dependency_overrides.pop(get_redis, None)
    await fake.aclose()


async def _register(
    api: AsyncClient, email: str = "akram@example.com", password: str = "rahasia123"
):
    return await api.post(
        f"{BASE}/auth/register",
        json={"email": email, "password": password, "full_name": "Akram"},
    )


async def _token(
    api: AsyncClient, email: str = "akram@example.com", password: str = "rahasia123"
) -> str:
    await _register(api, email, password)
    response = await api.post(f"{BASE}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- register


async def test_register_returns_201_without_sensitive_fields(api: AsyncClient) -> None:
    response = await _register(api, email="Akram@Example.COM")

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "akram@example.com"
    assert body["is_active"] is True
    assert "password" not in body
    assert "hashed_password" not in body


async def test_register_duplicate_email_returns_409(api: AsyncClient) -> None:
    await _register(api)

    response = await _register(api)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_register_weak_password_returns_422(api: AsyncClient) -> None:
    response = await _register(api, password="pendek")

    assert response.status_code == 422


# ------------------------------------------------------------------- login


async def test_login_returns_bearer_token(api: AsyncClient) -> None:
    await _register(api)

    response = await api.post(
        f"{BASE}/auth/login", json={"email": "akram@example.com", "password": "rahasia123"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["access_token"]


async def test_login_failures_are_indistinguishable(api: AsyncClient) -> None:
    await _register(api)

    wrong_password = await api.post(
        f"{BASE}/auth/login", json={"email": "akram@example.com", "password": "salah12345"}
    )
    unknown_email = await api.post(
        f"{BASE}/auth/login", json={"email": "tidak-ada@example.com", "password": "rahasia123"}
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


# ---------------------------------------------------------------- /users/me


async def test_me_returns_profile_for_valid_token(api: AsyncClient) -> None:
    token = await _token(api)

    response = await api.get(f"{BASE}/users/me", headers=_bearer(token))

    assert response.status_code == 200
    assert response.json()["email"] == "akram@example.com"


async def test_me_without_token_returns_401(api: AsyncClient) -> None:
    response = await api.get(f"{BASE}/users/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "authentication_failed"


@pytest.mark.parametrize("token", ["ngawur", "a.b.c", ""])
async def test_me_with_invalid_token_returns_401(api: AsyncClient, token: str) -> None:
    response = await api.get(f"{BASE}/users/me", headers=_bearer(token))

    assert response.status_code == 401


async def test_me_rejects_token_of_deactivated_user(
    api: AsyncClient, db_session: AsyncSession
) -> None:
    token = await _token(api)
    me = await api.get(f"{BASE}/users/me", headers=_bearer(token))
    stored = await db_session.get(User, me.json()["id"])
    assert stored is not None
    stored.is_active = False
    await db_session.commit()

    response = await api.get(f"{BASE}/users/me", headers=_bearer(token))

    assert response.status_code == 401


# ------------------------------------------------------------------ logout


async def test_logout_revokes_the_token(api: AsyncClient) -> None:
    token = await _token(api)
    assert (await api.get(f"{BASE}/users/me", headers=_bearer(token))).status_code == 200

    logout = await api.post(f"{BASE}/auth/logout", headers=_bearer(token))

    assert logout.status_code == 204
    assert (await api.get(f"{BASE}/users/me", headers=_bearer(token))).status_code == 401


async def test_logout_only_revokes_that_token(api: AsyncClient) -> None:
    first = await _token(api)
    second = (
        await api.post(
            f"{BASE}/auth/login", json={"email": "akram@example.com", "password": "rahasia123"}
        )
    ).json()["access_token"]

    await api.post(f"{BASE}/auth/logout", headers=_bearer(first))

    assert (await api.get(f"{BASE}/users/me", headers=_bearer(first))).status_code == 401
    assert (await api.get(f"{BASE}/users/me", headers=_bearer(second))).status_code == 200


async def test_logout_without_token_returns_401(api: AsyncClient) -> None:
    response = await api.post(f"{BASE}/auth/logout")

    assert response.status_code == 401


# --------------------------------------------------------------- redis down


async def test_redis_outage_fails_closed_with_503(api: AsyncClient) -> None:
    token = await _token(api)

    class BrokenRedis:
        async def exists(self, *_: object, **__: object) -> int:
            raise RedisConnectionError("secret-redis-host down")

        async def set(self, *_: object, **__: object) -> None:
            raise RedisConnectionError("secret-redis-host down")

        def pipeline(self, *_: object, **__: object) -> None:
            raise RedisConnectionError("secret-redis-host down")

    app.dependency_overrides[get_redis] = lambda: BrokenRedis()

    me = await api.get(f"{BASE}/users/me", headers=_bearer(token))
    logout = await api.post(f"{BASE}/auth/logout", headers=_bearer(token))

    assert me.status_code == 503
    assert logout.status_code == 503
    assert me.json()["error"]["code"] == "service_unavailable"
    assert "secret-redis-host" not in me.text


# -------------------------------------------------------------- rate limit


async def test_login_is_rate_limited(api: AsyncClient) -> None:
    payload = {"email": "tidak-ada@example.com", "password": "rahasia123"}
    limit = get_settings().auth_rate_limit_per_minute

    for _ in range(limit):
        assert (await api.post(f"{BASE}/auth/login", json=payload)).status_code == 401
    blocked = await api.post(f"{BASE}/auth/login", json=payload)

    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers["retry-after"]) > 0


async def test_register_is_rate_limited(api: AsyncClient) -> None:
    limit = get_settings().auth_rate_limit_per_minute

    for i in range(limit):
        assert (await _register(api, email=f"user{i}@example.com")).status_code == 201
    blocked = await _register(api, email="lebih@example.com")

    assert blocked.status_code == 429


async def test_login_and_register_have_separate_limits(api: AsyncClient) -> None:
    payload = {"email": "tidak-ada@example.com", "password": "rahasia123"}
    for _ in range(get_settings().auth_rate_limit_per_minute + 1):
        await api.post(f"{BASE}/auth/login", json=payload)

    response = await _register(api)

    assert response.status_code == 201


async def test_rate_limiter_fails_open_when_redis_is_down(api: AsyncClient) -> None:
    await _register(api)

    class BrokenRedis:
        def pipeline(self, *_: object, **__: object) -> None:
            raise RedisConnectionError("redis down")

    app.dependency_overrides[get_redis] = lambda: BrokenRedis()
    response = await api.post(
        f"{BASE}/auth/login", json={"email": "akram@example.com", "password": "rahasia123"}
    )

    assert response.status_code == 200
