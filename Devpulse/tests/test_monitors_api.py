import pytest
from httpx import AsyncClient

AUTH = "/api/v1/auth"
API = "/api/v1"
BASE = "/api/v1/monitors"


async def _login_headers(api: AsyncClient, email: str) -> dict[str, str]:
    await api.post(
        f"{AUTH}/register", json={"email": email, "password": "rahasia123", "full_name": "Test"}
    )
    response = await api.post(f"{AUTH}/login", json={"email": email, "password": "rahasia123"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def alice(api: AsyncClient) -> dict[str, str]:
    return await _login_headers(api, "alice@example.com")


@pytest.fixture
async def bob(api: AsyncClient) -> dict[str, str]:
    return await _login_headers(api, "bob@example.com")


async def _create(api: AsyncClient, auth: dict[str, str], name: str = "API", **overrides: object):
    body = {"name": name, "url": "https://example.com", **overrides}
    return await api.post(BASE, json=body, headers=auth)


# ---------------------------------------------------------------- authentication


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/monitors"),
        ("GET", "/monitors"),
        ("GET", "/monitors/1"),
        ("PATCH", "/monitors/1"),
        ("DELETE", "/monitors/1"),
        ("POST", "/monitors/1/enable"),
        ("POST", "/monitors/1/disable"),
    ],
)
async def test_every_endpoint_requires_authentication(
    api: AsyncClient, method: str, path: str
) -> None:
    response = await api.request(
        method, f"{API}{path}", json={"name": "x", "url": "https://example.com"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


# ----------------------------------------------------------------------- create


async def test_create_returns_201_with_defaults_and_hides_owner(
    api: AsyncClient, alice: dict[str, str]
) -> None:
    response = await _create(api, alice, headers={"X-Trace": "1"})

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "API"
    assert body["http_method"] == "GET"
    assert body["check_interval_seconds"] == 60
    assert body["timeout_seconds"] == 10
    assert body["expected_status_code"] == 200
    assert body["status"] == "active"
    assert body["health_state"] == "unknown"
    assert body["last_checked_at"] is None
    assert body["headers"] == {"X-Trace": "1"}
    assert "user_id" not in body


@pytest.mark.parametrize(
    "overrides",
    [
        {"url": "http://localhost:8000"},
        {"url": "http://169.254.169.254/latest/meta-data"},
        {"url": "ftp://example.com"},
        {"user_id": 1},
        {"status": "paused"},
        {"check_interval_seconds": 10},
        {"check_interval_seconds": 30, "timeout_seconds": 31},
        {"http_method": "TELEPORT"},
        {"headers": {"Host": "evil.com"}},
    ],
)
async def test_create_rejects_invalid_input_with_422(
    api: AsyncClient, alice: dict[str, str], overrides: dict[str, object]
) -> None:
    response = await _create(api, alice, **overrides)

    assert response.status_code == 422


async def test_create_duplicate_name_returns_409(
    api: AsyncClient, alice: dict[str, str]
) -> None:
    await _create(api, alice, "API")

    response = await _create(api, alice, "API")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_two_users_may_use_the_same_monitor_name(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    assert (await _create(api, alice, "API")).status_code == 201
    assert (await _create(api, bob, "API")).status_code == 201


# ------------------------------------------------------------------------- list


async def test_list_is_empty_for_new_user(api: AsyncClient, alice: dict[str, str]) -> None:
    response = await api.get(BASE, headers=alice)

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


async def test_list_shows_only_own_monitors_newest_first(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    for name in ("A", "B", "C"):
        await _create(api, alice, name)
    await _create(api, bob, "Milik Bob")

    body = (await api.get(BASE, headers=alice)).json()

    assert body["total"] == 3
    assert [m["name"] for m in body["items"]] == ["C", "B", "A"]


async def test_list_pagination(api: AsyncClient, alice: dict[str, str]) -> None:
    for name in ("A", "B", "C"):
        await _create(api, alice, name)

    first = (await api.get(BASE, params={"limit": 2, "offset": 0}, headers=alice)).json()
    second = (await api.get(BASE, params={"limit": 2, "offset": 2}, headers=alice)).json()

    assert first["total"] == second["total"] == 3
    assert [m["name"] for m in first["items"]] == ["C", "B"]
    assert [m["name"] for m in second["items"]] == ["A"]


async def test_list_filters_by_status(api: AsyncClient, alice: dict[str, str]) -> None:
    await _create(api, alice, "A")
    b = (await _create(api, alice, "B")).json()
    await api.post(f"{BASE}/{b['id']}/disable", headers=alice)

    body = (await api.get(BASE, params={"status": "paused"}, headers=alice)).json()

    assert body["total"] == 1
    assert body["items"][0]["name"] == "B"


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"status": "ngawur"}, {"limit": "abc"}],
)
async def test_list_rejects_invalid_query_params(
    api: AsyncClient, alice: dict[str, str], params: dict[str, object]
) -> None:
    response = await api.get(BASE, params=params, headers=alice)

    assert response.status_code == 422


# -------------------------------------------------------------------------- get


async def test_get_returns_own_monitor(api: AsyncClient, alice: dict[str, str]) -> None:
    created = (await _create(api, alice)).json()

    response = await api.get(f"{BASE}/{created['id']}", headers=alice)

    assert response.status_code == 200
    assert response.json() == created


async def test_other_users_monitor_is_404_not_403(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    created = (await _create(api, alice)).json()

    other = await api.get(f"{BASE}/{created['id']}", headers=bob)
    missing = await api.get(f"{BASE}/999999", headers=bob)

    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()
    assert other.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("monitor_id", ["0", "-1", "abc", "99999999999"])
async def test_invalid_monitor_id_is_422_not_500(
    api: AsyncClient, alice: dict[str, str], monitor_id: str
) -> None:
    response = await api.get(f"{BASE}/{monitor_id}", headers=alice)

    assert response.status_code == 422


# ----------------------------------------------------------------------- update


async def test_patch_changes_only_given_fields(api: AsyncClient, alice: dict[str, str]) -> None:
    created = (await _create(api, alice, "Lama", expected_status_code=204)).json()

    response = await api.patch(f"{BASE}/{created['id']}", json={"name": "Baru"}, headers=alice)

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Baru"
    assert body["expected_status_code"] == 204
    assert body["url"] == "https://example.com"


async def test_patch_null_clears_headers(api: AsyncClient, alice: dict[str, str]) -> None:
    created = (await _create(api, alice, headers={"X-A": "1"})).json()

    response = await api.patch(f"{BASE}/{created['id']}", json={"headers": None}, headers=alice)

    assert response.status_code == 200
    assert response.json()["headers"] is None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": None},
        {"user_id": 99},
        {"status": "paused"},
        {"health_state": "down"},
        {"url": "http://localhost"},
    ],
)
async def test_patch_rejects_invalid_or_protected_changes(
    api: AsyncClient, alice: dict[str, str], body: dict[str, object]
) -> None:
    created = (await _create(api, alice)).json()

    response = await api.patch(f"{BASE}/{created['id']}", json=body, headers=alice)

    assert response.status_code == 422


async def test_patch_checks_timeout_against_stored_interval(
    api: AsyncClient, alice: dict[str, str]
) -> None:
    created = (
        await _create(api, alice, check_interval_seconds=60, timeout_seconds=40)
    ).json()

    response = await api.patch(
        f"{BASE}/{created['id']}", json={"check_interval_seconds": 30}, headers=alice
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_patch_to_taken_name_returns_409(api: AsyncClient, alice: dict[str, str]) -> None:
    await _create(api, alice, "A")
    b = (await _create(api, alice, "B")).json()

    response = await api.patch(f"{BASE}/{b['id']}", json={"name": "A"}, headers=alice)

    assert response.status_code == 409


async def test_cannot_patch_other_users_monitor(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    created = (await _create(api, alice, "Milik Alice")).json()

    response = await api.patch(f"{BASE}/{created['id']}", json={"name": "Dibajak"}, headers=bob)

    assert response.status_code == 404
    assert (await api.get(f"{BASE}/{created['id']}", headers=alice)).json()["name"] == "Milik Alice"


# ----------------------------------------------------------------------- delete


async def test_delete_removes_monitor(api: AsyncClient, alice: dict[str, str]) -> None:
    created = (await _create(api, alice)).json()

    response = await api.delete(f"{BASE}/{created['id']}", headers=alice)

    assert response.status_code == 204
    assert (await api.get(f"{BASE}/{created['id']}", headers=alice)).status_code == 404


async def test_cannot_delete_other_users_monitor(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    created = (await _create(api, alice)).json()

    response = await api.delete(f"{BASE}/{created['id']}", headers=bob)

    assert response.status_code == 404
    assert (await api.get(f"{BASE}/{created['id']}", headers=alice)).status_code == 200


# ---------------------------------------------------------------- enable/disable


async def test_disable_then_enable(api: AsyncClient, alice: dict[str, str]) -> None:
    created = (await _create(api, alice)).json()

    disabled = await api.post(f"{BASE}/{created['id']}/disable", headers=alice)
    disabled_again = await api.post(f"{BASE}/{created['id']}/disable", headers=alice)
    enabled = await api.post(f"{BASE}/{created['id']}/enable", headers=alice)

    assert disabled.json()["status"] == "paused"
    assert disabled_again.status_code == 200
    assert disabled_again.json()["status"] == "paused"
    assert enabled.json()["status"] == "active"


async def test_cannot_toggle_other_users_monitor(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    created = (await _create(api, alice)).json()

    response = await api.post(f"{BASE}/{created['id']}/disable", headers=bob)

    assert response.status_code == 404
    assert (await api.get(f"{BASE}/{created['id']}", headers=alice)).json()["status"] == "active"
