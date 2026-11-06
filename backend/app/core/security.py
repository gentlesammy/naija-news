"""Outbound HTTP security and Server-Side Request Forgery (SSRF) guard.

This module is part of core/ and imports no application layers.
All outbound HTTP requests from the ingestion pipeline and admin test fetches
must route through this module.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from collections.abc import Mapping
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urljoin, urlsplit

import httpx
from flask import current_app

from app.config import validate_revalidation_origin

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "NaijaNewsBot/1.0 (+https://naijanews.ng/bot)"
MAX_BODY_BYTES = 5 * 1024 * 1024  # 5 MB
DEFAULT_CONNECT_TIMEOUT = 5.0
DEFAULT_READ_TIMEOUT = 15.0
MAX_REDIRECTS = 3

INTERNAL_REQUEST_LIMIT = 128 * 1024
INTERNAL_RESPONSE_LIMIT = 64 * 1024


def post_internal_revalidation(body: bytes, *, timestamp: str, signature: str) -> bool:
    """Fixed configured origin/path only; private networking never reaches safe_fetch.

    No caller URL, redirect, proxy environment, or unbounded body/stream is allowed.
    """
    if not current_app.config["REVALIDATION_ENABLED"]:
        return False
    origin = validate_revalidation_origin(current_app.config["REVALIDATION_FRONTEND_ORIGIN"])
    if len(body) > INTERNAL_REQUEST_LIMIT:
        raise TooLargeError("Internal request exceeds its size bound")
    if (
        not timestamp.isascii()
        or not timestamp.isdigit()
        or len(timestamp) > 20
        or not signature.startswith("sha256=")
        or len(signature) != 71
        or any(c not in "0123456789abcdef" for c in signature[7:])
    ):
        raise SecurityError("Invalid internal signing headers")
    headers = {
        "Content-Type": "application/json",
        "X-Revalidation-Timestamp": timestamp,
        "X-Revalidation-Signature": signature,
    }
    deadline = monotonic() + 5
    try:
        with (
            httpx.Client(timeout=3.0, follow_redirects=False, trust_env=False) as client,
            client.stream(
                "POST", origin + "/internal/revalidate", content=body, headers=headers
            ) as response,
        ):
            length = response.headers.get("content-length", "")
            if length.isdigit() and int(length) > INTERNAL_RESPONSE_LIMIT:
                return False
            received = 0
            # The acknowledgement body is ignored. Bound raw bytes without
            # expanding compressed responses; preloaded transports are bounded too.
            chunks = (response.content,) if response.is_stream_consumed else response.iter_raw()
            for chunk in chunks:
                received += len(chunk)
                if received > INTERNAL_RESPONSE_LIMIT or monotonic() > deadline:
                    return False
            return 200 <= response.status_code < 300 and monotonic() <= deadline
    except httpx.HTTPError as exc:
        logger.warning(
            "internal_revalidation_transport_failed", extra={"error_type": type(exc).__name__}
        )
        return False


# CGNAT: 100.64.0.0/10
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")


class SecurityError(Exception):
    """Base exception for outbound security violations."""


class SSRFBlockedError(SecurityError):
    """Raised when a URL targets a private, loopback, or disallowed IP/host."""


class TooLargeError(SecurityError):
    """Raised when an HTTP response exceeds the configured maximum byte cap."""


class InvalidURLError(SecurityError):
    """Raised when a URL is structurally invalid or uses an unapproved scheme/port."""


class TooManyRedirectsError(SecurityError):
    """Raised when redirects exceed the maximum permitted count."""


@dataclass(frozen=True)
class SafeFetchResponse:
    """Safe HTTP response data."""

    status_code: int
    content: bytes
    headers: Mapping[str, str]
    url: str
    etag: str | None = None
    last_modified: str | None = None

    @property
    def is_not_modified(self) -> bool:
        """True if the server returned HTTP 304 Not Modified."""
        return self.status_code == 304

    @property
    def text(self) -> str:
        """Decode content as UTF-8 with replacement for invalid bytes."""
        return self.content.decode("utf-8", errors="replace")


def is_safe_ip(ip_str: str) -> bool:
    """Check if an IP address string is safe for outbound public requests.

    Rejects:
    - Loopback (127.0.0.0/8, ::1)
    - Private (RFC 1918 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, fc00::/7)
    - Link-local / Cloud metadata (169.254.0.0/16, fe80::/10)
    - CGNAT (100.64.0.0/10)
    - Multicast, broadcast, unspecified (0.0.0.0, ::)
    - Reserved
    """
    try:
        ip = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False

    # Check for IPv4-mapped IPv6 addresses (e.g. ::ffff:127.0.0.1)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped

    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False

    return not (isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NETWORK)


def resolve_host(host: str, port: int) -> list[str]:
    """Resolve a hostname to a list of IP address strings.

    If host is already an IP address literal, returns [host].
    """
    clean_host = host.strip("[]")

    # Check if host is already an IP literal
    try:
        ipaddress.ip_address(clean_host)
        return [clean_host]
    except ValueError:
        pass

    # Resolve hostname via system resolver
    try:
        addrinfo = socket.getaddrinfo(
            clean_host,
            port,
            family=socket.AF_UNSPEC,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise SSRFBlockedError(f"DNS resolution failed for host {clean_host!r}: {exc}") from exc

    resolved_ips: list[str] = []
    for entry in addrinfo:
        sockaddr = entry[4]
        ip = str(sockaddr[0])
        if ip not in resolved_ips:
            resolved_ips.append(ip)

    if not resolved_ips:
        raise SSRFBlockedError(f"No IP addresses resolved for host {clean_host!r}")

    return resolved_ips


def validate_target_url(url: str) -> None:
    """Validate that a URL is safe to fetch according to SSRF rules.

    Raises InvalidURLError or SSRFBlockedError if unsafe.
    """
    if not url:
        raise InvalidURLError("URL cannot be empty")

    parsed = urlsplit(url)

    if parsed.scheme.lower() not in ("http", "https"):
        raise InvalidURLError(
            f"Invalid URL scheme {parsed.scheme!r}; only http and https are allowed"
        )

    host = parsed.hostname
    if not host:
        raise InvalidURLError(f"Missing host in URL: {url!r}")

    # Enforce standard web ports 80 and 443
    port = parsed.port
    if port is not None and port not in (80, 443):
        raise InvalidURLError(f"Port {port} is not permitted; only ports 80 and 443 are allowed")

    resolved_port = port or (443 if parsed.scheme.lower() == "https" else 80)
    resolved_ips = resolve_host(host, resolved_port)

    for ip in resolved_ips:
        if not is_safe_ip(ip):
            logger.warning(
                "ssrf_target_blocked",
                extra={"url": url, "host": host, "blocked_ip": ip},
            )
            raise SSRFBlockedError(f"Access to host {host!r} ({ip}) is blocked by the SSRF guard")


def safe_fetch(
    url: str,
    *,
    method: str = "GET",
    headers: Mapping[str, str] | None = None,
    max_bytes: int = MAX_BODY_BYTES,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    read_timeout: float = DEFAULT_READ_TIMEOUT,
    max_redirects: int = MAX_REDIRECTS,
    user_agent: str = DEFAULT_USER_AGENT,
) -> SafeFetchResponse:
    """Fetch an external URL safely with SSRF protection, size caps, and redirect validation.

    Guarantees:
    - Target host and each redirect destination are validated before connecting.
    - Max 3 redirects; each hop is re-validated through the SSRF guard.
    - Maximum body size is capped at max_bytes (default 5 MB).
    - Connect timeout 5s, read timeout 15s.
    """
    current_url = url
    req_headers = dict(headers or {})
    if "user-agent" not in {k.lower() for k in req_headers}:
        req_headers["User-Agent"] = user_agent

    timeout = httpx.Timeout(
        connect=connect_timeout,
        read=read_timeout,
        write=read_timeout,
        pool=connect_timeout,
    )

    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        redirect_count = 0

        while True:
            # Re-validate current URL against SSRF rules before connecting
            validate_target_url(current_url)

            try:
                request = client.build_request(
                    method=method,
                    url=current_url,
                    headers=req_headers,
                )
                response = client.send(request, stream=True)
            except httpx.TimeoutException as exc:
                raise SecurityError(f"HTTP request timed out: {exc}") from exc
            except httpx.RequestError as exc:
                raise SecurityError(f"HTTP request error: {exc}") from exc

            # Handle redirects (301, 302, 303, 307, 308; note 304 is Not Modified, not a redirect)
            if response.status_code in (301, 302, 303, 307, 308):
                response.close()
                redirect_count += 1
                if redirect_count > max_redirects:
                    raise TooManyRedirectsError(
                        f"Exceeded maximum redirect limit of {max_redirects}"
                    )

                location = response.headers.get("location")
                if not location:
                    raise SecurityError("Redirect response missing Location header")

                current_url = urljoin(current_url, location)
                continue

            # Check content length header if provided
            content_length_str = response.headers.get("content-length")
            if (
                content_length_str
                and content_length_str.isdigit()
                and int(content_length_str) > max_bytes
            ):
                response.close()
                msg = (
                    f"Content-Length ({content_length_str} bytes) "
                    f"exceeds limit of {max_bytes} bytes"
                )
                raise TooLargeError(msg)

            # Enforce body size cap on streamed content
            chunks: list[bytes] = []
            total_bytes = 0
            try:
                for chunk in response.iter_bytes(chunk_size=65536):
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise TooLargeError(f"Response body exceeds limit of {max_bytes} bytes")
                    chunks.append(chunk)
            finally:
                response.close()

            content = b"".join(chunks)

            return SafeFetchResponse(
                status_code=response.status_code,
                content=content,
                headers=dict(response.headers),
                url=current_url,
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
            )
