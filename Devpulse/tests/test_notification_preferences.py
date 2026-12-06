import pytest
from httpx import AsyncClient

PREFS_URL = "/api/v1/notification-preferences"
PASSWORD = "rahasia123"

VALID_UPDATE = {
    "alert_level": "critical",
    "email_enabled": True,
    "push_enabled": False,
    "chat_enabled": False,
    "pager_enabled": False,
    "quiet_hours_enabled": True,
    "quiet_start": "22:00",
    "quiet_end": "07:00",
    "timezone": "Asia/Jakarta",
}


async def _auth_headers(api: AsyncClient, email: str) -> dict[str, str]:
    register = await api.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Test User"},
    )
    assert register.status_code in (200, 201), register.text

    login = await api.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.asyncio
async def test_get_returns_defaults_when_never_saved(api: AsyncClient) -> None:
    headers = await _auth_headers(api, "defaults@example.com")

    response = await api.get(PREFS_URL, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["alert_level"] == "all"
    assert body["email_enabled"] is True
    assert body["quiet_start"] == "22:00:00"
    assert body["timezone"] == "UTC"


@pytest.mark.asyncio
async def test_put_then_get_returns_saved_values(api: AsyncClient) -> None:
    headers = await _auth_headers(api, "saved@example.com")

    put = await api.put(PREFS_URL, headers=headers, json=VALID_UPDATE)
    assert put.status_code == 200, put.text

    get = await api.get(PREFS_URL, headers=headers)
    assert get.status_code == 200
    assert get.json()["alert_level"] == "critical"
    assert get.json()["push_enabled"] is False
    assert get.json()["timezone"] == "Asia/Jakarta"


@pytest.mark.asyncio
async def test_put_replaces_previous_values(api: AsyncClient) -> None:
    headers = await _auth_headers(api, "replace@example.com")
    await api.put(PREFS_URL, headers=headers, json=VALID_UPDATE)

    second = {**VALID_UPDATE, "alert_level": "incidents", "quiet_hours_enabled": False}
    await api.put(PREFS_URL, headers=headers, json=second)

    body = (await api.get(PREFS_URL, headers=headers)).json()
    assert body["alert_level"] == "incidents"
    assert body["quiet_hours_enabled"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "override",
    [
        {"alert_level": "everything"},
        {"quiet_start": "25:00"},
        {"timezone": ""},
        {"timezone": "x" * 65},
    ],
)
async def test_put_rejects_invalid_values(api: AsyncClient, override: dict[str, object]) -> None:
    headers = await _auth_headers(api, f"invalid-{abs(hash(str(override)))}@example.com")

    response = await api.put(PREFS_URL, headers=headers, json={**VALID_UPDATE, **override})

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_put_rejects_unknown_fields(api: AsyncClient) -> None:
    headers = await _auth_headers(api, "extra@example.com")

    response = await api.put(
        PREFS_URL, headers=headers, json={**VALID_UPDATE, "is_admin": True}
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_preferences_are_isolated_per_user(api: AsyncClient) -> None:
    alice = await _auth_headers(api, "alice@example.com")
    bob = await _auth_headers(api, "bob@example.com")
    await api.put(PREFS_URL, headers=alice, json=VALID_UPDATE)

    bob_body = (await api.get(PREFS_URL, headers=bob)).json()

    assert bob_body["alert_level"] == "all"


@pytest.mark.asyncio
async def test_requires_authentication(api: AsyncClient) -> None:
    response = await api.get(PREFS_URL)

    assert response.status_code == 401
