import asyncio
from collections.abc import AsyncIterator

import pytest

from app.services.health_checker import USER_AGENT, run_check


class FakeServer:
    """Server HTTP/1.1 minimal yang merekam request dan menjawab sesuai konfigurasi."""

    def __init__(self) -> None:
        self.status = 200
        self.delay = 0.0
        self.raw_response: bytes | None = None
        self.requests: list[bytes] = []
        self.port = 0


@pytest.fixture
async def server() -> AsyncIterator[FakeServer]:
    state = FakeServer()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            data = await reader.readuntil(b"\r\n\r\n")
            state.requests.append(data)
            if state.delay:
                await asyncio.sleep(state.delay)
            if state.raw_response is not None:
                writer.write(state.raw_response)
            else:
                body = b"x" * 10
                writer.write(
                    f"HTTP/1.1 {state.status} X\r\nContent-Length: {len(body)}\r\n"
                    f"Connection: close\r\n\r\n".encode() + body
                )
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    srv = await asyncio.start_server(handle, "127.0.0.1", 0)
    state.port = srv.sockets[0].getsockname()[1]
    yield state
    srv.close()
    await srv.wait_closed()


def _kw(server: FakeServer, **overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "url": f"http://127.0.0.1:{server.port}/health",
        "method": "GET",
        "headers": None,
        "timeout_seconds": 3,
        "expected_status_code": 200,
        "allow_private": True,
    }
    base.update(overrides)
    return base


async def test_success(server: FakeServer) -> None:
    result = await run_check(**_kw(server))

    assert result.is_success is True
    assert result.status_code == 200
    assert result.error_message is None
    assert result.response_time_ms is not None and result.response_time_ms >= 0


async def test_sends_host_user_agent_and_custom_headers(server: FakeServer) -> None:
    await run_check(**_kw(server, headers={"X-Token": "abc"}))

    raw = server.requests[0].decode().lower()
    assert "get /health http/1.1" in raw
    assert f"host: 127.0.0.1:{server.port}" in raw
    assert f"user-agent: {USER_AGENT.lower()}" in raw
    assert "x-token: abc" in raw


async def test_custom_user_agent_overrides_default(server: FakeServer) -> None:
    await run_check(**_kw(server, headers={"User-Agent": "Custom/2"}))

    assert "user-agent: custom/2" in server.requests[0].decode().lower()


async def test_unexpected_status_is_failure_with_status_code(server: FakeServer) -> None:
    server.status = 503

    result = await run_check(**_kw(server))

    assert result.is_success is False
    assert result.status_code == 503
    assert "503" in (result.error_message or "")
    assert result.response_time_ms is not None


async def test_expected_non_200_status_counts_as_success(server: FakeServer) -> None:
    server.status = 204

    result = await run_check(**_kw(server, expected_status_code=204))

    assert result.is_success is True


async def test_redirect_is_not_followed(server: FakeServer) -> None:
    server.status = 302

    result = await run_check(**_kw(server))

    assert result.is_success is False
    assert result.status_code == 302


async def test_timeout(server: FakeServer) -> None:
    server.delay = 2

    result = await run_check(**_kw(server, timeout_seconds=0.3))

    assert result.is_success is False
    assert result.status_code is None
    assert "Timeout" in (result.error_message or "")


async def test_connection_refused() -> None:
    # Timeout dibuat longgar: Windows butuh ~2 detik untuk melaporkan port tertutup,
    # Linux langsung. Test ini ingin memastikan penolakan dikenali, bukan menguji timeout.
    result = await run_check(
        url="http://127.0.0.1:1/", method="GET", headers=None,
        timeout_seconds=10, expected_status_code=200, allow_private=True,
    )

    assert result.is_success is False
    assert result.status_code is None
    assert "Koneksi gagal" in (result.error_message or "")


async def test_garbage_response_is_failure_not_crash(server: FakeServer) -> None:
    server.raw_response = b"INI BUKAN HTTP\r\n\r\n"

    result = await run_check(**_kw(server))

    assert result.is_success is False
    assert result.status_code is None


@pytest.mark.parametrize("method", ["HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def test_other_methods(server: FakeServer, method: str) -> None:
    result = await run_check(**_kw(server, method=method))

    assert result.is_success is True
    assert server.requests[0].decode().startswith(f"{method} /health")
    if method in {"POST", "PUT", "PATCH"}:
        assert "content-length: 0" in server.requests[0].decode().lower()


# ------------------------------------------------------------------- SSRF guard


async def test_loopback_is_blocked_when_private_targets_disallowed(server: FakeServer) -> None:
    result = await run_check(**_kw(server, allow_private=False))

    assert result.is_success is False
    assert "diblokir" in (result.error_message or "")
    assert server.requests == []  # tidak ada satu byte pun yang dikirim ke target


async def test_hostname_resolving_to_internal_ip_is_blocked(server: FakeServer) -> None:
    async def evil_dns(host: str, port: int) -> list[str]:
        return ["127.0.0.1"]

    result = await run_check(
        **_kw(server, url=f"http://evil.example.com:{server.port}/", allow_private=False,
              resolver=evil_dns)
    )

    assert result.is_success is False
    assert "diblokir" in (result.error_message or "")
    assert server.requests == []


async def test_blocked_if_any_resolved_address_is_internal(server: FakeServer) -> None:
    async def mixed_dns(host: str, port: int) -> list[str]:
        return ["93.184.216.34", "10.0.0.5"]

    result = await run_check(
        **_kw(server, url="http://mixed.example.com/", allow_private=False, resolver=mixed_dns)
    )

    assert "diblokir" in (result.error_message or "")


@pytest.mark.parametrize("ip", ["169.254.169.254", "10.1.2.3", "192.168.0.1", "::1", "::ffff:127.0.0.1"])
async def test_internal_ranges_are_blocked(server: FakeServer, ip: str) -> None:
    async def dns(host: str, port: int) -> list[str]:
        return [ip]

    result = await run_check(
        **_kw(server, url="http://anything.example.com/", allow_private=False, resolver=dns)
    )

    assert "diblokir" in (result.error_message or "")


async def test_dns_failure_is_reported_not_raised() -> None:
    result = await run_check(
        url="http://tidak-ada.invalid/", method="GET", headers=None,
        timeout_seconds=3, expected_status_code=200, allow_private=False,
    )

    assert result.is_success is False
    assert result.status_code is None


async def test_non_http_scheme_is_rejected() -> None:
    result = await run_check(
        url="ftp://example.com/", method="GET", headers=None,
        timeout_seconds=3, expected_status_code=200, allow_private=False,
    )

    assert result.is_success is False
