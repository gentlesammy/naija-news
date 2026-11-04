"""Article persistence and deduplication services.

Implements Stage 4 (dedup levels 1-3) and Stage 6 (save article & update cluster)
per architecture.md §5, §7, and §8.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.ingestion.stages.validate import HOLD_FLAGS, ValidatedEntry
from app.models.articles import Article, ArticleCategory, ArticleFlag
from app.models.media import Image
from app.models.publishers import Feed
from app.models.stories import StoryCluster

logger = logging.getLogger(__name__)

# Stoplist for Level 3 deduplication (generic headlines that should not merge)
GENERIC_TITLE_STOPLIST: frozenset[str] = frozenset(
    {
        "live updates",
        "breaking news",
        "photo gallery",
        "opinion",
        "editorial",
        "daily trust",
        "latest news",
        "top stories",
    }
)


@dataclass(frozen=True)
class SaveResult:
    """Outcome of Stage 6 persistence."""

    saved: bool
    article: Article | None = None


@dataclass(frozen=True)
class DedupResult:
    """Outcome of Stage 4 deduplication check."""

    is_duplicate: bool
    level: int | None = None
    existing_article: Article | None = None


def find_duplicate(entry: ValidatedEntry, feed: Feed) -> DedupResult:
    """Execute Stage 4: check if entry is a duplicate under levels 1, 2, or 3.

    Level 1: (feed_id, guid) - Same feed, skip.
    Level 2: url_hash - Global, merge category, skip.
    Level 3: content_hash within 72 hours for the same publisher - Skip.
    """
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
                savepoint = db.session.begin_nested()
                try:
                    new_link = ArticleCategory(
                        article_id=existing_url.id,
                        category_id=feed.default_category_id,
                        source="feed",
                    )
                    db.session.add(new_link)
                    db.session.flush()
                    savepoint.commit()
                    logger.info(
                        "dedup_level2_category_merged",
                        extra={
                            "article_id": existing_url.id,
                            "category_id": feed.default_category_id,
                        },
                    )
                except IntegrityError:
                    savepoint.rollback()

        return DedupResult(is_duplicate=True, level=2, existing_article=existing_url)

    # Level 3: content_hash within 72 hours for the same publisher
    # Exclude short titles (< 4 words) or generic stoplist titles to avoid false merges
    word_count = len(entry.title_normalised.split())
    if word_count >= 4 and entry.title_normalised not in GENERIC_TITLE_STOPLIST:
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


def save_article(
    entry: ValidatedEntry,
    feed: Feed,
    *,
    fetched_at: datetime | None = None,
) -> SaveResult:
    """Execute Stage 6: save article atomically in its own transaction/savepoint.

    Creates a 1-article StoryCluster, registers pending images, links default
    categories, and records any soft flags.

    Returns SaveResult(saved=True, article=...) on new save, or
    SaveResult(saved=False, article=existing) on concurrent conflict.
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
        return SaveResult(saved=True, article=article)

    except IntegrityError as exc:
        savepoint.rollback()
        logger.warning(
            "save_article_integrity_conflict",
            extra={"url_hash": entry.url_hash, "error": str(exc)},
        )
        existing = (
            db.session.execute(db.select(Article).where(Article.url_hash == entry.url_hash))
            .scalars()
            .first()
        )
        return SaveResult(saved=False, article=existing)
