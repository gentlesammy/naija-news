"""Stage 4 of the ingestion pipeline: Check for existing article.

Implements the three-level deduplication strategy from architecture.md §8:
- Level 1: (feed_id, guid)
- Level 2: url_hash (global across all feeds)
- Level 3: content_hash within 72 hours for the same publisher

Delegates to services.articles.find_duplicate per architecture.md §5 and §8.
"""

from __future__ import annotations

from app.ingestion.stages.validate import ValidatedEntry
from app.models.articles import Article
from app.models.publishers import Feed
from app.services.articles import (
    GENERIC_TITLE_STOPLIST,
    DedupResult,
    find_duplicate,
)

# Alias check_duplicate to find_duplicate for backward compatibility
check_duplicate = find_duplicate

__all__ = [
    "GENERIC_TITLE_STOPLIST",
    "Article",
    "DedupResult",
    "Feed",
    "ValidatedEntry",
    "check_duplicate",
    "find_duplicate",
]
