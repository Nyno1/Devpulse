from collections.abc import Iterator

import pytest
from httpx import AsyncClient

from app.main import app
from app.routers.deps import DbSession, get_monitor_check_service
from app.services.health_checker import CheckResult
from app.services.monitor_check import MonitorCheckService

AUTH = "/api/v1/auth"
MONITORS = "/api/v1/monitors"
INCIDENTS = "/api/v1/incidents"

OK = CheckResult(True, 200, 12.5, None)
SERVER_ERROR = CheckResult(False, 500, 20.0, "Status 500, diharapkan 200")
TIMEOUT = CheckResult(False, None, None, "Timeout setelah 10 detik")


class FakeChecker:
    """Hasil dikonsumsi berurutan; hasil terakhir diulang terus."""

    def __init__(self) -> None:
        self.results: list[CheckResult] = [OK]

    async def __call__(self, **kwargs: object) -> CheckResult:
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


@pytest.fixture
def checker() -> Iterator[FakeChecker]:
    fake = FakeChecker()

    def override(db: DbSession) -> MonitorCheckService:
        return MonitorCheckService(db, checker=fake, allow_private=False)

    app.dependency_overrides[get_monitor_check_service] = override
    yield fake
    app.dependency_overrides.pop(get_monitor_check_service, None)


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


async def _monitor_id(api: AsyncClient, auth: dict[str, str], name: str = "API") -> int:
    response = await api.post(
        MONITORS, json={"name": name, "url": "https://example.com"}, headers=auth
    )
    assert response.status_code == 201
    return response.json()["id"]


async def _check(api: AsyncClient, auth: dict[str, str], monitor_id: int) -> None:
    response = await api.post(f"{MONITORS}/{monitor_id}/check", headers=auth)
    assert response.status_code == 200


async def _list(api: AsyncClient, auth: dict[str, str], query: str = "") -> dict:
    response = await api.get(f"{INCIDENTS}{query}", headers=auth)
    assert response.status_code == 200
    return response.json()


# ---------------------------------------------------------------- authentication


@pytest.mark.parametrize("path", ["", "/1"])
async def test_endpoints_require_authentication(api: AsyncClient, path: str) -> None:
    response = await api.get(f"{INCIDENTS}{path}")

    assert response.status_code == 401


# --------------------------------------------------------------------------- read


async def test_new_user_has_no_incidents(api: AsyncClient, alice: dict[str, str]) -> None:
    assert await _list(api, alice) == {"items": [], "total": 0, "limit": 20, "offset": 0}


async def test_failed_check_shows_up_as_open_incident(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    checker.results = [SERVER_ERROR]
    monitor_id = await _monitor_id(api, alice)
    await _check(api, alice, monitor_id)

    body = await _list(api, alice)

    assert body["total"] == 1
    item = body["items"][0]
    assert item["monitor_id"] == monitor_id
    assert item["is_open"] is True
    assert item["resolved_at"] is None
    assert item["duration_seconds"] is None
    assert item["cause"] == "Status 500, diharapkan 200"
    assert "user_id" not in item


async def test_recovery_resolves_incident(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    checker.results = [SERVER_ERROR, OK]
    monitor_id = await _monitor_id(api, alice)
    await _check(api, alice, monitor_id)
    await _check(api, alice, monitor_id)

    incident_id = (await _list(api, alice))["items"][0]["id"]
    response = await api.get(f"{INCIDENTS}/{incident_id}", headers=alice)

    assert response.status_code == 200
    body = response.json()
    assert body["is_open"] is False
    assert body["resolved_at"] is not None
    assert body["duration_seconds"] >= 0


async def test_filter_by_status_and_monitor(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    checker.results = [SERVER_ERROR, SERVER_ERROR, OK]  # A down, B down, B pulih
    monitor_a = await _monitor_id(api, alice, "A")
    monitor_b = await _monitor_id(api, alice, "B")
    await _check(api, alice, monitor_a)
    await _check(api, alice, monitor_b)
    await _check(api, alice, monitor_b)

    open_items = (await _list(api, alice, "?status=open"))["items"]
    resolved_items = (await _list(api, alice, "?status=resolved"))["items"]
    only_b = (await _list(api, alice, f"?monitor_id={monitor_b}"))["items"]

    assert [i["monitor_id"] for i in open_items] == [monitor_a]
    assert [i["monitor_id"] for i in resolved_items] == [monitor_b]
    assert [i["monitor_id"] for i in only_b] == [monitor_b]
    assert (await _list(api, alice))["total"] == 2


async def test_newest_first_and_paginated(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    checker.results = [SERVER_ERROR, OK, TIMEOUT]
    monitor_id = await _monitor_id(api, alice)
    for _ in range(3):
        await _check(api, alice, monitor_id)

    page1 = await _list(api, alice, "?limit=1")
    page2 = await _list(api, alice, "?limit=1&offset=1")

    assert page1["total"] == 2
    assert page1["items"][0]["cause"] == "Timeout setelah 10 detik"
    assert page1["items"][0]["is_open"] is True
    assert page2["items"][0]["is_open"] is False


@pytest.mark.parametrize(
    "query",
    ["?status=bogus", "?monitor_id=0", "?limit=0", "?limit=101", "?offset=-1"],
)
async def test_invalid_filters_return_422(
    api: AsyncClient, alice: dict[str, str], query: str
) -> None:
    response = await api.get(f"{INCIDENTS}{query}", headers=alice)

    assert response.status_code == 422


# ---------------------------------------------------------------------- ownership


async def test_other_users_incidents_are_invisible(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str], bob: dict[str, str]
) -> None:
    checker.results = [SERVER_ERROR]
    monitor_id = await _monitor_id(api, alice)
    await _check(api, alice, monitor_id)
    incident_id = (await _list(api, alice))["items"][0]["id"]

    detail = await api.get(f"{INCIDENTS}/{incident_id}", headers=bob)

    assert detail.status_code == 404
    assert (await _list(api, bob))["total"] == 0
    assert (await _list(api, bob, f"?monitor_id={monitor_id}"))["total"] == 0


@pytest.mark.parametrize(("incident_id", "status"), [(999_999, 404), (0, 422), (99_999_999_999, 422)])
async def test_detail_with_unknown_or_invalid_id(
    api: AsyncClient, alice: dict[str, str], incident_id: int, status: int
) -> None:
    response = await api.get(f"{INCIDENTS}/{incident_id}", headers=alice)

    assert response.status_code == status


async def test_deleting_monitor_removes_its_incidents(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    checker.results = [SERVER_ERROR]
    monitor_id = await _monitor_id(api, alice)
    await _check(api, alice, monitor_id)
    incident_id = (await _list(api, alice))["items"][0]["id"]

    await api.delete(f"{MONITORS}/{monitor_id}", headers=alice)

    assert (await _list(api, alice))["total"] == 0
    assert (await api.get(f"{INCIDENTS}/{incident_id}", headers=alice)).status_code == 404
