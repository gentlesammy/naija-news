"""Stage 1 of the ingestion pipeline: Fetch RSS or approved source.

Performs conditional GET using ETag and Last-Modified headers through the
SSRF guard in core/security.py.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.core.security import (
    SecurityError,
    SSRFBlockedError,
    TooLargeError,
    TooManyRedirectsError,
    safe_fetch,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FetchResult:
    """Outcome of Stage 1 fetch."""

    status: str  # "ok" | "not_modified" | "error"
    http_status: int | None = None
    content: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    error_type: str | None = None
    error: str | None = None

    @property
    def is_success(self) -> bool:
        return self.status == "ok"

    @property
    def is_not_modified(self) -> bool:
        return self.status == "not_modified"


def fetch_source(
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
    connect_timeout: float = 5.0,
    read_timeout: float = 15.0,
) -> FetchResult:
    """Execute Stage 1: fetch an external feed source via SSRF guard with conditional GET.

    Returns a FetchResult indicating 'ok', 'not_modified', or 'error'.
    """
    headers: dict[str, str] = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    try:
        response = safe_fetch(
            url,
            headers=headers,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
        )
    except SSRFBlockedError as exc:
        logger.warning("fetch_ssrf_blocked", extra={"url": url, "error": str(exc)})
        return FetchResult(
            status="error",
            error_type="ssrf_blocked",
            error=str(exc),
        )
    except TooLargeError as exc:
        logger.warning("fetch_too_large", extra={"url": url, "error": str(exc)})
        return FetchResult(
            status="error",
            error_type="too_large",
            error=str(exc),
        )
    except TooManyRedirectsError as exc:
        logger.warning("fetch_too_many_redirects", extra={"url": url, "error": str(exc)})
        return FetchResult(
            status="error",
            error_type="too_many_redirects",
            error=str(exc),
        )
    except SecurityError as exc:
        logger.warning("fetch_security_error", extra={"url": url, "error": str(exc)})
        return FetchResult(
            status="error",
            error_type="security_error",
            error=str(exc),
        )
    except Exception as exc:
        logger.warning("fetch_unexpected_error", extra={"url": url, "error": str(exc)})
        return FetchResult(
            status="error",
            error_type="network_error",
            error=str(exc),
        )

    # 304 Not Modified
    if response.is_not_modified:
        return FetchResult(
            status="not_modified",
            http_status=304,
            content=b"",
            etag=response.etag or etag,
            last_modified=response.last_modified or last_modified,
        )

    # HTTP 4xx or 5xx
    if response.status_code >= 400:
        err_type = "http_4xx" if response.status_code < 500 else "http_5xx"
        return FetchResult(
            status="error",
            http_status=response.status_code,
            error_type=err_type,
            error=f"Server returned HTTP {response.status_code}",
        )

    return FetchResult(
        status="ok",
        http_status=response.status_code,
        content=response.content,
        etag=response.etag or etag,
        last_modified=response.last_modified or last_modified,
    )
