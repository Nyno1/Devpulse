import asyncio
import logging
import socket
from collections.abc import Iterator
from dataclasses import dataclass
from email import message_from_bytes, policy

import pytest
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import Envelope

from app.core.config import Settings
from app.core.email import (
    ConsoleEmailSender,
    EmailDeliveryError,
    SmtpEmailSender,
    get_email_sender,
)


class Collector:
    def __init__(self) -> None:
        self.envelopes: list[Envelope] = []

    async def handle_DATA(self, server, session, envelope: Envelope) -> str:  # noqa: N802
        self.envelopes.append(envelope)
        return "250 Message accepted"


@dataclass
class SmtpServer:
    collector: Collector
    port: int


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def smtp_server() -> Iterator[SmtpServer]:
    """Server SMTP sungguhan di dalam proses test, menampung pesan yang masuk."""
    collector = Collector()
    port = _free_port()
    controller = Controller(collector, hostname="127.0.0.1", port=port, ready_timeout=10)
    controller.start()
    try:
        yield SmtpServer(collector, port)
    finally:
        controller.stop()


def _sender(port: int, **overrides: object) -> SmtpEmailSender:
    options: dict[str, object] = {
        "host": "127.0.0.1",
        "port": port,
        "security": "none",
        "sender": "DevPulse <noreply@devpulse.test>",
        "timeout": 5.0,
    }
    options.update(overrides)
    return SmtpEmailSender(**options)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- SMTP


async def test_smtp_sender_delivers_a_real_message(smtp_server: SmtpServer) -> None:
    await _sender(smtp_server.port).send("akram@example.com", "[DevPulse] API DOWN", "Halo\nDunia")

    [envelope] = smtp_server.collector.envelopes
    assert envelope.mail_from == "noreply@devpulse.test"
    assert envelope.rcpt_tos == ["akram@example.com"]
    parsed = message_from_bytes(envelope.content, policy=policy.default)
    assert parsed["Subject"] == "[DevPulse] API DOWN"
    assert parsed["From"] == "DevPulse <noreply@devpulse.test>"
    assert parsed["To"] == "akram@example.com"
    assert parsed.get_content().splitlines() == ["Halo", "Dunia"]  # SMTP memakai CRLF di kabel


async def test_non_ascii_content_survives_delivery(smtp_server: SmtpServer) -> None:
    await _sender(smtp_server.port).send(
        "a@example.com", "Monitor pulih ✓", "Penyebab: koneksi terputus — selesai"
    )

    parsed = message_from_bytes(smtp_server.collector.envelopes[0].content, policy=policy.default)
    assert parsed["Subject"] == "Monitor pulih ✓"
    assert "koneksi terputus — selesai" in parsed.get_content()


async def test_header_injection_in_subject_is_rejected(smtp_server: SmtpServer) -> None:
    with pytest.raises(EmailDeliveryError):
        await _sender(smtp_server.port).send("a@example.com", "x\r\nBcc: evil@example.com", "body")

    assert smtp_server.collector.envelopes == []


async def test_connection_refused_raises_delivery_error() -> None:
    with pytest.raises(EmailDeliveryError):
        await _sender(_free_port(), timeout=10.0).send("a@example.com", "s", "b")


async def test_unresponsive_server_times_out() -> None:
    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read()  # terima koneksi, tidak pernah membalas, sampai klien menutup
        writer.close()

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        with pytest.raises(EmailDeliveryError):
            await _sender(port, timeout=0.5).send("a@example.com", "s", "b")
    finally:
        server.close()
        await server.wait_closed()


async def test_starttls_is_required_not_silently_skipped(smtp_server: SmtpServer) -> None:
    """Server uji tidak mendukung STARTTLS: pengiriman harus gagal, bukan turun ke plaintext."""
    with pytest.raises(EmailDeliveryError):
        await _sender(smtp_server.port, security="starttls").send("a@example.com", "s", "b")

    assert smtp_server.collector.envelopes == []


# ------------------------------------------------------------------- console/factory


async def test_console_sender_logs_instead_of_sending(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="app.core.email"):
        await ConsoleEmailSender().send("a@example.com", "Subjek", "Isi pesan")

    assert "a@example.com" in caplog.text
    assert "Isi pesan" in caplog.text


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "database_url": "postgresql+asyncpg://u:p@localhost/db",
        "redis_url": "redis://localhost:6379/0",
        "secret_key": "x" * 32,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def test_factory_returns_console_sender_by_default() -> None:
    assert isinstance(get_email_sender(_settings()), ConsoleEmailSender)


def test_factory_builds_smtp_sender_from_settings() -> None:
    sender = get_email_sender(
        _settings(
            email_backend="smtp",
            smtp_host="smtp.example.com",
            smtp_username="user",
            smtp_password="secret",
        )
    )

    assert isinstance(sender, SmtpEmailSender)


# ---------------------------------------------------------------------- validation


def test_console_backend_is_rejected_in_production() -> None:
    with pytest.raises(ValueError, match="production"):
        _settings(environment="production", email_backend="console")


def test_smtp_in_production_is_accepted() -> None:
    assert _settings(environment="production", email_backend="smtp").email_backend == "smtp"


def test_smtp_username_and_password_must_come_together() -> None:
    with pytest.raises(ValueError, match="SMTP_USERNAME"):
        _settings(smtp_username="user")
    with pytest.raises(ValueError, match="SMTP_USERNAME"):
        _settings(smtp_password="secret")


def test_credentials_over_plaintext_to_remote_host_are_rejected() -> None:
    with pytest.raises(ValueError, match="tanpa enkripsi"):
        _settings(
            smtp_host="smtp.example.com",
            smtp_security="none",
            smtp_username="user",
            smtp_password="secret",
        )


def test_credentials_over_plaintext_to_localhost_are_allowed() -> None:
    settings = _settings(
        smtp_host="localhost", smtp_security="none", smtp_username="user", smtp_password="secret"
    )

    assert settings.smtp_security == "none"


def test_smtp_password_is_not_exposed_in_repr() -> None:
    settings = _settings(smtp_username="user", smtp_password="super-secret-value")

    assert "super-secret-value" not in repr(settings)
