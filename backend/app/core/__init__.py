"""Cross-cutting infrastructure helpers; independent of application layers."""

from app.core.lock import DistributedLock, redis_lock
from app.core.security import (
    InvalidURLError,
    SafeFetchResponse,
    SecurityError,
    SSRFBlockedError,
    TooLargeError,
    TooManyRedirectsError,
    is_safe_ip,
    safe_fetch,
    validate_target_url,
)
from app.core.text import (
    canonicalise_url,
    clean_html_text,
    is_stale_date,
    parse_datetime_wat,
    truncate_on_word_boundary,
)

__all__ = [
    "DistributedLock",
    "InvalidURLError",
    "SSRFBlockedError",
    "SafeFetchResponse",
    "SecurityError",
    "TooLargeError",
    "TooManyRedirectsError",
    "canonicalise_url",
    "clean_html_text",
    "is_safe_ip",
    "is_stale_date",
    "parse_datetime_wat",
    "redis_lock",
    "safe_fetch",
    "truncate_on_word_boundary",
    "validate_target_url",
]
