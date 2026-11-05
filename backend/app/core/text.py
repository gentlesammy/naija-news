"""Text, URL, and date normalisation helpers.

This module is part of core/ and imports no application layers.
"""

from __future__ import annotations

import contextlib
import html
import re
import unicodedata
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import nh3

# West Africa Time (WAT) has no daylight saving; fixed UTC+1.
WAT_TZ = ZoneInfo("Africa/Lagos")
WAT_OFFSET = timezone(timedelta(hours=1))


def normalise_text(value: str) -> str:
    """Shared matching form, preserving the original title/hash normalization.

    NFKD removes accents and folds compatibility characters; punctuation becomes
    spaces and whitespace collapses. Underscores remain word characters to keep
    existing content hashes stable.
    """
    nfkd = unicodedata.normalize("NFKD", value.lower())
    unaccented = "".join(c for c in nfkd if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", unaccented).split())


def contains_phrase(normalised_text: str, normalised_phrase: str) -> bool:
    """Match literal normalized tokens/phrases without interpreting rule text."""
    return bool(normalised_phrase) and f" {normalised_phrase} " in f" {normalised_text} "


# Tracking query parameter prefixes and exact keys to remove.
_TRACKING_EXACT = {
    "fbclid",
    "gclid",
    "amp",
    "ref",
    "ocid",
    "_ga",
    "mc_cid",
    "mc_eid",
    "igshid",
}
_TRACKING_PREFIXES = ("utm_",)


def canonicalise_url(raw_url: str) -> str:
    """Canonicalise an article URL for consistent hashing and deduplication.

    Rules from architecture.md §7:
    - Lowercase scheme and host.
    - Strip leading 'www.' from hostname.
    - Strip fragment.
    - Drop tracking parameters (utm_*, fbclid, gclid, amp, ref, etc.).
    - Sort remaining query parameters.
    - Strip trailing '/amp' or '/amp/' from path.
    - Strip trailing '/' from path (unless path is empty or root '/').
    """
    if not raw_url:
        return ""

    url = raw_url.strip()
    parsed = urlsplit(url)

    scheme = parsed.scheme.lower()
    host = parsed.netloc.lower()

    if host.startswith("www."):
        host = host[4:]

    # Remove default ports if present
    if (scheme == "http" and host.endswith(":80")) or (scheme == "https" and host.endswith(":443")):
        host = host.rsplit(":", 1)[0]

    path = parsed.path or "/"

    # Strip /amp or /amp/ from end of path
    if path.endswith("/amp/"):
        path = path[:-5]
    elif path.endswith("/amp"):
        path = path[:-4]

    # Strip trailing slash if path is longer than '/'
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    # Filter and sort query parameters
    query_params = parse_qsl(parsed.query, keep_blank_values=True)
    filtered_params: list[tuple[str, str]] = []
    for k, v in query_params:
        k_lower = k.lower()
        if k_lower in _TRACKING_EXACT or any(k_lower.startswith(p) for p in _TRACKING_PREFIXES):
            continue
        filtered_params.append((k, v))

    filtered_params.sort(key=lambda item: (item[0], item[1]))
    clean_query = urlencode(filtered_params)

    return urlunsplit((scheme, host, path, clean_query, ""))


def clean_html_text(raw_html: str | None) -> str:
    """Strip all HTML tags, decode entities, and collapse whitespace."""
    if not raw_html:
        return ""

    # nh3.clean with no allowed tags removes all tags while stripping scripts/styles
    cleaned = nh3.clean(raw_html, tags=set())
    # Unescape HTML entities (e.g. &amp;, &quot;, &#8217;)
    unescaped = html.unescape(cleaned)
    # Collapse multiple whitespace characters into single space
    collapsed = re.sub(r"[ \t\r\f\v]+", " ", unescaped)
    # Collapse 3+ newlines to 2
    collapsed = re.sub(r"\n{3,}", "\n\n", collapsed)
    return collapsed.strip()


def truncate_on_word_boundary(text: str, max_length: int = 1000) -> str:
    """Truncate text to max_length on a word boundary."""
    if len(text) <= max_length:
        return text

    truncated = text[:max_length]
    last_space = truncated.rfind(" ")
    if last_space > 0:
        truncated = truncated[:last_space]

    return truncated.rstrip()


def parse_datetime_wat(value: Any, *, fetched_at: datetime | None = None) -> datetime:
    """Parse a datetime value, default naive time to WAT, and convert to UTC.

    Clamps the date to fetched_at if it is more than 10 minutes in the future.
    Falls back to fetched_at if unparseable or None.
    """
    now = fetched_at or datetime.now(UTC)
    if not value:
        return now

    dt: datetime | None = None

    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        v = value.strip()
        # Try email / RFC 2822 format (common in RSS feeds)
        with contextlib.suppress(Exception):
            dt = parsedate_to_datetime(v)

        # Try ISO format
        if dt is None:
            with contextlib.suppress(Exception):
                if v.endswith("Z"):
                    v = v[:-1] + "+00:00"
                dt = datetime.fromisoformat(v)

    if dt is None:
        return now

    # If naive (no timezone info), assume West Africa Time (WAT: UTC+1)
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        dt = dt.replace(tzinfo=WAT_OFFSET)

    # Convert to UTC
    dt_utc = dt.astimezone(UTC)

    # Clamp if more than 10 minutes in the future
    if dt_utc > now + timedelta(minutes=10):
        return now

    return dt_utc


def is_stale_date(
    published_at: datetime,
    *,
    reference_time: datetime | None = None,
    max_days: int = 7,
) -> bool:
    """Check if published_at is older than max_days from reference_time (default now UTC)."""
    ref = reference_time or datetime.now(UTC)
    cutoff = ref - timedelta(days=max_days)
    return published_at < cutoff
