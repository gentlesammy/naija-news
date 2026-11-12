"""Article persistence and deduplication services.

Implements Stage 4 (dedup levels 1-3) and Stage 6 (save article & update cluster)
per architecture.md §5, §7, and §8.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg.errors import UniqueViolation
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.core.cache import invalidate_after_commit
from app.core.entries import (
    HOLD_FLAGS,
    CategoryAssignment,
    ClassificationResult,
    TagAssignment,
    ValidatedEntry,
)
from app.core.text import normalise_text
from app.errors import Conflict, ValidationFailed
from app.extensions import db
from app.models.articles import Article, ArticleCategory, ArticleFlag, ArticleTag
from app.models.categories import UnmappedLabelObservation
from app.models.media import Image
from app.models.publishers import Feed, Publisher
from app.services import stories
from app.services.arrivals import register_public_arrivals
from app.services.cache_scopes import cluster_scopes as _article_scopes
from app.services.reviews import raise_item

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
    metadata_updated: bool = False


@dataclass(frozen=True)
class DedupResult:
    """Outcome of Stage 4 deduplication check."""

    is_duplicate: bool
    level: int | None = None
    existing_article: Article | None = None


def find_duplicate(entry: ValidatedEntry, feed: Feed) -> DedupResult:
    """Read-only Stage 4; URL matches require classification and a service save."""
    with db.session.no_autoflush:
        return _find_duplicate(entry, feed)


def _find_duplicate(entry: ValidatedEntry, feed: Feed) -> DedupResult:
    """Execute Stage 4: check if entry is a duplicate under levels 1, 2, or 3.

    Level 1: (feed_id, guid) - Same feed, skip.
    Level 2: url_hash - Global; caller classifies and saves additive metadata.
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
        return DedupResult(is_duplicate=True, level=2, existing_article=existing_url)

    existing_content = _existing_content(entry, feed.publisher_id)
    if existing_content is not None:
        return DedupResult(is_duplicate=True, level=3, existing_article=existing_content)

    return DedupResult(is_duplicate=False)


def _existing_content(entry: ValidatedEntry, publisher_id: int) -> Article | None:
    """Shared Level 3 rule; Stage 6 calls it only after acquiring the writer lock."""
    # Exclude short titles (< 4 words) or generic stoplist titles to avoid false merges
    word_count = len(entry.title_normalised.split())
    if word_count >= 4 and entry.title_normalised not in GENERIC_TITLE_STOPLIST:
        window_start = entry.published_at - timedelta(hours=72)
        window_end = entry.published_at + timedelta(hours=72)

        existing_content: Article | None = (
            db.session.execute(
                db.select(Article).where(
                    Article.publisher_id == publisher_id,
                    Article.content_hash == entry.content_hash,
                    # A late URL match must still take Level 2 merge/recovery,
                    # never be downgraded to a content-only skip.
                    Article.url_hash != entry.url_hash,
                    Article.published_at >= window_start,
                    Article.published_at <= window_end,
                )
            )
            .scalars()
            .first()
        )
        if existing_content is not None:
            return existing_content

    return None


def save_article(
    entry: ValidatedEntry,
    feed: Feed,
    *,
    classification: ClassificationResult | None = None,
    fetched_at: datetime | None = None,
    reference_time: datetime | None = None,
    register_refresh: Callable[[set[str]], None] = invalidate_after_commit,
) -> SaveResult:
    """Own the outer transaction for one article and all of its associations.

    Explicit classification activates cluster proposals. None retains singleton
    assignment and the feed default for explicit legacy callers. The pipeline
    always supplies classification and its separately tested Stage 7 registrar.
    Call with a clean owning session, never inside another service's savepoint.
    Failures roll back this transaction; callers may reuse the session afterward.
    """
    now = fetched_at or datetime.now(UTC)
    score_time = reference_time or now
    feed_id, publisher_id = feed.id, feed.publisher_id
    default_category_id = feed.default_category_id
    selected = (
        classification
        if classification is not None
        else ClassificationResult(
            categories=(CategoryAssignment(default_category_id, "feed"),)
            if default_category_id is not None
            else ()
        )
    )
    flags = sorted(set(entry.flags).union(selected.flags))
    if db.session().in_nested_transaction():
        raise Conflict("Article save must own the outer transaction.")
    try:
        stories.require_aware(entry.published_at)
        stories.require_aware(now)
        stories.require_aware(score_time)
        if any(not flag or len(flag) > 64 for flag in flags):
            raise ValidationFailed("Article flags must be nonempty codes of at most 64 characters.")
        if db.session.connection().get_isolation_level() != "READ COMMITTED":
            raise Conflict("Automatic assignment requires READ COMMITTED isolation.")
        stories.acquire_assignment_lock()
        # Protect source eligibility from disable/delete updates through commit.
        source = db.session.execute(
            db.select(Feed.id)
            .join(Publisher, Publisher.id == Feed.publisher_id)
            .where(Feed.id == feed_id, Publisher.id == publisher_id)
            .with_for_update(read=True, of=(Feed, Publisher))
        ).first()
        if source is None:
            raise Conflict("Article feed and publisher no longer match.")
        existing = _existing_article(entry, feed_id)
        if existing is not None:
            updated = _merge_duplicate(
                existing,
                entry,
                selected,
                feed_id=feed_id,
                now=now,
                score_time=score_time,
                register_refresh=register_refresh,
            )
            db.session.commit()
            return SaveResult(saved=False, article=existing, metadata_updated=updated)
        # Stage 4 is an optimistic read. A competing feed may have committed a
        # different URL with the same content while this transaction waited.
        # Level 3 remains a pure skip: no classification merge, reviews, or hooks.
        existing_content = _existing_content(entry, publisher_id)
        if existing_content is not None:
            db.session.commit()
            return SaveResult(saved=False, article=existing_content)
        with db.session.begin_nested():
            assignment = stories.choose_cluster(
                entry, classification, feed_id=feed_id, publisher_id=publisher_id
            )
            held_flags = [flag for flag in flags if flag in HOLD_FLAGS]
            article = Article(
                publisher_id=publisher_id,
                feed_id=feed_id,
                guid=entry.guid,
                url=entry.raw_url,
                canonical_url=entry.canonical_url,
                url_hash=entry.url_hash,
                content_hash=entry.content_hash,
                title=entry.title,
                title_normalised=entry.title_normalised,
                summary=entry.summary,
                image_id=_register_image(entry.image_url),
                author=entry.author,
                visibility="held" if held_flags else "visible",
                hidden_reason=f"held_by_flag:{','.join(held_flags)}" if held_flags else None,
                published_at=entry.published_at,
                fetched_at=now,
                story_cluster_id=assignment.cluster.id,
            )
            db.session.add(article)
            db.session.flush()
            _persist_classification(article.id, selected)
            db.session.add_all(ArticleFlag(article_id=article.id, flag=f) for f in flags)
            if flags:
                raise_item(
                    "article_flag",
                    "article",
                    article.id,
                    reason="Article has ingestion review flags.",
                    details={"flags": flags},
                    priority=int(bool(held_flags)),
                )
            _record_observations(entry, selected, feed_id=feed_id, observed_at=now)
            db.session.flush()
            register_public_arrivals([article.id])
            stories.recompute_cluster(assignment.cluster.id, reference_time=score_time)
            stories.record_assignment_reviews(assignment)
            register_refresh(_article_scopes(assignment.cluster.id))
            saved_metadata = {
                "article_id": article.id,
                "feed_id": feed_id,
                "cluster_id": article.story_cluster_id,
                "visibility": article.visibility,
            }
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        constraint = (
            exc.orig.diag.constraint_name if isinstance(exc.orig, UniqueViolation) else None
        )
        if constraint in {"uq_articles_url_hash", "uq_articles_feed_id_guid"}:
            try:
                stories.acquire_assignment_lock()
                existing = _existing_article(entry, feed_id, constraint=constraint)
                if existing is not None:
                    updated = _merge_duplicate(
                        existing,
                        entry,
                        selected,
                        feed_id=feed_id,
                        now=now,
                        score_time=score_time,
                        register_refresh=register_refresh,
                    )
                    db.session.commit()
                    return SaveResult(saved=False, article=existing, metadata_updated=updated)
            except Exception:
                db.session.rollback()
                logger.exception("article_duplicate_recovery_failed", extra={"feed_id": feed_id})
                raise
        db.session.rollback()
        logger.exception("article_save_integrity_failure", extra={"feed_id": feed_id})
        raise
    except Exception:
        db.session.rollback()
        logger.exception("article_save_failed", extra={"feed_id": feed_id})
        raise
    logger.info("article_saved_successfully", extra=saved_metadata)
    return SaveResult(saved=True, article=article)


def existing_manual_assignments(article_id: int) -> ClassificationResult:
    """Scalar manual provenance for Stage 5; never retain ORM instances in proposals."""
    with db.session.no_autoflush:
        categories = db.session.execute(
            db.select(ArticleCategory.category_id).where(
                ArticleCategory.article_id == article_id, ArticleCategory.source == "manual"
            )
        ).scalars()
        tags = db.session.execute(
            db.select(ArticleTag.tag_id).where(
                ArticleTag.article_id == article_id, ArticleTag.source == "manual"
            )
        ).scalars()
        return ClassificationResult(
            categories=tuple(CategoryAssignment(i, "manual") for i in categories),
            tags=tuple(TagAssignment(i, "manual") for i in tags),
        )


def _merge_duplicate(
    article: Article,
    entry: ValidatedEntry,
    selected: ClassificationResult,
    *,
    feed_id: int,
    now: datetime,
    score_time: datetime,
    register_refresh: Callable[[set[str]], None],
) -> bool:
    # GUID replay remains a level-1 skip, including named-constraint recovery.
    if entry.guid is not None and article.feed_id == feed_id and article.guid == entry.guid:
        return False
    changed = False
    categories = {
        link.category_id: link
        for link in db.session.execute(
            db.select(ArticleCategory).where(ArticleCategory.article_id == article.id)
        ).scalars()
    }
    tags = {
        link.tag_id: link
        for link in db.session.execute(
            db.select(ArticleTag).where(ArticleTag.article_id == article.id)
        ).scalars()
    }
    for category in selected.categories:
        current = categories.get(category.category_id)
        if current is None:
            current = ArticleCategory(
                article_id=article.id, category_id=category.category_id, source=category.source
            )
            db.session.add(current)
            categories[category.category_id] = current
            changed = True
        elif current.source != "manual" and (
            category.source == "manual"
            or (category.source == "feed" and current.source == "keyword")
        ):
            current.source = category.source
            changed = True
    for tag in selected.tags:
        current_tag = tags.get(tag.tag_id)
        if current_tag is None:
            current_tag = ArticleTag(article_id=article.id, tag_id=tag.tag_id, source=tag.source)
            db.session.add(current_tag)
            tags[tag.tag_id] = current_tag
            changed = True
        elif current_tag.source != "manual" and tag.source == "manual":
            current_tag.source = "manual"
            changed = True
    _record_observations(entry, selected, feed_id=feed_id, observed_at=now)
    if changed:
        db.session.flush()
        stories.recompute_cluster(article.story_cluster_id, reference_time=score_time)
        register_refresh(_article_scopes(article.story_cluster_id))
    return changed


def _existing_article(
    entry: ValidatedEntry, feed_id: int, *, constraint: str | None = None
) -> Article | None:
    if entry.guid is not None and constraint != "uq_articles_url_hash":
        existing: Article | None = db.session.execute(
            db.select(Article)
            .where(Article.feed_id == feed_id, Article.guid == entry.guid)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if existing is not None:
            return existing
    if constraint == "uq_articles_feed_id_guid":
        return None
    result: Article | None = db.session.execute(
        db.select(Article)
        .where(Article.url_hash == entry.url_hash)
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    return result


def _register_image(source_url: str | None) -> int | None:
    if not source_url:
        return None
    url_hash = hashlib.sha256(source_url.encode("utf-8")).hexdigest()
    image_id = db.session.execute(
        insert(Image)
        .values(source_url=source_url, source_url_hash=url_hash, status="pending")
        .on_conflict_do_nothing(index_elements=[Image.source_url_hash])
        .returning(Image.id)
    ).scalar_one_or_none()
    if image_id is None:
        image_id = db.session.execute(
            db.select(Image.id).where(Image.source_url_hash == url_hash)
        ).scalar_one()
    return int(image_id)


def _persist_classification(article_id: int, classification: ClassificationResult) -> None:
    categories: dict[int, str] = {}
    tags: dict[int, str] = {}
    for category in classification.categories:
        if category.category_id not in categories or category.source == "manual":
            categories[category.category_id] = category.source
    for tag in classification.tags:
        if tag.tag_id not in tags or tag.source == "manual":
            tags[tag.tag_id] = tag.source
    db.session.add_all(
        ArticleCategory(article_id=article_id, category_id=k, source=v)
        for k, v in categories.items()
    )
    db.session.add_all(
        ArticleTag(article_id=article_id, tag_id=k, source=v) for k, v in tags.items()
    )


def _record_observations(
    entry: ValidatedEntry,
    classification: ClassificationResult,
    *,
    feed_id: int,
    observed_at: datetime,
) -> None:
    labels = {normalise_text(label)[:100].strip() for label in classification.unmapped_labels}
    for label in sorted(labels - {""}):
        db.session.execute(
            insert(UnmappedLabelObservation)
            .values(
                feed_id=feed_id,
                source_label_normalised=label,
                article_url_hash=entry.url_hash,
                observed_day=observed_at.astimezone(UTC).date(),
                sample_title=entry.title[:500],
            )
            .on_conflict_do_nothing(constraint="uq_unmapped_label_article_day")
        )


def list_public_articles(**query: Any) -> dict[str, Any]:
    from app.services.public_articles import list_articles
    from app.services.public_cache import read_public

    return read_public("v1.articles.list", lambda: list_articles(**query), **query)


def get_public_article_detail(article_id: int) -> dict[str, Any]:
    from app.services.public_articles import article_detail
    from app.services.public_cache import read_public

    return read_public(
        "v1.articles.detail", lambda: article_detail(article_id), article_id=article_id
    )
