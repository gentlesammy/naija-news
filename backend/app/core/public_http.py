"""Public HTTP namespaces and the ADR 0004 socket-peer rate policy."""

import math
import re
import time
from ipaddress import ip_address

from flask import request
from flask_limiter import RequestLimit

from app.errors import RateLimited

NEWS_PATH = re.compile(
    r"\A/api/v1/(?:articles|categories|tags|publishers|stories|updates)(?:/.*)?\Z",
    re.DOTALL,
)
PUBLIC_CORS_PATH = re.compile(
    r"\A/api/v1/(?:(?:articles|categories|tags|publishers|stories|updates)(?:/.*)?"
    r"|health(?:/ready)?)\Z",
    re.DOTALL,
)
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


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


def rate_breached(limit: RequestLimit) -> None:
    # Query the fixed window only on rejection. Header injection is disabled so
    # Redis failures cannot recur while Flask is rendering the error response.
    raise RateLimited(max(1, math.ceil(limit.window.reset_time - time.time())))
