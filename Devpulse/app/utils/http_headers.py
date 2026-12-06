import re

MAX_HEADERS = 20
MAX_HEADER_VALUE_LENGTH = 1024

_VALID_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}$")
# Header ini mengatur framing/koneksi HTTP; mengizinkannya membuka celah request smuggling.
_FORBIDDEN = {"host", "content-length", "transfer-encoding", "connection", "upgrade", "te"}


def validate_headers(headers: dict[str, str]) -> dict[str, str]:
    if len(headers) > MAX_HEADERS:
        raise ValueError(f"Maksimal {MAX_HEADERS} header")

    seen: set[str] = set()
    for name, value in headers.items():
        if not _VALID_NAME.fullmatch(name):
            raise ValueError(f"Nama header tidak valid: {name!r}")
        lowered = name.lower()
        if lowered in _FORBIDDEN:
            raise ValueError(f"Header {name} tidak boleh diatur")
        if lowered in seen:
            raise ValueError(f"Header duplikat: {name}")
        seen.add(lowered)
        if len(value) > MAX_HEADER_VALUE_LENGTH:
            raise ValueError(f"Nilai header {name} terlalu panjang")
        if any(c in value for c in "\r\n\x00"):
            raise ValueError(f"Nilai header {name} mengandung karakter terlarang")
    return headers
