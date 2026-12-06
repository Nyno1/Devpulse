from dataclasses import dataclass
from datetime import UTC, datetime

from app.models.enums import NotificationType

MAX_NAME_LENGTH = 100
_FOOTER = "Pesan ini dikirim otomatis oleh DevPulse."


@dataclass(frozen=True)
class RenderedMessage:
    subject: str
    body: str


def _clean(text: str) -> str:
    """Satu baris, spasi rapi. Mencegah nama monitor menyisipkan baris/header baru ke email."""
    return " ".join(text.split())


def format_duration(seconds: int) -> str:
    seconds = max(int(seconds), 0)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours} jam")
    if minutes:
        parts.append(f"{minutes} menit")
    if secs or not parts:
        parts.append(f"{secs} detik")
    return " ".join(parts)


def _format_time(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def render_incident_message(
    kind: NotificationType,
    *,
    monitor_name: str,
    monitor_url: str,
    cause: str | None,
    started_at: datetime,
    resolved_at: datetime | None = None,
    duration_seconds: int | None = None,
) -> RenderedMessage:
    name = _clean(monitor_name)[:MAX_NAME_LENGTH]
    url = _clean(monitor_url)
    cause_text = _clean(cause) if cause else "Tidak diketahui"

    if kind is NotificationType.INCIDENT_OPENED:
        return RenderedMessage(
            subject=f"[DevPulse] {name} DOWN",
            body="\n".join(
                [
                    f'Monitor "{name}" tidak dapat dijangkau.',
                    "",
                    f"URL      : {url}",
                    f"Mulai    : {_format_time(started_at)}",
                    f"Penyebab : {cause_text}",
                    "",
                    _FOOTER,
                ]
            ),
        )

    if kind is NotificationType.INCIDENT_RESOLVED:
        if resolved_at is None or duration_seconds is None:
            raise ValueError("resolved_at dan duration_seconds wajib untuk incident_resolved")
        return RenderedMessage(
            subject=f"[DevPulse] {name} pulih",
            body="\n".join(
                [
                    f'Monitor "{name}" sudah pulih.',
                    "",
                    f"URL      : {url}",
                    f"Mulai    : {_format_time(started_at)}",
                    f"Pulih    : {_format_time(resolved_at)}",
                    f"Durasi   : {format_duration(duration_seconds)}",
                    f"Penyebab : {cause_text}",
                    "",
                    _FOOTER,
                ]
            ),
        )

    raise ValueError(f"Jenis notifikasi tidak didukung: {kind}")
