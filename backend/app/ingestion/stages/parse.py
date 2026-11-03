"""Stage 2 of the ingestion pipeline: Parse headline, URL, and metadata.

Delegates to the registered SourceAdapter for the feed's source_type.
"""

from __future__ import annotations

import logging

from app.ingestion.sources import RawEntry, get_adapter

logger = logging.getLogger(__name__)


def parse_source(
    source_type: str,
    content: bytes,
    *,
    feed_url: str | None = None,
) -> list[RawEntry]:
    """Execute Stage 2: parse raw feed or sitemap bytes into RawEntry objects."""
    adapter = get_adapter(source_type)
    entries = adapter.parse(content, feed_url=feed_url)
    logger.info(
        "stage2_parse_completed",
        extra={"source_type": source_type, "feed_url": feed_url, "count": len(entries)},
    )
    return entries
