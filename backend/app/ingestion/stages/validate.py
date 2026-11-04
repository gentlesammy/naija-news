"""Stage 3 of the ingestion pipeline: Normalise URL and validate fields.

Enforces publisher domain allowlists, title constraints, and date validity.
Separates hard failures (recorded in rejected_items) from soft problems
(raised as article flags for review).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.core.text import (
    canonicalise_url,
    clean_html_text,
    is_stale_date,
    parse_datetime_wat,
    truncate_on_word_boundary,
)
from app.ingestion.sources.base import RawEntry
from app.models.publishers import Publisher

# Sponsored content markers (case-insensitive)
_SPONSORED_KEYWORDS = (
    "sponsored",
    "advertorial",
    "press release",
    "promoted",
    "paid post",
)

# Soft hold flags that set article visibility to 'held'
HOLD_FLAGS = frozenset({"sponsored_suspect", "spam_suspect"})


@dataclass(frozen=True)
class ValidatedEntry:
    """Fully validated, normalised entry ready for deduplication and persistence."""

    raw_url: str
    canonical_url: str
    url_hash: str
    content_hash: str
    title: str
    title_normalised: str
    summary: str | None
    published_at: datetime
    guid: str | None
    author: str | None
    image_url: str | None
    feed_categories: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Rejection:
    """Hard validation failure to be recorded in rejected_items."""

    reason: str
    raw_url: str | None = None
    raw_title: str | None = None


def is_domain_allowed(host: str, allowed_domains: list[str]) -> bool:
    """Check if host matches any allowed domain (subdomains permitted)."""
    clean_host = host.lower().strip()
    if clean_host.startswith("www."):
        clean_host = clean_host[4:]

    for allowed in allowed_domains:
        clean_allowed = allowed.lower().strip()
        if clean_allowed.startswith("www."):
            clean_allowed = clean_allowed[4:]
        if clean_host == clean_allowed or clean_host.endswith("." + clean_allowed):
            return True
    return False


def normalise_title(title: str) -> str:
    """Normalise title for hashing and trigram matching (lowercase, unaccent, strip punctuation)."""
    # Decompose unicode to remove accents/diacritics
    nfkd = unicodedata.normalize("NFKD", title.lower())
    unaccented = "".join(c for c in nfkd if not unicodedata.combining(c))
    # Replace non-alphanumeric with spaces
    cleaned = re.sub(r"[^\w\s]", " ", unaccented)
    # Collapse whitespace
    return " ".join(cleaned.split())


def compute_content_hash(publisher_identifier: int | str, title_normalised: str) -> str:
    """Compute 64-char SHA256 content hash from publisher and normalised title.

    Per architecture.md §6 line 354: SHA-256 of publisher + normalised title, indexed.
    """
    payload = f"{publisher_identifier}:{title_normalised}".encode()
    return hashlib.sha256(payload).hexdigest()


def compute_url_hash(canonical_url: str) -> str:
    """Compute 64-char SHA256 hash from canonical URL."""
    return hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()


def validate_entry(
    raw: RawEntry,
    publisher: Publisher,
    *,
    fetched_at: datetime | None = None,
) -> ValidatedEntry | Rejection:
    """Execute Stage 3: normalise and validate raw entry fields.

    Returns ValidatedEntry if valid, or Rejection if a hard rule fails.
    """
    now = fetched_at or datetime.now(UTC)

    # 1. Title validation
    title_clean = clean_html_text(raw.title)
    if not title_clean:
        return Rejection(reason="title_missing", raw_url=raw.link, raw_title=raw.title)

    if len(title_clean) < 10 or len(title_clean) > 500:
        return Rejection(reason="title_length", raw_url=raw.link, raw_title=raw.title)

    # 2. URL and domain allowlist validation
    if not raw.link:
        return Rejection(reason="url_invalid", raw_url=None, raw_title=title_clean)

    canonical_url = canonicalise_url(raw.link)
    parsed_url = urlsplit(canonical_url)

    if parsed_url.scheme not in ("http", "https") or not parsed_url.hostname:
        return Rejection(reason="url_invalid", raw_url=raw.link, raw_title=title_clean)

    if not is_domain_allowed(parsed_url.hostname, publisher.allowed_domains):
        return Rejection(reason="domain_not_allowed", raw_url=raw.link, raw_title=title_clean)

    # 3. Date validation & clamping
    published_at = parse_datetime_wat(raw.published_at, fetched_at=now)
    if is_stale_date(published_at, reference_time=now, max_days=7):
        return Rejection(reason="too_old", raw_url=raw.link, raw_title=title_clean)

    flags: list[str] = []

    # Flag date_suspect if raw was missing or had to be clamped
    if not raw.published_at or published_at == now:
        flags.append("date_suspect")

    # 4. Summary cleaning & truncation
    summary_clean: str | None = None
    if raw.summary:
        cleaned_summary = clean_html_text(raw.summary)
        if cleaned_summary:
            summary_clean = truncate_on_word_boundary(cleaned_summary, max_length=1000)

    # 5. Soft flags detection (spam & sponsored markers)
    combined_text = f"{title_clean} {summary_clean or ''}".lower()

    if any(marker in combined_text for marker in _SPONSORED_KEYWORDS):
        flags.append("sponsored_suspect")

    # Spam suspect: title has >20 chars and is largely uppercase or excessive punctuation
    if len(title_clean) > 20 and title_clean.isupper():
        flags.append("spam_suspect")

    # 6. Candidate image pick (first valid http/https candidate)
    image_url: str | None = None
    for candidate in raw.image_candidates:
        candidate_clean = candidate.strip()
        cand_scheme = urlsplit(candidate_clean).scheme.lower()
        if cand_scheme in ("http", "https"):
            image_url = candidate_clean
            break

    title_normalised = normalise_title(title_clean)
    url_hash = compute_url_hash(canonical_url)
    pub_id: int | str = publisher.id if publisher.id is not None else (publisher.slug or "default")
    content_hash = compute_content_hash(pub_id, title_normalised)

    return ValidatedEntry(
        raw_url=raw.link.strip(),
        canonical_url=canonical_url,
        url_hash=url_hash,
        content_hash=content_hash,
        title=title_clean,
        title_normalised=title_normalised,
        summary=summary_clean,
        published_at=published_at,
        guid=raw.guid.strip() if raw.guid else None,
        author=raw.author.strip() if raw.author else None,
        image_url=image_url,
        feed_categories=raw.feed_categories,
        flags=flags,
    )
