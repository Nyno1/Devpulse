import ipaddress
import re
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048

_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain")
_NUMERIC_LABEL = re.compile(r"0x[0-9a-f]+|\d+")


def ip_is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True hanya untuk alamat yang boleh dijangkau dari internet publik."""
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 sebenarnya 127.0.0.1
    return ip.is_global and not ip.is_multicast


def validate_target_url(url: str, *, allow_private: bool) -> str:
    """Validasi URL target monitor. Melempar ValueError dengan pesan yang aman ditampilkan."""
    url = url.strip()
    if not url or len(url) > MAX_URL_LENGTH:
        raise ValueError(f"URL wajib diisi dan maksimal {MAX_URL_LENGTH} karakter")

    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018  (mengakses properti ini memicu ValueError bila port tidak valid)
    except ValueError:
        raise ValueError("Format URL tidak valid") from None

    if parts.scheme not in {"http", "https"}:
        raise ValueError("URL harus diawali http:// atau https://")
    if not parts.hostname:
        raise ValueError("URL harus memiliki host")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL tidak boleh berisi username atau password")

    if not allow_private:
        _ensure_public_host(parts.hostname.lower().rstrip("."))
    return url


def _ensure_public_host(host: str) -> None:
    if host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise ValueError("Target ke jaringan internal/localhost tidak diizinkan")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # Bukan IP literal standar. Tolak bentuk numerik tersamar seperti "2130706433",
        # "0x7f.1", atau "127.1": resolver sistem menafsirkannya sebagai 127.0.0.1.
        if all(_NUMERIC_LABEL.fullmatch(label) for label in host.split(".")):
            raise ValueError("Format alamat IP tidak valid") from None
        return  # nama domain biasa; resolusi DNS-nya dicek saat koneksi (safe_http.py)

    if not ip_is_public(ip):
        raise ValueError("Target ke jaringan internal/localhost tidak diizinkan")
