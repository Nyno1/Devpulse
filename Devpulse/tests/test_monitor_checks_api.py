from collections.abc import Iterator

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.main import app
from app.routers.deps import DbSession, get_monitor_check_service
from app.services.health_checker import CheckResult
from app.services.monitor_check import MonitorCheckService

AUTH = "/api/v1/auth"
BASE = "/api/v1/monitors"

OK = CheckResult(True, 200, 12.5, None)
SERVER_ERROR = CheckResult(False, 500, 20.0, "Status 500, diharapkan 200")
TIMEOUT = CheckResult(False, None, None, "Timeout setelah 10 detik")


class FakeChecker:
    """Pengganti run_check: test API tidak butuh internet."""

    def __init__(self) -> None:
        self.results: list[CheckResult] = [OK]
        self.calls: list[dict[str, object]] = []

    async def __call__(self, **kwargs: object) -> CheckResult:
        self.calls.append(kwargs)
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


async def _monitor_id(api: AsyncClient, auth: dict[str, str]) -> int:
    response = await api.post(
        BASE, json={"name": "API", "url": "https://example.com"}, headers=auth
    )
    assert response.status_code == 201
    return response.json()["id"]


# ---------------------------------------------------------------- authentication


@pytest.mark.parametrize(("method", "path"), [("POST", "/1/check"), ("GET", "/1/checks")])
async def test_endpoints_require_authentication(
    api: AsyncClient, checker: FakeChecker, method: str, path: str
) -> None:
    response = await api.request(method, f"{BASE}{path}")

    assert response.status_code == 401
    assert checker.calls == []


# ------------------------------------------------------------------ manual check


async def test_manual_check_records_result_and_updates_monitor(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.post(f"{BASE}/{monitor_id}/check", headers=alice)

    assert response.status_code == 200
    body = response.json()
    assert body["previous_state"] == "unknown"
    assert body["new_state"] == "up"
    assert body["state_changed"] is True
    assert body["check"]["is_success"] is True
    assert body["check"]["status_code"] == 200
    assert body["check"]["monitor_id"] == monitor_id

    detail = (await api.get(f"{BASE}/{monitor_id}", headers=alice)).json()
    assert detail["health_state"] == "up"
    assert detail["last_checked_at"] == body["check"]["checked_at"]


async def test_failed_check_still_returns_200_with_down_state(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    checker.results = [TIMEOUT]
    monitor_id = await _monitor_id(api, alice)

    response = await api.post(f"{BASE}/{monitor_id}/check", headers=alice)

    assert response.status_code == 200
    body = response.json()
    assert body["new_state"] == "down"
    assert body["check"]["is_success"] is False
    assert body["check"]["status_code"] is None
    assert body["check"]["error_message"] == "Timeout setelah 10 detik"


async def test_paused_monitor_can_still_be_checked_manually(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)
    await api.post(f"{BASE}/{monitor_id}/disable", headers=alice)

    response = await api.post(f"{BASE}/{monitor_id}/check", headers=alice)

    assert response.status_code == 200


async def test_cannot_check_other_users_monitor(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str], bob: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.post(f"{BASE}/{monitor_id}/check", headers=bob)

    assert response.status_code == 404
    assert checker.calls == []  # tidak ada request keluar ke target milik orang lain


@pytest.mark.parametrize(("monitor_id", "status"), [(999_999, 404), (0, 422), (99_999_999_999, 422)])
async def test_check_with_unknown_or_invalid_id(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str], monitor_id: int, status: int
) -> None:
    response = await api.post(f"{BASE}/{monitor_id}/check", headers=alice)

    assert response.status_code == status
    assert checker.calls == []


async def test_manual_check_is_rate_limited(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    limit = get_settings().manual_check_rate_limit_per_minute
    monitor_id = await _monitor_id(api, alice)

    for _ in range(limit):
        assert (await api.post(f"{BASE}/{monitor_id}/check", headers=alice)).status_code == 200
    response = await api.post(f"{BASE}/{monitor_id}/check", headers=alice)

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert int(response.headers["Retry-After"]) > 0
    assert len(checker.calls) == limit  # panggilan yang ditolak tidak membuat request keluar


# ------------------------------------------------------------------------ history


async def test_history_is_empty_for_new_monitor(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.get(f"{BASE}/{monitor_id}/checks", headers=alice)

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


async def test_history_is_newest_first_and_paginated(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str]
) -> None:
    checker.results = [OK, SERVER_ERROR, TIMEOUT]
    monitor_id = await _monitor_id(api, alice)
    for _ in range(3):
        await api.post(f"{BASE}/{monitor_id}/check", headers=alice)

    page1 = (await api.get(f"{BASE}/{monitor_id}/checks?limit=2", headers=alice)).json()
    page2 = (await api.get(f"{BASE}/{monitor_id}/checks?limit=2&offset=2", headers=alice)).json()

    assert page1["total"] == 3
    assert [c["status_code"] for c in page1["items"]] == [None, 500]
    assert [c["status_code"] for c in page2["items"]] == [200]
    assert page2["offset"] == 2


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
async def test_history_rejects_invalid_pagination(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str], query: str
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.get(f"{BASE}/{monitor_id}/checks?{query}", headers=alice)

    assert response.status_code == 422


async def test_cannot_read_other_users_history(
    api: AsyncClient, checker: FakeChecker, alice: dict[str, str], bob: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)
    await api.post(f"{BASE}/{monitor_id}/check", headers=alice)

    response = await api.get(f"{BASE}/{monitor_id}/checks", headers=bob)

    assert response.status_code == 404
