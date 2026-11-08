"""Service-owned retention, public aggregate repair, and commit-only invalidation."""

import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Delete, Select, func
from sqlalchemy.orm import InstrumentedAttribute

from app.core.cache import invalidate_after_commit
from app.errors import Conflict, ValidationFailed
from app.extensions import db
from app.models.articles import Article
from app.models.categories import UnmappedLabelObservation
from app.models.media import Image
from app.models.publishers import FetchRun, RejectedItem
from app.models.stories import StoryCluster
from app.services.cache_scopes import cluster_scopes
from app.services.stories import acquire_assignment_lock, recompute_cluster, require_aware

DEFAULT_ARTICLE_RETENTION_DAYS = 180
DEFAULT_LOG_RETENTION_DAYS = 30
BATCH_SIZE = 1000
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetentionResult:
    articles_pruned: int
    clusters_pruned: int
    images_pruned: int
    fetch_runs_pruned: int
    rejected_items_pruned: int
    dry_run: bool
    observations_pruned: int = 0


def _delete_batches(
    query: Select[tuple[int]],
    statement: Delete,
    column: InstrumentedAttribute[int],
    batch_size: int,
) -> int:
    total = 0
    while ids := list(db.session.execute(query.limit(batch_size)).scalars()):
        db.session.execute(statement.where(column.in_(ids)))
        db.session.flush()
        total += len(ids)
    return total


def prune_expired_data(
    *,
    reference_time: datetime | None = None,
    dry_run: bool = False,
    article_retention_days: int = DEFAULT_ARTICLE_RETENTION_DAYS,
    log_retention_days: int = DEFAULT_LOG_RETENTION_DAYS,
    batch_size: int = BATCH_SIZE,
) -> RetentionResult:
    """Delete in bounded batches within one owning transaction; preview is SELECT-only.

    Capture member scopes before deletion, including stories whose duplicate_of
    references will become NULL. All eligibility/membership writers take the same
    advisory lock before reading or taking row locks. No image processing is sent.
    """
    now = reference_time or datetime.now(UTC)
    require_aware(now)
    if min(article_retention_days, log_retention_days, batch_size) < 1:
        raise ValidationFailed("Retention periods and batch size must be positive.")
    if (
        db.session().in_nested_transaction()
        or db.session.new
        or db.session.dirty
        or db.session.deleted
    ):
        raise Conflict("Retention requires a clean owning session.")
    article_cutoff = now - timedelta(days=article_retention_days)
    log_cutoff = now - timedelta(days=log_retention_days)
    expired = func.coalesce(Article.published_at, Article.fetched_at) < article_cutoff
    old_observations = UnmappedLabelObservation.observed_day < (now - timedelta(days=30)).date()
    try:
        if dry_run:
            # Evaluate orphans as they would be after deletion, without performing
            # DML, taking the assignment lock, registering intent, or committing.
            live_cluster_members = (
                db.select(1).where(Article.story_cluster_id == StoryCluster.id, ~expired).exists()
            )
            live_image_members = db.select(1).where(Article.image_id == Image.id, ~expired).exists()
            preview = RetentionResult(
                articles_pruned=db.session.execute(
                    db.select(func.count(Article.id)).where(expired)
                ).scalar_one(),
                clusters_pruned=db.session.execute(
                    db.select(func.count(StoryCluster.id)).where(~live_cluster_members)
                ).scalar_one(),
                images_pruned=db.session.execute(
                    db.select(func.count(Image.id)).where(~live_image_members)
                ).scalar_one(),
                fetch_runs_pruned=db.session.execute(
                    db.select(func.count(FetchRun.id)).where(FetchRun.started_at < log_cutoff)
                ).scalar_one(),
                rejected_items_pruned=db.session.execute(
                    db.select(func.count(RejectedItem.id)).where(
                        RejectedItem.created_at < log_cutoff
                    )
                ).scalar_one(),
                observations_pruned=db.session.execute(
                    db.select(func.count(UnmappedLabelObservation.id)).where(old_observations)
                ).scalar_one(),
                dry_run=True,
            )
            logger.info("retention_prune_dry_run_completed", extra=asdict(preview))
            return preview
        acquire_assignment_lock()
        affected: set[int] = set()
        scopes: set[str] = set()
        articles_count = 0
        while rows := db.session.execute(
            db.select(Article.id, Article.story_cluster_id)
            .where(expired)
            .order_by(Article.id)
            .limit(batch_size)
        ).all():
            ids = [row.id for row in rows]
            batch_clusters = {row.story_cluster_id for row in rows}
            # ON DELETE SET NULL can make a surviving duplicate publicly eligible.
            batch_clusters.update(
                db.session.execute(
                    db.select(Article.story_cluster_id).where(Article.duplicate_of_id.in_(ids))
                ).scalars()
            )
            for cluster_id in batch_clusters - affected:
                scopes.update(cluster_scopes(cluster_id))
            affected.update(batch_clusters)
            db.session.execute(db.delete(Article).where(Article.id.in_(ids)))
            db.session.flush()
            articles_count += len(ids)
        for cluster_id in sorted(affected):
            recompute_cluster(cluster_id, reference_time=now)
        has_members = db.select(1).where(Article.story_cluster_id == StoryCluster.id).exists()
        # Include old empty stories even when this run expires no articles.
        empty_query = db.select(StoryCluster.id).where(~has_members)
        for cluster_id in db.session.execute(empty_query).scalars():
            scopes.update(cluster_scopes(cluster_id))
        clusters_count = _delete_batches(
            empty_query, db.delete(StoryCluster), StoryCluster.id, batch_size
        )
        has_image_members = db.select(1).where(Article.image_id == Image.id).exists()
        images_count = _delete_batches(
            db.select(Image.id).where(~has_image_members), db.delete(Image), Image.id, batch_size
        )
        fetch_count = _delete_batches(
            db.select(FetchRun.id).where(FetchRun.started_at < log_cutoff),
            db.delete(FetchRun),
            FetchRun.id,
            batch_size,
        )
        rejected_count = _delete_batches(
            db.select(RejectedItem.id).where(RejectedItem.created_at < log_cutoff),
            db.delete(RejectedItem),
            RejectedItem.id,
            batch_size,
        )
        observation_count = _delete_batches(
            db.select(UnmappedLabelObservation.id).where(old_observations),
            db.delete(UnmappedLabelObservation),
            UnmappedLabelObservation.id,
            batch_size,
        )
        if scopes:
            invalidate_after_commit(scopes)
        result = RetentionResult(
            articles_count,
            clusters_count,
            images_count,
            fetch_count,
            rejected_count,
            False,
            observation_count,
        )
        db.session.commit()
        logger.info("retention_prune_completed", extra=asdict(result))
        return result
    except Exception:
        db.session.rollback()
        raise
