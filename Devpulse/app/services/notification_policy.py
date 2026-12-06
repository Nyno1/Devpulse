from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.models.enums import NotificationType
from app.schemas.notification_preference import NotificationPreferenceRead

CRITICAL_OUTAGE = timedelta(minutes=5)


class DeliveryAction(StrEnum):
    SEND = "send"
    DEFER = "defer"
    SKIP = "skip"


@dataclass(frozen=True)
class DeliveryDecision:
    action: DeliveryAction
    until: datetime | None = None


@dataclass(frozen=True)
class IncidentTiming:
    started_at: datetime
    resolved_at: datetime | None


def _zone(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def in_quiet_hours(pref: NotificationPreferenceRead, now: datetime) -> bool:
    if pref.quiet_start == pref.quiet_end:
        return False
    local = now.astimezone(_zone(pref.timezone)).time()
    if pref.quiet_start < pref.quiet_end:
        return pref.quiet_start <= local < pref.quiet_end
    # Rentang melewati tengah malam, misalnya 22:00 sampai 07:00.
    return local >= pref.quiet_start or local < pref.quiet_end


def decide(
    *,
    kind: NotificationType,
    pref: NotificationPreferenceRead,
    timing: IncidentTiming,
    opened_sent: bool,
    now: datetime,
) -> DeliveryDecision:
    if not pref.email_enabled:
        return DeliveryDecision(DeliveryAction.SKIP)

    # Di quiet hours, semua alert non-kritikal dibisukan.
    level = "critical" if pref.quiet_hours_enabled and in_quiet_hours(pref, now) else pref.alert_level

    if kind is NotificationType.INCIDENT_RESOLVED:
        if level != "critical" or opened_sent:
            return DeliveryDecision(DeliveryAction.SEND)
        return DeliveryDecision(DeliveryAction.SKIP)

    # INCIDENT_OPENED
    if level != "critical":
        return DeliveryDecision(DeliveryAction.SEND)
    if timing.resolved_at is not None and timing.resolved_at - timing.started_at < CRITICAL_OUTAGE:
        return DeliveryDecision(DeliveryAction.SKIP)

    due_at = timing.started_at + CRITICAL_OUTAGE
    if now < due_at:
        return DeliveryDecision(DeliveryAction.DEFER, until=due_at)
    return DeliveryDecision(DeliveryAction.SEND)
