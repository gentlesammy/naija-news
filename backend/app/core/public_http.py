"""Public HTTP namespaces and the ADR 0004 socket-peer rate policy."""

import math
import re
import time
from ipaddress import ip_address

from flask import request
from flask_limiter import RequestLimit

from app.errors import RateLimited

NEWS_PATH = re.compile(
    r"\A/api/v1/(?:articles|categories|tags|publishers|stories|updates|search)(?:/.*)?\Z",
    re.DOTALL,
)
PUBLIC_CORS_PATH = re.compile(
    r"\A/api/v1/(?:(?:articles|categories|tags|publishers|stories|updates|search)(?:/.*)?"
    r"|health(?:/ready)?)\Z",
    re.DOTALL,
)
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SEARCH_PATH = re.compile(r"\A/api/v1/search(?:/.*)?\Z", re.DOTALL)


def socket_peer() -> str:
    """No ProxyFix or forwarded-header trust before an explicit deployment boundary."""
    try:
        peer = ip_address(request.remote_addr or "")
    except ValueError:
        # Missing/invalid WSGI peer information shares a bucket; it never skips limits.
        return "unknown"
    return str(getattr(peer, "ipv4_mapped", None) or peer)


def rate_exempt() -> bool:
    return request.method == "OPTIONS" or NEWS_PATH.fullmatch(request.path) is None


def search_rate_exempt() -> bool:
    """Protect the namespace before parsing, including malformed/unmatched requests.

    OPTIONS and non-news requests are already exempted by the common filter.
    """
    return SEARCH_PATH.fullmatch(request.path) is None and not publisher_query_mode()


def publisher_query_mode() -> bool:
    """Presence is decisive before validation, including empty/repeated q."""
    return request.path == "/api/v1/publishers" and "q" in request.args


def rate_breached(limit: RequestLimit) -> None:
    # Query the fixed window only on rejection. Header injection is disabled so
    # Redis failures cannot recur while Flask is rendering the error response.
    raise RateLimited(max(1, math.ceil(limit.window.reset_time - time.time())))
