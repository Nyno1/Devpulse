import asyncio
import time
from collections.abc import Mapping
from dataclasses import dataclass

import httpcore

from app.core.safe_http import BlockedTargetError, Resolver, SafeNetworkBackend, system_resolver

USER_AGENT = "DevPulse-Monitor/1.0"
_METHODS_WITH_EMPTY_BODY = {"POST", "PUT", "PATCH"}
_MAX_ERROR_LENGTH = 300


@dataclass(frozen=True)
class CheckResult:
    is_success: bool
    status_code: int | None
    response_time_ms: float | None
    error_message: str | None


def _failure(message: str, status_code: int | None = None, ms: float | None = None) -> CheckResult:
    return CheckResult(False, status_code, ms, message[:_MAX_ERROR_LENGTH])


async def run_check(
    *,
    url: str,
    method: str,
    headers: Mapping[str, str] | None,
    timeout_seconds: float,
    expected_status_code: int,
    allow_private: bool,
    resolver: Resolver = system_resolver,
) -> CheckResult:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    request_headers.update(headers or {})
    if method in _METHODS_WITH_EMPTY_BODY:
        request_headers["Content-Length"] = "0"

    backend = SafeNetworkBackend(allow_private=allow_private, resolver=resolver)
    pool = httpcore.AsyncConnectionPool(network_backend=backend, max_connections=1)
    started = time.perf_counter()
    try:
        # Satu batas waktu total untuk DNS + koneksi + TLS + menunggu header respons.
        async with asyncio.timeout(timeout_seconds):
            async with pool.stream(method, url, headers=request_headers) as response:
                elapsed_ms = (time.perf_counter() - started) * 1000
                status = response.status
                # Body sengaja tidak dibaca: kita hanya butuh status dan waktu respons,
                # dan target tidak boleh memaksa kita mengunduh data besar.
    except TimeoutError:
        return _failure(f"Timeout setelah {timeout_seconds:g} detik")
    except BlockedTargetError:
        return _failure("Target mengarah ke alamat internal dan diblokir")
    except httpcore.UnsupportedProtocol:
        return _failure("Protokol URL tidak didukung")
    except httpcore.ConnectError as exc:
        return _failure(f"Koneksi gagal: {exc}")
    except httpcore.ProtocolError as exc:
        return _failure(f"Respons tidak valid: {exc}")
    except httpcore.NetworkError as exc:
        return _failure(f"Kesalahan jaringan: {exc}")
    finally:
        await pool.aclose()

    if status != expected_status_code:
        return _failure(
            f"Status {status}, diharapkan {expected_status_code}", status, elapsed_ms
        )
    return CheckResult(True, status, elapsed_ms, None)
