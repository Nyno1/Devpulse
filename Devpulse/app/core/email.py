import logging
from email.message import EmailMessage
from typing import Literal, Protocol

import aiosmtplib

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

Security = Literal["starttls", "ssl", "none"]


class EmailDeliveryError(Exception):
    """Email gagal terkirim. Pesannya aman dicatat: tidak pernah memuat kredensial."""


class EmailSender(Protocol):
    async def send(self, to: str, subject: str, body: str) -> None: ...


class ConsoleEmailSender:
    """Backend untuk development: mencatat email ke log, tidak mengirim apa pun."""

    async def send(self, to: str, subject: str, body: str) -> None:
        logger.info("Email (console) ke=%s subjek=%r\n%s", to, subject, body)


class SmtpEmailSender:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        security: Security,
        sender: str,
        username: str | None = None,
        password: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self._host = host
        self._port = port
        self._security = security
        self._sender = sender
        self._username = username
        self._password = password
        self._timeout = timeout

    async def send(self, to: str, subject: str, body: str) -> None:
        try:
            message = EmailMessage()
            message["From"] = self._sender
            message["To"] = to
            message["Subject"] = subject  # ValueError kalau ada CR/LF: header injection ditolak
            message.set_content(body)
        except ValueError as exc:
            raise EmailDeliveryError("Pesan email tidak valid") from exc

        try:
            await aiosmtplib.send(
                message,
                hostname=self._host,
                port=self._port,
                username=self._username,
                password=self._password,
                # starttls=True berarti WAJIB: kalau server tidak mendukung, gagal, bukan
                # diam-diam turun ke koneksi tanpa enkripsi.
                start_tls=self._security == "starttls",
                use_tls=self._security == "ssl",
                timeout=self._timeout,
            )
        except (aiosmtplib.SMTPException, OSError) as exc:
            raise EmailDeliveryError(f"{type(exc).__name__}: {exc}"[:500]) from exc


def get_email_sender(settings: Settings | None = None) -> EmailSender:
    cfg = settings or get_settings()
    if cfg.email_backend == "console":
        return ConsoleEmailSender()
    return SmtpEmailSender(
        host=cfg.smtp_host,
        port=cfg.smtp_port,
        security=cfg.smtp_security,
        sender=cfg.email_from,
        username=cfg.smtp_username,
        password=cfg.smtp_password.get_secret_value() if cfg.smtp_password else None,
        timeout=float(cfg.smtp_timeout_seconds),
    )
