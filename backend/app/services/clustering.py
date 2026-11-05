"""Read-only Stage 6 assignment proposals; atomic mutation follows in Stage 3.5."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from flask import current_app
from sqlalchemy import BigInteger, Float, Select, cast, func, literal, or_, select, true

from app.core.entries import HOLD_FLAGS, ClassificationResult, ValidatedEntry
from app.errors import ValidationFailed
from app.extensions import db
from app.models.articles import Article, ArticleTag
from app.models.publishers import Feed, Publisher
from app.models.stories import StoryCluster
from app.models.tags import Tag


@dataclass(frozen=True)
class ClusteringInput:
    publisher_id: int
    feed_id: int
    title_normalised: str
    published_at: datetime
    primary_category_id: int | None = None
    tag_ids: frozenset[int] = frozenset()
    visibility: str = "visible"
    duplicate_of_id: int | None = None


@dataclass(frozen=True)
class ClusteringSettings:
    title_weight: float
    tag_weight: float
    join_threshold: float
    suggestion_threshold: float
    window_hours: float
    batch_size: int

    @classmethod
    def from_app(cls) -> "ClusteringSettings":
        config = current_app.config
        return cls(
            float(config["CLUSTERING_TITLE_WEIGHT"]),
            float(config["CLUSTERING_TAG_WEIGHT"]),
            float(config["CLUSTERING_JOIN_THRESHOLD"]),
            float(config["CLUSTERING_SUGGESTION_THRESHOLD"]),
            float(config["CLUSTERING_WINDOW_HOURS"]),
            int(config["CLUSTERING_BATCH_SIZE"]),
        )


@dataclass(frozen=True)
class ScoredCandidate:
    article_id: int
    cluster_id: int
    title_similarity: float
    tag_jaccard: float
    score: float


@dataclass(frozen=True)
class ClusterProposal:
    action: Literal["join", "suggest", "new"]
    best_candidate: ScoredCandidate | None = None
    candidates_considered: int = 0


def combine_score(
    title_similarity: float, tag_jaccard: float, settings: ClusteringSettings
) -> float:
    """Normalize insignificant float arithmetic noise at threshold boundaries."""
    return round(settings.title_weight * title_similarity + settings.tag_weight * tag_jaccard, 12)


def proposal_for(
    best: ScoredCandidate | None, count: int, settings: ClusteringSettings
) -> ClusterProposal:
    if best is not None and best.score >= settings.join_threshold:
        return ClusterProposal("join", best, count)
    if best is not None and best.score >= settings.suggestion_threshold:
        return ClusterProposal("suggest", best, count)
    return ClusterProposal("new", best, count)


def candidate_statement(
    incoming: ClusteringInput,
    active_tag_ids: frozenset[int],
    settings: ClusteringSettings,
) -> Select[int, int, float, int, int]:
    """Indexed time window plus per-article indexed tag counts in one query.

    No default pg_trgm '%' filter: at high tag overlap it would discard valid
    matches with title similarity below its default 0.3 threshold. No top-N
    prelimit can discard a better weighted match before Jaccard is evaluated.
    """
    tag_stats = (
        select(
            func.count(ArticleTag.tag_id).label("tag_count"),
            func.count(ArticleTag.tag_id).filter(Tag.id.in_(active_tag_ids)).label("shared_count"),
        )
        .join(Tag, Tag.id == ArticleTag.tag_id)
        .where(ArticleTag.article_id == Article.id, Tag.is_active.is_(True))
        .correlate(Article)
        .lateral("candidate_tags")
    )
    window = timedelta(hours=settings.window_hours)
    primary_matches = (
        StoryCluster.primary_category_id == incoming.primary_category_id
        if incoming.primary_category_id is not None
        else literal(False)
    )
    return (
        select(
            Article.id,
            Article.story_cluster_id,
            cast(func.similarity(Article.title_normalised, incoming.title_normalised), Float),
            cast(tag_stats.c.tag_count, BigInteger),
            cast(tag_stats.c.shared_count, BigInteger),
        )
        .join(StoryCluster, StoryCluster.id == Article.story_cluster_id)
        .join(Feed, Feed.id == Article.feed_id)
        .join(Publisher, Publisher.id == Article.publisher_id)
        .join(tag_stats, true())
        .where(
            Article.publisher_id != incoming.publisher_id,
            Article.published_at >= incoming.published_at - window,
            Article.published_at <= incoming.published_at + window,
            Article.visibility == "visible",
            Article.duplicate_of_id.is_(None),
            Feed.is_active.is_(True),
            Publisher.is_active.is_(True),
            Feed.publisher_id == Article.publisher_id,
            StoryCluster.is_locked.is_(False),
            or_(primary_matches, tag_stats.c.shared_count >= 2),
        )
    )


def propose_cluster(incoming: ClusteringInput) -> ClusterProposal:
    """Return a deterministic proposal without commits, locks, or autoflush.

    Stage 3.5 must call this AFTER acquiring its transaction-scoped advisory lock
    and must recheck eligibility while saving. A proposal does not reserve a
    cluster or provide concurrency-safe assignment by itself.
    """
    if incoming.published_at.tzinfo is None or incoming.published_at.utcoffset() is None:
        raise ValidationFailed("Clustering requires a timezone-aware publication timestamp.")
    if incoming.visibility != "visible" or incoming.duplicate_of_id is not None:
        return ClusterProposal("new")
    settings = ClusteringSettings.from_app()
    with db.session.no_autoflush:
        eligible = db.session.execute(
            db.select(Feed.id)
            .join(Publisher, Publisher.id == Feed.publisher_id)
            .where(
                Feed.id == incoming.feed_id,
                Publisher.id == incoming.publisher_id,
                Feed.is_active.is_(True),
                Publisher.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if eligible is None:
            return ClusterProposal("new")
        active_tags = (
            frozenset(
                db.session.execute(
                    db.select(Tag.id).where(Tag.id.in_(incoming.tag_ids), Tag.is_active.is_(True))
                ).scalars()
            )
            if incoming.tag_ids
            else frozenset()
        )
        statement = candidate_statement(incoming, active_tags, settings)
        rows = db.session.execute(statement.execution_options(yield_per=settings.batch_size))
        best: ScoredCandidate | None = None
        count = 0
        try:
            for article_id, cluster_id, similarity, tag_count, shared in rows:
                count += 1
                union = len(active_tags) + tag_count - shared
                jaccard = shared / union if union else 0.0
                score = combine_score(float(similarity), jaccard, settings)
                candidate = ScoredCandidate(
                    article_id, cluster_id, float(similarity), jaccard, score
                )
                if best is None or (-candidate.score, candidate.article_id) < (
                    -best.score,
                    best.article_id,
                ):
                    best = candidate
        finally:
            rows.close()
    return proposal_for(best, count, settings)


def propose_for_entry(
    entry: ValidatedEntry,
    classification: ClassificationResult,
    *,
    publisher_id: int,
    feed_id: int,
    visibility: str = "visible",
    duplicate_of_id: int | None = None,
) -> ClusterProposal:
    """Translate Stage 3/5 values without allowing a hold flag to be overridden."""
    if HOLD_FLAGS.intersection((*entry.flags, *classification.flags)):
        visibility = "held"
    primary = classification.categories[0].category_id if classification.categories else None
    return propose_cluster(
        ClusteringInput(
            publisher_id,
            feed_id,
            entry.title_normalised,
            entry.published_at,
            primary,
            frozenset(tag.tag_id for tag in classification.tags),
            visibility,
            duplicate_of_id,
        )
    )
