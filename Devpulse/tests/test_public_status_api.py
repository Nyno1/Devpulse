from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, MonitorCheck

AUTH = "/api/v1/auth"
STATUS = "/api/v1/status-page"
MONITORS = "/api/v1/monitors"
PUBLIC = "/api/v1/public/status"


async def _login(api: AsyncClient, email: str) -> dict[str, str]:
    await api.post(f"{AUTH}/register", json={"email": email, "password": "rahasia123", "full_name": "T"})
    token = (await api.post(f"{AUTH}/login", json={"email": email, "password": "rahasia123"})).json()
    return {"Authorization": f"Bearer {token['access_token']}"}


async def _monitor(api: AsyncClient, auth: dict[str, str], name: str, *, show: bool) -> int:
    mid = (await api.post(MONITORS, json={"name": name, "url": "https://example.com"}, headers=auth)).json()["id"]
    if show:
        await api.put(f"{STATUS}/monitors/{mid}", json={"show": True}, headers=auth)
    return mid


async def _seed_checks(db_session: AsyncSession, monitor_id: int, results: list[bool]) -> None:
    now = datetime.now(UTC)
    for i, ok in enumerate(results):
        db_session.add(MonitorCheck(monitor_id=monitor_id, is_success=ok, checked_at=now - timedelta(minutes=i)))
    await db_session.commit()


@pytest.fixture
async def owner(api: AsyncClient) -> dict[str, str]:
    auth = await _login(api, "owner@example.com")
    await api.put(f"{STATUS}/settings", json={"slug": "akram"}, headers=auth)
    return auth


async def test_unknown_slug_returns_404(api: AsyncClient) -> None:
    response = await api.get(f"{PUBLIC}/tidak-ada")

    assert response.status_code == 404
    assert "url" not in response.text


async def test_page_needs_no_authentication(api: AsyncClient, owner: dict[str, str]) -> None:
    response = await api.get(f"{PUBLIC}/akram")

    assert response.status_code == 200
    assert response.json() == {"slug": "akram", "monitors": [], "open_incidents": []}


async def test_hidden_monitors_are_not_listed(api: AsyncClient, owner: dict[str, str]) -> None:
    await _monitor(api, owner, "Rahasia", show=False)
    await _monitor(api, owner, "Publik", show=True)

    names = [m["name"] for m in (await api.get(f"{PUBLIC}/akram")).json()["monitors"]]

    assert names == ["Publik"]


async def test_response_never_leaks_internal_fields(
    api: AsyncClient, db_session: AsyncSession, owner: dict[str, str]
) -> None:
    mid = await _monitor(api, owner, "API", show=True)
    await _seed_checks(db_session, mid, [True])
    db_session.add(Incident(monitor_id=mid, started_at=datetime.now(UTC), cause="rahasia internal"))
    await db_session.commit()

    body = (await api.get(f"{PUBLIC}/akram")).json()
    text = str(body)

    assert set(body["monitors"][0]) == {"name", "health_state", "uptime_24h_percent", "last_checked_at"}
    assert set(body["open_incidents"][0]) == {"monitor_name", "started_at"}
    assert "example.com" not in text
    assert "rahasia internal" not in text


async def test_uptime_is_percentage_of_last_24_hours(
    api: AsyncClient, db_session: AsyncSession, owner: dict[str, str]
) -> None:
    mid = await _monitor(api, owner, "API", show=True)
    await _seed_checks(db_session, mid, [True, True, True, False])

    monitor = (await api.get(f"{PUBLIC}/akram")).json()["monitors"][0]

    assert monitor["uptime_24h_percent"] == 75.0


async def test_uptime_is_none_without_checks(api: AsyncClient, owner: dict[str, str]) -> None:
    await _monitor(api, owner, "Baru", show=True)

    monitor = (await api.get(f"{PUBLIC}/akram")).json()["monitors"][0]

    assert monitor["uptime_24h_percent"] is None


async def test_old_checks_are_excluded_from_uptime(
    api: AsyncClient, db_session: AsyncSession, owner: dict[str, str]
) -> None:
    mid = await _monitor(api, owner, "API", show=True)
    db_session.add(MonitorCheck(monitor_id=mid, is_success=False, checked_at=datetime.now(UTC) - timedelta(days=3)))
    await db_session.commit()

    monitor = (await api.get(f"{PUBLIC}/akram")).json()["monitors"][0]

    assert monitor["uptime_24h_percent"] is None


async def test_open_incident_is_listed_and_resolved_one_is_not(
    api: AsyncClient, db_session: AsyncSession, owner: dict[str, str]
) -> None:
    mid = await _monitor(api, owner, "API", show=True)
    now = datetime.now(UTC)
    db_session.add(Incident(monitor_id=mid, started_at=now, cause=None))
    db_session.add(Incident(monitor_id=mid, started_at=now - timedelta(hours=5), resolved_at=now, cause=None))
    await db_session.commit()

    incidents = (await api.get(f"{PUBLIC}/akram")).json()["open_incidents"]

    assert len(incidents) == 1
    assert incidents[0]["monitor_name"] == "API"


async def test_rate_limit_returns_429(api: AsyncClient, owner: dict[str, str]) -> None:
    statuses = [(await api.get(f"{PUBLIC}/akram")).status_code for _ in range(70)]

    assert 429 in statuses


async def test_disabled_slug_returns_404(api: AsyncClient, owner: dict[str, str]) -> None:
    await api.put(f"{STATUS}/settings", json={"slug": None}, headers=owner)

    response = await api.get(f"{PUBLIC}/akram")

    assert response.status_code == 404
