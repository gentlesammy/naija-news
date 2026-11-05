"""Layer-independent ingestion values; no ORM, HTTP, or Celery dependencies."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

HOLD_FLAGS: frozenset[str] = frozenset({"sponsored_suspect", "spam_suspect"})


@dataclass(frozen=True)
class ValidatedEntry:
    """Stage 3 output. Lists remain compatible with the existing ingestion API."""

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
class CategoryAssignment:
    """Ordered category selection and the provenance to persist with its link."""

    category_id: int
    source: Literal["feed", "keyword", "manual"]


@dataclass(frozen=True)
class TagAssignment:
    """An entity selection and its provenance, independent of a Tag model."""

    tag_id: int
    source: Literal["alias_match", "feed_category", "manual"]


@dataclass(frozen=True)
class ClassificationResult:
    """Stage 5 output; flags are additions to the validated entry's flags.

    Category order is significant. Unmapped labels are normalized plain strings;
    persistence adds the feed, article hash, UTC day, and bounded headline sample.
    """

    categories: tuple[CategoryAssignment, ...] = ()
    tags: tuple[TagAssignment, ...] = ()
    flags: tuple[str, ...] = ()
    unmapped_labels: tuple[str, ...] = ()
