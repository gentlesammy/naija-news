"""Stage 4 of the ingestion pipeline: Check for existing article.

Implements the three-level deduplication strategy from architecture.md §8:
- Level 1: (feed_id, guid)
- Level 2: url_hash (global across all feeds)
- Level 3: content_hash within 72 hours for the same publisher
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from app.extensions import db
from app.ingestion.stages.validate import ValidatedEntry
from app.models.articles import Article, ArticleCategory
from app.models.publishers import Feed

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DedupResult:
    """Outcome of Stage 4 deduplication check."""

    is_duplicate: bool
    level: int | None = None
    existing_article: Article | None = None


def check_duplicate(entry: ValidatedEntry, feed: Feed) -> DedupResult:
    """Execute Stage 4: check if entry is a duplicate under levels 1, 2, or 3."""
    # Level 1: Same feed, same GUID
    if entry.guid:
        existing_guid = (
            db.session.execute(
                db.select(Article).where(
                    Article.feed_id == feed.id,
                    Article.guid == entry.guid,
                )
            )
            .scalars()
            .first()
        )
        if existing_guid is not None:
            return DedupResult(is_duplicate=True, level=1, existing_article=existing_guid)

    # Level 2: Global url_hash match
    existing_url = (
        db.session.execute(db.select(Article).where(Article.url_hash == entry.url_hash))
        .scalars()
        .first()
    )
    if existing_url is not None:
        # Merge feed's default category if not already linked
        if feed.default_category_id:
            already_linked = (
                db.session.execute(
                    db.select(ArticleCategory).where(
                        ArticleCategory.article_id == existing_url.id,
                        ArticleCategory.category_id == feed.default_category_id,
                    )
                )
                .scalars()
                .first()
            )
            if already_linked is None:
                new_link = ArticleCategory(
                    article_id=existing_url.id,
                    category_id=feed.default_category_id,
                    source="feed",
                )
                db.session.add(new_link)
                db.session.flush()
                logger.info(
                    "dedup_level2_category_merged",
                    extra={
                        "article_id": existing_url.id,
                        "category_id": feed.default_category_id,
                    },
                )
        return DedupResult(is_duplicate=True, level=2, existing_article=existing_url)

    # Level 3: content_hash within 72 hours for the same publisher
    # Exclude short titles (< 4 words) to avoid false merges on generic headlines
    word_count = len(entry.title_normalised.split())
    if word_count >= 4:
        window_start = entry.published_at - timedelta(hours=72)
        window_end = entry.published_at + timedelta(hours=72)

        existing_content = (
            db.session.execute(
                db.select(Article).where(
                    Article.publisher_id == feed.publisher_id,
                    Article.content_hash == entry.content_hash,
                    Article.published_at >= window_start,
                    Article.published_at <= window_end,
                )
            )
            .scalars()
            .first()
        )
        if existing_content is not None:
            return DedupResult(is_duplicate=True, level=3, existing_article=existing_content)

    return DedupResult(is_duplicate=False)
