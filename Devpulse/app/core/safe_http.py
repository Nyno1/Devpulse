import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable

import httpcore

from app.utils.url_validation import ip_is_public

Resolver = Callable[[str, int], Awaitable[list[str]]]


class BlockedTargetError(Exception):
    """Host menunjuk ke alamat internal dan koneksi diblokir."""


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise httpcore.ConnectError(f"DNS gagal untuk {host}") from exc
    return [info[4][0].split("%")[0] for info in infos]  # buang scope id IPv6


class SafeNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolve DNS, validasi SEMUA alamat hasilnya, lalu konek ke alamat yang sama.

    Validasi dan koneksi memakai satu hasil resolusi, jadi tidak ada celah waktu untuk
    DNS rebinding (DNS menjawab IP publik saat dicek, lalu IP internal saat konek).
    """

    def __init__(self, *, allow_private: bool, resolver: Resolver = system_resolver) -> None:
        self._allow_private = allow_private
        self._resolver = resolver
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[tuple] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        addresses = await self._resolver(host, port)
        if not addresses:
            raise httpcore.ConnectError(f"DNS gagal untuk {host}")
        if not self._allow_private:
            for address in addresses:
                if not ip_is_public(ipaddress.ip_address(address)):
                    raise BlockedTargetError(host)
        return await self._inner.connect_tcp(
            addresses[0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(self, *args: object, **kwargs: object) -> httpcore.AsyncNetworkStream:
        raise BlockedTargetError("unix socket")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)
