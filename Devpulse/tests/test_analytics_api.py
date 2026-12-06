from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Incident, MonitorCheck
from app.utils.time import utcnow

AUTH = "/api/v1/auth"
MONITORS = "/api/v1/monitors"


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
        MONITORS, json={"name": "API", "url": "https://example.com"}, headers=auth
    )
    assert response.status_code == 201
    return response.json()["id"]


async def _add_check(
    session: AsyncSession,
    monitor_id: int,
    ago: timedelta,
    ok: bool = True,
    ms: float | None = None,
) -> None:
    session.add(
        MonitorCheck(
            monitor_id=monitor_id,
            checked_at=utcnow() - ago,
            status_code=200 if ok else None,
            response_time_ms=ms,
            is_success=ok,
        )
    )
    await session.flush()


# ---------------------------------------------------------------- authentication


@pytest.mark.parametrize("path", ["/1/analytics", "/1/analytics/timeseries"])
async def test_endpoints_require_authentication(api: AsyncClient, path: str) -> None:
    response = await api.get(f"{MONITORS}{path}")

    assert response.status_code == 401


# ------------------------------------------------------------------------ summary


async def test_summary_of_new_monitor_is_empty(api: AsyncClient, alice: dict[str, str]) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.get(f"{MONITORS}/{monitor_id}/analytics", headers=alice)

    assert response.status_code == 200
    body = response.json()
    assert body["period"] == "24h"
    assert body["total_checks"] == 0
    assert body["uptime_percentage"] is None
    assert set(body["response_time"].values()) == {None}
    assert body["incident_count"] == 0
    assert body["downtime_seconds"] == 0


async def test_summary_values(
    api: AsyncClient, db_session: AsyncSession, alice: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)
    for minutes, ms in [(10, 100.0), (20, 200.0), (30, 300.0)]:
        await _add_check(db_session, monitor_id, timedelta(minutes=minutes), ms=ms)
    await _add_check(db_session, monitor_id, timedelta(minutes=40), ok=False)

    body = (await api.get(f"{MONITORS}/{monitor_id}/analytics", headers=alice)).json()

    assert (body["total_checks"], body["successful_checks"], body["failed_checks"]) == (4, 3, 1)
    assert body["uptime_percentage"] == 75.0
    rt = body["response_time"]
    assert (rt["avg_ms"], rt["min_ms"], rt["max_ms"]) == (200.0, 100.0, 300.0)
    assert (rt["p50_ms"], rt["p95_ms"], rt["p99_ms"]) == (200.0, 290.0, 298.0)


async def test_period_filter(
    api: AsyncClient, db_session: AsyncSession, alice: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)
    await _add_check(db_session, monitor_id, timedelta(days=3), ms=10.0)

    totals = {}
    for period in ("24h", "7d", "30d"):
        response = await api.get(
            f"{MONITORS}/{monitor_id}/analytics?period={period}", headers=alice
        )
        totals[period] = response.json()["total_checks"]

    assert totals == {"24h": 0, "7d": 1, "30d": 1}


async def test_incidents_are_counted_with_clipped_downtime(
    api: AsyncClient, db_session: AsyncSession, alice: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)
    now = utcnow()
    db_session.add_all(
        [
            Incident(
                monitor_id=monitor_id,
                started_at=now - timedelta(minutes=60),
                resolved_at=now - timedelta(minutes=30),
                duration_seconds=1800,
            ),
            Incident(monitor_id=monitor_id, started_at=now - timedelta(minutes=10)),  # masih terbuka
        ]
    )
    await db_session.flush()

    body = (await api.get(f"{MONITORS}/{monitor_id}/analytics", headers=alice)).json()

    assert body["incident_count"] == 2
    assert 1800 + 600 <= body["downtime_seconds"] < 1800 + 600 + 120


@pytest.mark.parametrize("path", ["analytics", "analytics/timeseries"])
@pytest.mark.parametrize("period", ["1h", "24H"])
async def test_invalid_period_returns_422(
    api: AsyncClient, alice: dict[str, str], path: str, period: str
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.get(f"{MONITORS}/{monitor_id}/{path}?period={period}", headers=alice)

    assert response.status_code == 422


# ---------------------------------------------------------------------- ownership


@pytest.mark.parametrize("path", ["analytics", "analytics/timeseries"])
async def test_other_users_monitor_returns_404(
    api: AsyncClient, alice: dict[str, str], bob: dict[str, str], path: str
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.get(f"{MONITORS}/{monitor_id}/{path}", headers=bob)

    assert response.status_code == 404


@pytest.mark.parametrize(("monitor_id", "status"), [(999_999, 404), (0, 422)])
async def test_unknown_or_invalid_monitor_id(
    api: AsyncClient, alice: dict[str, str], monitor_id: int, status: int
) -> None:
    response = await api.get(f"{MONITORS}/{monitor_id}/analytics", headers=alice)

    assert response.status_code == status


# --------------------------------------------------------------------- timeseries


@pytest.mark.parametrize(
    ("period", "points", "bucket_seconds"),
    [("24h", 24, 3600), ("7d", 28, 21600), ("30d", 30, 86400)],
)
async def test_timeseries_has_a_point_for_every_bucket(
    api: AsyncClient, alice: dict[str, str], period: str, points: int, bucket_seconds: int
) -> None:
    monitor_id = await _monitor_id(api, alice)

    response = await api.get(
        f"{MONITORS}/{monitor_id}/analytics/timeseries?period={period}", headers=alice
    )

    assert response.status_code == 200
    body = response.json()
    assert body["bucket_seconds"] == bucket_seconds
    assert len(body["points"]) == points
    assert {p["total_checks"] for p in body["points"]} == {0}  # tidak ada lubang, hanya nol


async def test_timeseries_places_recent_checks_in_the_last_buckets(
    api: AsyncClient, db_session: AsyncSession, alice: dict[str, str]
) -> None:
    monitor_id = await _monitor_id(api, alice)
    await _add_check(db_session, monitor_id, timedelta(minutes=30), ms=100.0)
    await _add_check(db_session, monitor_id, timedelta(minutes=40), ok=False)
    await _add_check(db_session, monitor_id, timedelta(minutes=90), ms=50.0)

    body = (
        await api.get(f"{MONITORS}/{monitor_id}/analytics/timeseries", headers=alice)
    ).json()

    last, before = body["points"][-1], body["points"][-2]
    assert (last["total_checks"], last["uptime_percentage"]) == (2, 50.0)
    assert last["avg_response_time_ms"] == 100.0
    assert (before["total_checks"], before["uptime_percentage"]) == (1, 100.0)
    assert sum(p["total_checks"] for p in body["points"]) == 3
