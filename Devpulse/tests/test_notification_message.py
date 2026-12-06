from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.models.enums import NotificationType
from app.services.notification_message import format_duration, render_incident_message

STARTED = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0 detik"),
        (59, "59 detik"),
        (60, "1 menit"),
        (125, "2 menit 5 detik"),
        (3600, "1 jam"),
        (3725, "1 jam 2 menit 5 detik"),
        (30 * 3600, "30 jam"),
        (-5, "0 detik"),
    ],
)
def test_format_duration(seconds: int, expected: str) -> None:
    assert format_duration(seconds) == expected


def test_opened_message() -> None:
    message = render_incident_message(
        NotificationType.INCIDENT_OPENED,
        monitor_name="Payments API",
        monitor_url="https://api.example.com/health",
        cause="Status 500, diharapkan 200",
        started_at=STARTED,
    )

    assert message.subject == "[DevPulse] Payments API DOWN"
    assert 'Monitor "Payments API" tidak dapat dijangkau.' in message.body
    assert "URL      : https://api.example.com/health" in message.body
    assert "Mulai    : 2026-06-01 12:00:00 UTC" in message.body
    assert "Penyebab : Status 500, diharapkan 200" in message.body


def test_resolved_message() -> None:
    message = render_incident_message(
        NotificationType.INCIDENT_RESOLVED,
        monitor_name="Payments API",
        monitor_url="https://api.example.com/health",
        cause="Timeout setelah 10 detik",
        started_at=STARTED,
        resolved_at=STARTED + timedelta(seconds=3725),
        duration_seconds=3725,
    )

    assert message.subject == "[DevPulse] Payments API pulih"
    assert "Pulih    : 2026-06-01 13:02:05 UTC" in message.body
    assert "Durasi   : 1 jam 2 menit 5 detik" in message.body


def test_times_are_shown_in_utc_whatever_the_input_timezone() -> None:
    wib = timezone(timedelta(hours=7))

    message = render_incident_message(
        NotificationType.INCIDENT_OPENED,
        monitor_name="A",
        monitor_url="https://a.example.com",
        cause=None,
        started_at=datetime(2026, 6, 1, 19, 0, tzinfo=wib),
    )

    assert "Mulai    : 2026-06-01 12:00:00 UTC" in message.body


def test_missing_cause_has_a_readable_fallback() -> None:
    message = render_incident_message(
        NotificationType.INCIDENT_OPENED,
        monitor_name="A",
        monitor_url="https://a.example.com",
        cause=None,
        started_at=STARTED,
    )

    assert "Penyebab : Tidak diketahui" in message.body


def test_monitor_name_cannot_inject_lines_or_headers() -> None:
    message = render_incident_message(
        NotificationType.INCIDENT_OPENED,
        monitor_name="API\r\nBcc: attacker@evil.com",
        monitor_url="https://a.example.com",
        cause="x\ny",
        started_at=STARTED,
    )

    assert "\n" not in message.subject
    assert "\r" not in message.subject
    assert message.subject == "[DevPulse] API Bcc: attacker@evil.com DOWN"
    assert "Penyebab : x y" in message.body


def test_very_long_monitor_name_is_truncated() -> None:
    message = render_incident_message(
        NotificationType.INCIDENT_OPENED,
        monitor_name="N" * 500,
        monitor_url="https://a.example.com",
        cause=None,
        started_at=STARTED,
    )

    assert len(message.subject) <= 255
    assert message.subject == "[DevPulse] " + "N" * 100 + " DOWN"


def test_resolved_message_requires_resolution_data() -> None:
    with pytest.raises(ValueError):
        render_incident_message(
            NotificationType.INCIDENT_RESOLVED,
            monitor_name="A",
            monitor_url="https://a.example.com",
            cause=None,
            started_at=STARTED,
        )
