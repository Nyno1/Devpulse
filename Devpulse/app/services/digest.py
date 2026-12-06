import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email import EmailSender
from app.models import Incident, Monitor, NotificationPreference, User
from app.services.notification_message import MAX_NAME_LENGTH, RenderedMessage, format_duration
from app.services.notification_policy import CRITICAL_OUTAGE

logger = logging.getLogger(__name__)

DIGEST_WINDOW = timedelta(hours=24)
FOOTER = "Pesan ini dikirim otomatis oleh DevPulse."


@dataclass(frozen=True)
class DigestItem:
    monitor_name: str
    monitor_url: str
    started_at: datetime
    duration_seconds: int
    cause: str | None


def _line(text: str) -> str:
    return " ".join(text.split())


def _format_time(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def render_digest(items: list[DigestItem]) -> RenderedMessage:
    count = len(items)
    lines = [
        f"Ada {count} insiden singkat (kurang dari 5 menit) dalam 24 jam terakhir.",
        "",
    ]
    for item in items:
        name = _line(item.monitor_name)[:MAX_NAME_LENGTH]
        cause = _line(item.cause) if item.cause else "Tidak diketahui"
        lines.extend(
            [
                f"- {name} ({_line(item.monitor_url)})",
                f"  Mulai    : {_format_time(item.started_at)}",
                f"  Durasi   : {format_duration(item.duration_seconds)}",
                f"  Penyebab : {cause}",
                "",
            ]
        )
    lines.append(FOOTER)
    return RenderedMessage(
        subject=f"[DevPulse] Ringkasan harian: {count} insiden singkat",
        body="\n".join(lines),
    )


class DigestService:
    def __init__(self, session: AsyncSession, sender: EmailSender) -> None:
        self._session = session
        self._sender = sender

    async def send_daily(self, now: datetime) -> int:
        since = now - DIGEST_WINDOW
        stmt = (
            select(
                User.id,
                User.email,
                Monitor.name,
                Monitor.url,
                Incident.started_at,
                Incident.duration_seconds,
                Incident.cause,
            )
            .join(Monitor, Monitor.id == Incident.monitor_id)
            .join(User, User.id == Monitor.user_id)
            .join(NotificationPreference, NotificationPreference.user_id == User.id)
            .where(
                NotificationPreference.alert_level == "critical",
                NotificationPreference.email_enabled.is_(True),
                User.is_active.is_(True),
                Incident.resolved_at.is_not(None),
                Incident.resolved_at >= since,
                Incident.duration_seconds < int(CRITICAL_OUTAGE.total_seconds()),
            )
            .order_by(User.id, Incident.started_at)
        )
        rows = (await self._session.execute(stmt)).all()

        grouped: dict[int, tuple[str, list[DigestItem]]] = defaultdict(lambda: ("", []))
        for user_id, email, name, url, started_at, duration, cause in rows:
            _, items = grouped[user_id]
            grouped[user_id] = (email, items)
            items.append(
                DigestItem(
                    monitor_name=name,
                    monitor_url=url,
                    started_at=started_at,
                    duration_seconds=int(duration or 0),
                    cause=cause,
                )
            )

        sent = 0
        for user_id, (email, items) in grouped.items():
            message = render_digest(items)
            try:
                await self._sender.send(email, message.subject, message.body)
                sent += 1
            except Exception:  # noqa: BLE001 - satu user gagal tidak menghentikan yang lain
                # Email tidak dicatat ke log: hanya id user.
                logger.exception("Digest harian gagal dikirim untuk user_id=%s", user_id)
        return sent
