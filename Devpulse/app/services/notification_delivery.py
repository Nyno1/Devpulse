from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email import EmailDeliveryError, EmailSender
from app.models import Incident, Notification, NotificationPreference, User
from app.models.enums import NotificationStatus, NotificationType
from app.repositories.notification_delivery import NotificationDeliveryRepository
from app.schemas.notification_preference import NotificationPreferenceRead
from app.services.notification_policy import DeliveryAction, IncidentTiming, decide
from app.services.notification_preference import DEFAULT_PREFERENCE
from app.utils.time import utcnow

MAX_ATTEMPTS = 5
# Jeda sebelum percobaan berikutnya, berdasarkan jumlah percobaan yang sudah gagal.
BACKOFF_MINUTES = (1, 5, 15, 60, 240)
MAX_ERROR_LENGTH = 500


def next_attempt_delay(failed_attempts: int) -> timedelta:
    index = min(failed_attempts - 1, len(BACKOFF_MINUTES) - 1)
    return timedelta(minutes=BACKOFF_MINUTES[max(index, 0)])


@dataclass(frozen=True)
class DeliveryReport:
    sent: int
    retrying: int
    failed: int


class NotificationDeliveryService:
    def __init__(
        self,
        session: AsyncSession,
        sender: EmailSender,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session = session
        self._repo = NotificationDeliveryRepository(session)
        self._sender = sender
        self._clock = clock

    async def deliver_due(self, *, batch_size: int = 50) -> DeliveryReport:
        now = self._clock()
        due = await self._repo.claim_due(now, limit=batch_size)
        ready = await self._apply_preferences(due, now)
        # Klaim disimpan dulu: lock baris dilepas, dan koneksi database tidak tertahan
        # selama SMTP berjalan. Status tetap 'pending' sampai hasilnya dicatat.
        snapshots = [(n.id, n.user_id, n.subject, n.body) for n in ready]
        await self._session.commit()

        report = {"sent": 0, "retrying": 0, "failed": 0}
        for notification_id, user_id, subject, body in snapshots:
            outcome = await self._deliver_one(notification_id, user_id, subject, body)
            report[outcome] += 1
        return DeliveryReport(**report)

    async def _apply_preferences(
        self, due: list[Notification], now: datetime
    ) -> list[Notification]:
        ready: list[Notification] = []
        for notification in due:
            incident = await self._session.get(Incident, notification.incident_id)
            if incident is None:
                ready.append(notification)
                continue

            pref = await self._preference_for(notification.user_id)
            opened_sent = (
                notification.type is NotificationType.INCIDENT_RESOLVED
                and await self._opened_was_sent(incident.id)
            )
            decision = decide(
                kind=notification.type,
                pref=pref,
                timing=IncidentTiming(incident.started_at, incident.resolved_at),
                opened_sent=opened_sent,
                now=now,
            )

            if decision.action is DeliveryAction.SEND:
                ready.append(notification)
            elif decision.action is DeliveryAction.DEFER:
                # Tidak dihitung sebagai percobaan. Diperiksa lagi saat jatuh tempo.
                notification.next_attempt_at = decision.until
            else:
                # Dilewati: baris dihapus, jadi tidak ada email dan tidak ada antrean.
                await self._session.delete(notification)

        await self._session.flush()
        return ready

    async def _preference_for(self, user_id: int) -> NotificationPreferenceRead:
        pref = await self._session.get(NotificationPreference, user_id)
        if pref is None:
            return DEFAULT_PREFERENCE
        return NotificationPreferenceRead.model_validate(pref)

    async def _opened_was_sent(self, incident_id: int) -> bool:
        found = await self._session.scalar(
            select(Notification.id)
            .where(
                Notification.incident_id == incident_id,
                Notification.type == NotificationType.INCIDENT_OPENED,
                Notification.status == NotificationStatus.SENT,
            )
            .limit(1)
        )
        return found is not None

    async def _deliver_one(
        self, notification_id: int, user_id: int, subject: str, body: str
    ) -> str:
        recipient = await self._recipient_for(user_id)
        try:
            if recipient is None:
                raise EmailDeliveryError("Pengguna tidak ditemukan atau nonaktif")
            await self._sender.send(recipient, subject, body)
            error = None
        except EmailDeliveryError as exc:
            error = str(exc)[:MAX_ERROR_LENGTH]
        except Exception as exc:  # noqa: BLE001 - kegagalan tak terduga juga dicoba ulang
            error = f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH]

        notification = await self._session.get(Notification, notification_id, with_for_update=True)
        if notification is None:  # dihapus selama pengiriman berjalan
            await self._session.commit()
            return "failed"

        now = self._clock()
        if error is None:
            notification.status = NotificationStatus.SENT
            notification.sent_at = now
            notification.error_message = None
            notification.next_attempt_at = None
            outcome = "sent"
        else:
            notification.attempts += 1
            notification.error_message = error
            if notification.attempts >= MAX_ATTEMPTS:
                notification.status = NotificationStatus.FAILED
                notification.next_attempt_at = None
                outcome = "failed"
            else:
                notification.next_attempt_at = now + next_attempt_delay(notification.attempts)
                outcome = "retrying"
        await self._session.commit()
        return outcome

    async def _recipient_for(self, user_id: int) -> str | None:
        user = await self._session.get(User, user_id)
        if user is None or not user.is_active:
            return None
        return user.email
