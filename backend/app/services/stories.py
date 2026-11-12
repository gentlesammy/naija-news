"""Cluster assignment and aggregate helpers; the owning service commits."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from flask import current_app
from sqlalchemy import BigInteger, Select, func, literal, select

from app.core.entries import ClassificationResult, ValidatedEntry
from app.errors import Conflict, NotFound, ValidationFailed
from app.extensions import db
from app.models.articles import Article, ArticleCategory
from app.models.categories import Category
from app.models.publishers import Feed, Publisher
from app.models.stories import StoryCluster
from app.services.clustering import ClusterProposal, propose_for_entry
from app.services.public_eligibility import eligible_article_ids
from app.services.reviews import raise_item, suggest_cluster

# Stable signed-bigint key, shared by every cluster-membership writer. Not an env setting.
ASSIGNMENT_LOCK_KEY = 0x4E41494A41535452


def require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValidationFailed("Story timestamps must be timezone-aware.")


def acquire_assignment_lock() -> None:
    """Acquire outside entry savepoints; release only on outer commit/rollback.

    The save service uses PostgreSQL READ COMMITTED so a waiter sees its
    predecessor's committed article on the subsequent candidate SELECT.
    """
    if db.session.connection().get_isolation_level() != "READ COMMITTED":
        raise Conflict("Story membership writers require READ COMMITTED isolation.")
    with db.session.no_autoflush:
        db.session.execute(
            select(func.pg_advisory_xact_lock(literal(ASSIGNMENT_LOCK_KEY, type_=BigInteger)))
        )


@dataclass(frozen=True)
class StoryAssignment:
    cluster: StoryCluster
    proposal: ClusterProposal


def choose_cluster(
    entry: ValidatedEntry,
    classification: ClassificationResult | None,
    *,
    feed_id: int,
    publisher_id: int,
) -> StoryAssignment:
    """Caller holds the advisory lock. None preserves the pre-Stage-5 singleton path."""
    proposal = (
        propose_for_entry(entry, classification, feed_id=feed_id, publisher_id=publisher_id)
        if classification is not None
        else ClusterProposal("new")
    )
    best = proposal.best_candidate
    if proposal.action == "join" and best is not None:
        cluster = db.session.execute(
            select(StoryCluster)
            .where(StoryCluster.id == best.cluster_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        # Recheck the proposal against current rows while preventing concurrent
        # disable/hide/delete updates until the owning save commits.
        eligible = db.session.execute(
            select(Article.id)
            .join(Feed, Feed.id == Article.feed_id)
            .join(Publisher, Publisher.id == Article.publisher_id)
            .where(
                Article.id == best.article_id,
                Article.story_cluster_id == best.cluster_id,
                Article.visibility == "visible",
                Article.duplicate_of_id.is_(None),
                Feed.is_active.is_(True),
                Publisher.is_active.is_(True),
                Feed.publisher_id == Article.publisher_id,
            )
            .with_for_update(read=True, of=(Article, Feed, Publisher))
        ).first()
        if cluster is not None and not cluster.is_locked and eligible is not None:
            return StoryAssignment(cluster, proposal)
        proposal = ClusterProposal("new")
    cluster = StoryCluster(
        first_seen_at=entry.published_at,
        last_updated_at=entry.published_at,
        article_count=0,
        publisher_count=0,
        primary_category_id=None,
        lead_article_id=None,
        score=0.0,
        is_locked=False,
    )
    db.session.add(cluster)
    db.session.flush()
    return StoryAssignment(cluster, proposal)


def eligible_member_ids(cluster_id: int) -> Select[int]:
    return eligible_article_ids().where(Article.story_cluster_id == cluster_id)


def decayed_score(publisher_count: int, updated_at: datetime, reference_time: datetime) -> float:
    require_aware(updated_at)
    require_aware(reference_time)
    half_life = float(current_app.config["CLUSTERING_SCORE_HALF_LIFE_HOURS"])
    age = max(0.0, (reference_time - updated_at).total_seconds() / 3600)
    return float(publisher_count**0.8 * 2 ** (-age / half_life))


def recompute_cluster(cluster_id: int, *, reference_time: datetime) -> StoryCluster:
    """Repair public metadata, preserving membership and a valid locked manual lead.

    Caller holds the assignment lock and has flushed its membership/link changes.
    This helper does not commit. Phase 4 must evaluate decay at read time too.
    """
    require_aware(reference_time)
    cluster: StoryCluster | None = db.session.execute(
        select(StoryCluster)
        .where(StoryCluster.id == cluster_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if cluster is None:
        raise NotFound("Story cluster not found.")
    members = eligible_member_ids(cluster_id)
    count, publishers, earliest, latest = db.session.execute(
        select(
            func.count(Article.id),
            func.count(func.distinct(Article.publisher_id)),
            func.min(Article.published_at),
            func.max(Article.published_at),
        ).where(Article.id.in_(members))
    ).one()
    cluster.article_count = int(count)
    cluster.publisher_count = int(publishers)
    if not count:
        cluster.lead_article_id = None
        cluster.primary_category_id = None
        cluster.score = 0.0
        return cluster
    if earliest is None or latest is None:
        raise ValidationFailed("Eligible story members require publication timestamps.")
    cluster.first_seen_at = earliest
    cluster.last_updated_at = latest
    cluster.primary_category_id = db.session.execute(
        select(Category.id)
        .join(ArticleCategory, ArticleCategory.category_id == Category.id)
        .where(ArticleCategory.article_id.in_(members))
        .group_by(Category.id, Category.sort_order, Category.slug)
        .order_by(func.count().desc(), Category.sort_order, Category.slug, Category.id)
        .limit(1)
    ).scalar_one_or_none()
    valid_manual_lead = (
        cluster.is_locked
        and cluster.lead_article_id is not None
        and (
            db.session.execute(
                select(Article.id).where(
                    Article.id == cluster.lead_article_id, Article.id.in_(members)
                )
            ).first()
            is not None
        )
    )
    if not valid_manual_lead:
        cluster.lead_article_id = db.session.execute(
            select(Article.id)
            .where(Article.id.in_(members))
            .order_by(
                Article.image_id.is_not(None).desc(),
                func.coalesce(func.length(func.trim(Article.summary)) > 0, False).desc(),
                Article.published_at,
                Article.id,
            )
            .limit(1)
        ).scalar_one()
    cluster.score = decayed_score(int(publishers), latest, reference_time)
    return cluster


def record_assignment_reviews(assignment: StoryAssignment) -> None:
    """Bounded details, one open review per story/type, no independent commits."""
    cluster = assignment.cluster
    proposal = assignment.proposal
    if proposal.action == "suggest" and proposal.best_candidate is not None:
        suggest_cluster(
            cluster.id, proposal.best_candidate.cluster_id, proposal.best_candidate.score
        )
    count, earliest, latest = db.session.execute(
        select(
            func.count(Article.id), func.min(Article.published_at), func.max(Article.published_at)
        ).where(Article.story_cluster_id == cluster.id)
    ).one()
    span = (latest - earliest).total_seconds() / 3600 if latest and earliest else 0.0
    if count > 15 or span > 48:
        raise_item(
            "large_cluster",
            "story_cluster",
            cluster.id,
            reason="Story membership exceeds the automatic review bounds.",
            details={"article_count": int(count), "span_hours": span},
            priority=1,
        )


def list_public_stories(**query: Any) -> dict[str, Any]:
    from app.services.public_cache import read_public
    from app.services.public_stories import list_stories

    return read_public("v1.stories.list", lambda: list_stories(**query), **query)


def get_public_story_detail(story_id: int, **query: Any) -> dict[str, Any]:
    from app.services.public_cache import read_public
    from app.services.public_stories import story_detail

    return read_public(
        "v1.stories.detail", lambda: story_detail(story_id, **query), story_id=story_id, **query
    )
