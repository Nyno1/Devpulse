import pytest
from httpx import AsyncClient

AUTH = "/api/v1/auth"
BASE = "/api/v1/status-page"
MONITORS = "/api/v1/monitors"


async def _headers(api: AsyncClient, email: str) -> dict[str, str]:
    await api.post(
        f"{AUTH}/register", json={"email": email, "password": "rahasia123", "full_name": "Test"}
    )
    response = await api.post(f"{AUTH}/login", json={"email": email, "password": "rahasia123"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def alice(api: AsyncClient) -> dict[str, str]:
    return await _headers(api, "alice@example.com")


@pytest.fixture
async def bob(api: AsyncClient) -> dict[str, str]:
    return await _headers(api, "bob@example.com")


async def _monitor_id(api: AsyncClient, auth: dict[str, str], name: str = "API") -> int:
    response = await api.post(
        MONITORS, json={"name": name, "url": "https://example.com"}, headers=auth
    )
    assert response.status_code == 201
    return response.json()["id"]


async def _set_slug(api: AsyncClient, auth: dict[str, str], slug: str | None):
    return await api.put(f"{BASE}/settings", json={"slug": slug}, headers=auth)


# ---------------------------------------------------------------- authentication


@pytest.mark.parametrize(("method", "path"), [("GET", "/settings"), ("PUT", "/settings"), ("PUT", "/monitors/1")])
async def test_endpoints_require_authentication(api: AsyncClient, method: str, path: str) -> None:
    response = await api.request(method, f"{BASE}{path}", json={"slug": None, "show": True})

    assert response.status_code == 401


# ------------------------------------------------------------------------- slug


async def test_new_user_has_no_slug_and_no_visible_monitors(
    api: AsyncClient, alice: dict[str, str]
) -> None:
    await _monitor_id(api, alice)

    body = (await api.get(f"{BASE}/settings", headers=alice)).json()

    assert body["slug"] is None
    assert [m["show_on_status_page"] for m in body["monitors"]] == [False]


async def test_set_and_read_slug(api: AsyncClient, alice: dict[str, str]) -> None:
    response = await _set_slug(api, alice, "akram")

    assert response.status_code == 200
    assert response.json()["slug"] == "akram"
    assert (await api.get(f"{BASE}/settings", headers=alice)).json()["slug"] == "akram"


@pytest.mark.parametrize("slug", ["Akram", "-akram", "akram-", "ak ram", "a/b", "x" * 64, ""])
async def test_invalid_slug_returns_422(api: AsyncClient, alice: dict[str, str], slug: str) -> None:
    response = await _set_slug(api, alice, slug)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_reserved_slug_returns_422(api: AsyncClient, alice: dict[str, str]) -> None:
    response = await _set_slug(api, alice, "admin")

    assert response.status_code == 422


async def test_slug_taken_by_another_user_returns_409(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    await _set_slug(api, alice, "akram")

    response = await _set_slug(api, bob, "akram")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_user_may_keep_their_own_slug(api: AsyncClient, alice: dict[str, str]) -> None:
    await _set_slug(api, alice, "akram")

    response = await _set_slug(api, alice, "akram")

    assert response.status_code == 200


async def test_clearing_slug_frees_it_for_others(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    await _set_slug(api, alice, "akram")
    await _set_slug(api, alice, None)

    response = await _set_slug(api, bob, "akram")

    assert response.status_code == 200


async def test_unknown_fields_are_rejected(api: AsyncClient, alice: dict[str, str]) -> None:
    response = await api.put(
        f"{BASE}/settings", json={"slug": "akram", "user_id": 1}, headers=alice
    )

    assert response.status_code == 422


# --------------------------------------------------------------------- visibility


async def test_monitor_visibility_toggles(api: AsyncClient, alice: dict[str, str]) -> None:
    monitor_id = await _monitor_id(api, alice)

    shown = await api.put(f"{BASE}/monitors/{monitor_id}", json={"show": True}, headers=alice)
    visible = [m for m in (await api.get(f"{BASE}/settings", headers=alice)).json()["monitors"]]
    hidden = await api.put(f"{BASE}/monitors/{monitor_id}", json={"show": False}, headers=alice)

    assert shown.status_code == 200
    assert shown.json()["show_on_status_page"] is True
    assert visible[0]["show_on_status_page"] is True
    assert hidden.json()["show_on_status_page"] is False


async def test_other_users_monitor_visibility_returns_404(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.put(f"{BASE}/monitors/{monitor_id}", json={"show": True}, headers=bob)

    assert response.status_code == 404
    listed = (await api.get(f"{BASE}/settings", headers=alice)).json()["monitors"]
    assert listed[0]["show_on_status_page"] is False
