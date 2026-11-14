"""RSS 2.0 and Atom feed source adapter."""

from __future__ import annotations

import logging
from typing import Any

import feedparser

from app.ingestion.sources.base import RawEntry

logger = logging.getLogger(__name__)


def _extract_categories(entry: dict[str, Any]) -> list[str]:
    """Extract raw feed categories / tags from entry."""
    categories: list[str] = []
    seen: set[str] = set()

    for tag in entry.get("tags", []):
        if isinstance(tag, dict):
            term = tag.get("term") or tag.get("label")
        elif isinstance(tag, str):
            term = tag
        else:
            term = None

        if term and isinstance(term, str):
            clean = term.strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                categories.append(clean)

    return categories


def _extract_summary(entry: dict[str, Any]) -> str | None:
    """Extract entry summary / description text."""
    # Check summary / description
    summary = entry.get("summary") or entry.get("description")
    if isinstance(summary, str) and summary.strip():
        return summary.strip()

    # Check content values
    for content_item in entry.get("content", []):
        if isinstance(content_item, dict):
            val = content_item.get("value")
            if isinstance(val, str) and val.strip():
                return val.strip()

    return None


class RSSSourceAdapter:
    """Adapter for parsing RSS 2.0 and Atom feeds."""

    def parse(self, content: bytes, *, feed_url: str | None = None) -> list[RawEntry]:
        """Parse RSS/Atom bytes into RawEntry objects with bozo fault tolerance."""
        parsed = feedparser.parse(content)

        if parsed.bozo:
            exc = getattr(parsed, "bozo_exception", None)
            logger.warning(
                "malformed_feed_detected",
                extra={"feed_url": feed_url, "bozo_exception": str(exc)},
            )

        entries = getattr(parsed, "entries", [])
        results: list[RawEntry] = []

        for entry in entries:
            title = str(entry.get("title", "")).strip()
            link = str(entry.get("link", "")).strip()
            guid = entry.get("id") or entry.get("guid") or link or None
            if isinstance(guid, str):
                guid = guid.strip()

            summary = _extract_summary(entry)
            published_at = (
                entry.get("published")
                or entry.get("pubDate")
                or entry.get("updated")
                or entry.get("created")
            )
            if isinstance(published_at, str):
                published_at = published_at.strip()

            author = entry.get("author")
            if not author and entry.get("authors"):
                author_item = entry["authors"][0]
                if isinstance(author_item, dict):
                    author = author_item.get("name")
            if isinstance(author, str):
                author = author.strip()

            categories = _extract_categories(entry)

            results.append(
                RawEntry(
                    title=title,
                    link=link,
                    guid=guid,
                    summary=summary,
                    published_at=published_at,
                    author=author,
                    feed_categories=categories,
                )
            )

        return results
