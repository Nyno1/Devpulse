from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification
from app.models.enums import NotificationChannel, NotificationStatus, NotificationType
from app.repositories.notification import NotificationRepository
from app.services.incident import IncidentEvent, IncidentEventKind
from app.services.notification_message import render_incident_message


class NotificationService:
    """Membuat baris notifikasi dalam transaksi pemanggil. Tidak mengirim apa pun."""

    def __init__(self, session: AsyncSession) -> None:
        self._notifications = NotificationRepository(session)

    async def record_incident_event(
        self,
        *,
        user_id: int,
        monitor_name: str,
        monitor_url: str,
        event: IncidentEvent,
    ) -> Notification:
        incident = event.incident
        if event.kind is IncidentEventKind.OPENED:
            kind = NotificationType.INCIDENT_OPENED
            message = render_incident_message(
                kind,
                monitor_name=monitor_name,
                monitor_url=monitor_url,
                cause=incident.cause,
                started_at=incident.started_at,
            )
        else:
            kind = NotificationType.INCIDENT_RESOLVED
            message = render_incident_message(
                kind,
                monitor_name=monitor_name,
                monitor_url=monitor_url,
                cause=incident.cause,
                started_at=incident.started_at,
                resolved_at=incident.resolved_at,
                duration_seconds=incident.duration_seconds,
            )

        return await self._notifications.add(
            Notification(
                user_id=user_id,
                incident_id=incident.id,
                type=kind,
                channel=NotificationChannel.EMAIL,
                status=NotificationStatus.PENDING,
                subject=message.subject,
                body=message.body,
            )
        )
