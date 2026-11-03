"""Unit tests for outbound HTTP security and the SSRF guard."""

from __future__ import annotations

import pytest
import respx

from app.core.security import (
    DEFAULT_USER_AGENT,
    InvalidURLError,
    SSRFBlockedError,
    TooLargeError,
    TooManyRedirectsError,
    is_safe_ip,
    safe_fetch,
    validate_target_url,
)


@pytest.mark.parametrize(
    ("ip_str", "expected"),
    [
        ("127.0.0.1", False),
        ("127.0.0.2", False),
        ("::1", False),
        ("10.0.0.1", False),
        ("10.255.255.255", False),
        ("172.16.0.1", False),
        ("172.31.255.255", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),  # AWS / Cloud metadata service
        ("169.254.1.1", False),
        ("fe80::1", False),
        ("100.64.0.1", False),  # CGNAT
        ("0.0.0.0", False),  # noqa: S104
        ("::", False),
        ("224.0.0.1", False),  # Multicast
        ("::ffff:127.0.0.1", False),  # IPv4-mapped IPv6 loopback
        ("::ffff:169.254.169.254", False),  # IPv4-mapped IPv6 metadata
        ("::ffff:10.0.0.1", False),  # IPv4-mapped IPv6 private
        ("8.8.8.8", True),  # Public DNS
        ("1.1.1.1", True),  # Public Cloudflare
        ("93.184.216.34", True),  # example.com
        ("2606:4700:4700::1111", True),  # Public IPv6
        ("not-an-ip", False),
    ],
)
def test_is_safe_ip(ip_str: str, expected: bool) -> None:
    assert is_safe_ip(ip_str) is expected


def test_validate_target_url_rejects_non_http_schemes() -> None:
    with pytest.raises(InvalidURLError, match="only http and https"):
        validate_target_url("ftp://example.com/feed.xml")

    with pytest.raises(InvalidURLError, match="only http and https"):
        validate_target_url("file:///etc/passwd")

    with pytest.raises(InvalidURLError, match="URL cannot be empty"):
        validate_target_url("")


def test_validate_target_url_rejects_non_standard_ports() -> None:
    with pytest.raises(InvalidURLError, match="only ports 80 and 443"):
        validate_target_url("http://example.com:8080/feed.xml")

    with pytest.raises(InvalidURLError, match="only ports 80 and 443"):
        validate_target_url("https://example.com:22/feed.xml")

    with pytest.raises(InvalidURLError, match="only ports 80 and 443"):
        validate_target_url("http://example.com:5432/db")


def test_validate_target_url_rejects_private_and_metadata_ip_literals() -> None:
    with pytest.raises(SSRFBlockedError):
        validate_target_url("http://127.0.0.1/feed.xml")

    with pytest.raises(SSRFBlockedError):
        validate_target_url("http://10.0.0.1/feed.xml")

    with pytest.raises(SSRFBlockedError):
        validate_target_url("http://169.254.169.254/latest/meta-data/")

    with pytest.raises(SSRFBlockedError):
        validate_target_url("http://[::1]/feed.xml")


def test_validate_target_url_rejects_hostname_resolving_to_private_ip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import security

    # Simulate DNS rebinding or internal domain resolving to private IP
    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["192.168.1.100"])

    with pytest.raises(SSRFBlockedError, match="blocked by the SSRF guard"):
        validate_target_url("https://internal-service.local/feed.xml")


@respx.mock
def test_safe_fetch_successful_get(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url = "https://example.com/rss.xml"
    content = b"<rss><channel><title>News</title></channel></rss>"
    respx.get(url).respond(
        status_code=200,
        content=content,
        headers={"content-type": "application/xml", "etag": '"abc123"'},
    )

    response = safe_fetch(url)
    assert response.status_code == 200
    assert response.content == content
    assert response.text == content.decode()
    assert response.etag == '"abc123"'
    assert response.is_not_modified is False


@respx.mock
def test_safe_fetch_304_not_modified(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url = "https://example.com/rss.xml"
    respx.get(url).respond(status_code=304, headers={"etag": '"abc123"'})

    response = safe_fetch(url, headers={"If-None-Match": '"abc123"'})
    assert response.status_code == 304
    assert response.is_not_modified is True
    assert response.content == b""


@respx.mock
def test_safe_fetch_blocks_redirect_to_private_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    def mock_resolve(host: str, port: int) -> list[str]:
        if host == "example.com":
            return ["93.184.216.34"]
        return [host]

    monkeypatch.setattr(security, "resolve_host", mock_resolve)

    initial_url = "https://example.com/feed"
    target_private = "http://169.254.169.254/latest/meta-data/"

    respx.get(initial_url).respond(
        status_code=302,
        headers={"location": target_private},
    )

    with pytest.raises(SSRFBlockedError, match="blocked by the SSRF guard"):
        safe_fetch(initial_url)


@respx.mock
def test_safe_fetch_enforces_max_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    respx.get("https://example.com/1").respond(
        status_code=302, headers={"location": "https://example.com/2"}
    )
    respx.get("https://example.com/2").respond(
        status_code=302, headers={"location": "https://example.com/3"}
    )
    respx.get("https://example.com/3").respond(
        status_code=302, headers={"location": "https://example.com/4"}
    )
    respx.get("https://example.com/4").respond(
        status_code=302, headers={"location": "https://example.com/5"}
    )

    with pytest.raises(TooManyRedirectsError, match="Exceeded maximum redirect limit"):
        safe_fetch("https://example.com/1", max_redirects=3)


@respx.mock
def test_safe_fetch_enforces_max_body_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url = "https://example.com/huge-feed.xml"
    large_payload = b"X" * 1024

    respx.get(url).respond(status_code=200, content=large_payload)

    with pytest.raises(TooLargeError, match="exceeds limit"):
        safe_fetch(url, max_bytes=500)


@respx.mock
def test_safe_fetch_enforces_content_length_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url = "https://example.com/claimed-huge.xml"
    respx.get(url).respond(
        status_code=200,
        content=b"",
        headers={"content-length": "10485760"},  # 10 MB claimed
    )

    with pytest.raises(TooLargeError, match=r"Content-Length .* exceeds limit"):
        safe_fetch(url, max_bytes=5 * 1024 * 1024)


@respx.mock
def test_safe_fetch_sends_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url = "https://example.com/feed.xml"
    route = respx.get(url).respond(status_code=200, content=b"ok")

    safe_fetch(url)
    assert route.calls.last.request.headers["user-agent"] == DEFAULT_USER_AGENT
