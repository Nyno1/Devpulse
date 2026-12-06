from datetime import UTC, datetime, time

from app.models.enums import NotificationType
from app.schemas.notification_preference import NotificationPreferenceRead
from app.services.notification_policy import DeliveryAction, IncidentTiming, decide

OPENED = NotificationType.INCIDENT_OPENED
RESOLVED = NotificationType.INCIDENT_RESOLVED
START = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def make_pref(**overrides: object) -> NotificationPreferenceRead:
    base: dict[str, object] = {
        "alert_level": "all",
        "email_enabled": True,
        "push_enabled": True,
        "chat_enabled": False,
        "pager_enabled": False,
        "quiet_hours_enabled": False,
        "quiet_start": time(22, 0),
        "quiet_end": time(7, 0),
        "timezone": "Asia/Jakarta",
    }
    return NotificationPreferenceRead(**{**base, **overrides})  # type: ignore[arg-type]


def open_incident(started: datetime = START) -> IncidentTiming:
    return IncidentTiming(started_at=started, resolved_at=None)


def test_email_disabled_skips_everything() -> None:
    decision = decide(
        kind=OPENED,
        pref=make_pref(email_enabled=False),
        timing=open_incident(),
        opened_sent=False,
        now=START,
    )
    assert decision.action is DeliveryAction.SKIP


def test_all_level_sends_opened_immediately() -> None:
    decision = decide(
        kind=OPENED, pref=make_pref(), timing=open_incident(), opened_sent=False, now=START
    )
    assert decision.action is DeliveryAction.SEND


def test_incidents_level_sends_resolved() -> None:
    timing = IncidentTiming(started_at=START, resolved_at=START + timedelta_minutes(2))
    decision = decide(
        kind=RESOLVED,
        pref=make_pref(alert_level="incidents"),
        timing=timing,
        opened_sent=False,
        now=START + timedelta_minutes(2),
    )
    assert decision.action is DeliveryAction.SEND


def test_critical_defers_opened_until_five_minutes() -> None:
    decision = decide(
        kind=OPENED,
        pref=make_pref(alert_level="critical"),
        timing=open_incident(),
        opened_sent=False,
        now=START + timedelta_minutes(1),
    )
    assert decision.action is DeliveryAction.DEFER
    assert decision.until == START + timedelta_minutes(5)


def test_critical_sends_opened_once_outage_passes_five_minutes() -> None:
    decision = decide(
        kind=OPENED,
        pref=make_pref(alert_level="critical"),
        timing=open_incident(),
        opened_sent=False,
        now=START + timedelta_minutes(6),
    )
    assert decision.action is DeliveryAction.SEND


def test_critical_skips_outage_shorter_than_five_minutes() -> None:
    timing = IncidentTiming(started_at=START, resolved_at=START + timedelta_minutes(3))
    decision = decide(
        kind=OPENED,
        pref=make_pref(alert_level="critical"),
        timing=timing,
        opened_sent=False,
        now=START + timedelta_minutes(4),
    )
    assert decision.action is DeliveryAction.SKIP


def test_critical_resolved_follows_whether_opened_was_sent() -> None:
    timing = IncidentTiming(started_at=START, resolved_at=START + timedelta_minutes(10))
    now = START + timedelta_minutes(10)

    sent = decide(
        kind=RESOLVED,
        pref=make_pref(alert_level="critical"),
        timing=timing,
        opened_sent=True,
        now=now,
    )
    muted = decide(
        kind=RESOLVED,
        pref=make_pref(alert_level="critical"),
        timing=timing,
        opened_sent=False,
        now=now,
    )
    assert sent.action is DeliveryAction.SEND
    assert muted.action is DeliveryAction.SKIP


def test_quiet_hours_mute_short_outage_in_jakarta_time() -> None:
    # 23:00 WIB = 16:00 UTC, di dalam 22:00 sampai 07:00.
    now = datetime(2026, 12, 5, 16, 0, tzinfo=UTC)
    decision = decide(
        kind=OPENED,
        pref=make_pref(quiet_hours_enabled=True),
        timing=open_incident(started=now - timedelta_minutes(1)),
        opened_sent=False,
        now=now,
    )
    assert decision.action is DeliveryAction.DEFER


def test_outside_quiet_hours_sends_normally() -> None:
    # 12:00 WIB = 05:00 UTC, di luar jam tenang.
    now = datetime(2026, 12, 5, 5, 0, tzinfo=UTC)
    decision = decide(
        kind=OPENED,
        pref=make_pref(quiet_hours_enabled=True),
        timing=open_incident(started=now),
        opened_sent=False,
        now=now,
    )
    assert decision.action is DeliveryAction.SEND


def test_quiet_hours_wrap_past_midnight() -> None:
    # 03:00 WIB = 20:00 UTC hari sebelumnya, masih di dalam jam tenang.
    now = datetime(2026, 12, 4, 20, 0, tzinfo=UTC)
    decision = decide(
        kind=OPENED,
        pref=make_pref(quiet_hours_enabled=True),
        timing=open_incident(started=now - timedelta_minutes(1)),
        opened_sent=False,
        now=now,
    )
    assert decision.action is DeliveryAction.DEFER


def test_invalid_timezone_falls_back_to_utc() -> None:
    # 23:00 UTC berada di dalam jam tenang ketika zona dipakai sebagai UTC.
    now = datetime(2026, 12, 5, 23, 0, tzinfo=UTC)
    decision = decide(
        kind=OPENED,
        pref=make_pref(quiet_hours_enabled=True, timezone="Mars/Olympus"),
        timing=open_incident(started=now - timedelta_minutes(1)),
        opened_sent=False,
        now=now,
    )
    assert decision.action is DeliveryAction.DEFER


def timedelta_minutes(minutes: int):  # noqa: ANN201 - helper kecil untuk test
    from datetime import timedelta

    return timedelta(minutes=minutes)
