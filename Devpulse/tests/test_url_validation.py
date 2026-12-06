import pytest

from app.utils.url_validation import validate_target_url


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://example.com:8080/health?x=1",
        "https://api.example.com/v1/ping",
        "https://8.8.8.8/",
        "https://[2606:4700:4700::1111]/",
    ],
)
def test_accepts_public_urls(url: str) -> None:
    assert validate_target_url(url, allow_private=False) == url


@pytest.mark.parametrize(
    "url",
    [
        "",
        "example.com",
        "ftp://example.com",
        "javascript:alert(1)",
        "https://",
        "https://example.com:99999",
        "https://user:pass@example.com",
        "https://user@example.com",
    ],
)
def test_rejects_malformed_or_unsupported_urls(url: str) -> None:
    with pytest.raises(ValueError):
        validate_target_url(url, allow_private=False)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost",
        "http://LOCALHOST:8000",
        "http://foo.localhost",
        "http://printer.local",
        "http://db.internal",
        "http://127.0.0.1",
        "http://127.1",
        "http://0.0.0.0",
        "http://10.0.0.5",
        "http://172.16.0.1",
        "http://192.168.1.1",
        "http://169.254.169.254/latest/meta-data",
        "http://100.64.0.1",
        "http://224.0.0.1",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "http://[fe80::1]",
        "http://2130706433",
        "http://0x7f.1",
    ],
)
def test_rejects_internal_targets(url: str) -> None:
    with pytest.raises(ValueError):
        validate_target_url(url, allow_private=False)


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1", "http://192.168.1.1"])
def test_allow_private_permits_internal_targets(url: str) -> None:
    assert validate_target_url(url, allow_private=True) == url


@pytest.mark.parametrize("url", ["ftp://localhost", "http://user:pw@localhost"])
def test_allow_private_still_enforces_scheme_and_credentials(url: str) -> None:
    with pytest.raises(ValueError):
        validate_target_url(url, allow_private=True)
