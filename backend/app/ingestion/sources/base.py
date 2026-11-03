"""Base definitions for feed and sitemap source adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class RawEntry:
    """Raw article headline, link, and metadata extracted by a source adapter."""

    title: str
    link: str
    guid: str | None = None
    summary: str | None = None
    published_at: str | None = None
    author: str | None = None
    feed_categories: list[str] = field(default_factory=list)
    image_candidates: list[str] = field(default_factory=list)


@runtime_checkable
class SourceAdapter(Protocol):
    """Protocol implemented by every feed source adapter."""

    def parse(self, content: bytes, *, feed_url: str | None = None) -> list[RawEntry]:
        """Parse raw response bytes into a list of RawEntry objects."""
        ...
