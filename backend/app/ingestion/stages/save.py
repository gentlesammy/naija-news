"""Stage 6 of the ingestion pipeline: Save article and update story cluster.

Delegates to services.articles.save_article per architecture.md §5 and §7.
"""

from __future__ import annotations

from app.ingestion.stages.validate import HOLD_FLAGS, ValidatedEntry
from app.models.articles import Article
from app.models.publishers import Feed
from app.services.articles import SaveResult, save_article

__all__ = [
    "HOLD_FLAGS",
    "Article",
    "Feed",
    "SaveResult",
    "ValidatedEntry",
    "save_article",
]
