"""Stage 6 of the ingestion pipeline: Save article and update story cluster.

In Phase 2, articles are persisted with a single-article cluster and the feed's
default category. Full cross-publisher clustering and NLP classification
belong to Phase 3.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.ingestion.stages.validate import HOLD_FLAGS, ValidatedEntry
from app.models.articles import Article, ArticleCategory, ArticleFlag
from app.models.media import Image
from app.models.publishers import Feed
from app.models.stories import StoryCluster

logger = logging.getLogger(__name__)


def save_article(
    entry: ValidatedEntry,
    feed: Feed,
    *,
    fetched_at: datetime | None = None,
) -> Article | None:
    """Execute Stage 6: save article atomically in its own transaction/savepoint.

    Creates a 1-article StoryCluster, registers pending images, links default
    categories, and records any soft flags.
    """
    now = fetched_at or datetime.now(UTC)
    visibility = "held" if any(f in HOLD_FLAGS for f in entry.flags) else "visible"
    hidden_reason = (
        f"held_by_flag:{','.join(f for f in entry.flags if f in HOLD_FLAGS)}"
        if visibility == "held"
        else None
    )

    savepoint = db.session.begin_nested()
    try:
        # 1. Image record registration
        image_id: int | None = None
        if entry.image_url:
            img_hash = hashlib.sha256(entry.image_url.encode("utf-8")).hexdigest()
            existing_img = (
                db.session.execute(db.select(Image).where(Image.source_url_hash == img_hash))
                .scalars()
                .first()
            )
            if existing_img is not None:
                image_id = existing_img.id
            else:
                new_img = Image(
                    source_url=entry.image_url,
                    source_url_hash=img_hash,
                    status="pending",
                )
                db.session.add(new_img)
                db.session.flush()
                image_id = new_img.id

        # 2. Single-article StoryCluster
        cluster = StoryCluster(
            first_seen_at=entry.published_at,
            last_updated_at=entry.published_at,
            article_count=1,
            publisher_count=1,
            primary_category_id=feed.default_category_id,
            score=1.0,
            is_locked=False,
        )
        db.session.add(cluster)
        db.session.flush()

        # 3. Article record
        article = Article(
            publisher_id=feed.publisher_id,
            feed_id=feed.id,
            guid=entry.guid,
            url=entry.raw_url,
            canonical_url=entry.canonical_url,
            url_hash=entry.url_hash,
            content_hash=entry.content_hash,
            title=entry.title,
            title_normalised=entry.title_normalised,
            summary=entry.summary,
            image_id=image_id,
            visibility=visibility,
            hidden_reason=hidden_reason,
            author=entry.author,
            published_at=entry.published_at,
            fetched_at=now,
            story_cluster_id=cluster.id,
        )
        db.session.add(article)
        db.session.flush()

        # 4. Set lead article on cluster
        cluster.lead_article_id = article.id

        # 5. Link default feed category
        if feed.default_category_id:
            art_cat = ArticleCategory(
                article_id=article.id,
                category_id=feed.default_category_id,
                source="feed",
            )
            db.session.add(art_cat)

        # 6. Record soft flags
        for flag in entry.flags:
            flag_row = ArticleFlag(
                article_id=article.id,
                flag=flag,
                details=None,
            )
            db.session.add(flag_row)

        savepoint.commit()
        db.session.commit()

        logger.info(
            "article_saved_successfully",
            extra={
                "article_id": article.id,
                "feed_id": feed.id,
                "cluster_id": cluster.id,
                "visibility": visibility,
            },
        )
        return article

    except IntegrityError as exc:
        savepoint.rollback()
        logger.warning(
            "save_article_integrity_conflict",
            extra={"url_hash": entry.url_hash, "error": str(exc)},
        )
        # Check if already inserted by a concurrent worker
        existing = (
            db.session.execute(db.select(Article).where(Article.url_hash == entry.url_hash))
            .scalars()
            .first()
        )
        return existing
