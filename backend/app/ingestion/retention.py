"""Data retention pruning logic for expired articles, orphan clusters, and logs.

Per architecture.md:
- 180-day article retention: expired articles and their cascades are deleted.
- Orphan story clusters: clusters with no remaining articles are deleted.
- Orphan images: images no longer referenced by any article are pruned from the database.
- 30-day log retention: fetch_runs and rejected_items older than 30 days are pruned.
- Audit log is NEVER pruned (append-only).
- Fully supports dry-run preview.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func

from app.extensions import db
from app.models.articles import Article
from app.models.media import Image
from app.models.publishers import FetchRun, RejectedItem
from app.models.stories import StoryCluster

logger = logging.getLogger(__name__)

DEFAULT_ARTICLE_RETENTION_DAYS = 180
DEFAULT_LOG_RETENTION_DAYS = 30
BATCH_SIZE = 1000


@dataclass(frozen=True)
class RetentionResult:
    """Summary of pruned rows per entity type."""

    articles_pruned: int
    clusters_pruned: int
    images_pruned: int
    fetch_runs_pruned: int
    rejected_items_pruned: int
    dry_run: bool


def _prune_expired_articles(cutoff: datetime, batch_size: int = BATCH_SIZE) -> int:
    """Delete articles older than cutoff in batches."""
    deleted_total = 0
    filter_expr = func.coalesce(Article.published_at, Article.fetched_at) < cutoff

    while True:
        subquery = db.select(Article.id).where(filter_expr).limit(batch_size)
        ids = list(db.session.execute(subquery).scalars().all())
        if not ids:
            break

        db.session.execute(db.delete(Article).where(Article.id.in_(ids)))
        db.session.flush()
        deleted_total += len(ids)

    return deleted_total


def _repair_surviving_clusters() -> None:
    """Reassign lead article and recalculate counts for surviving clusters missing leads."""
    orphaned_clusters = (
        db.session.execute(db.select(StoryCluster).where(StoryCluster.lead_article_id.is_(None)))
        .scalars()
        .all()
    )
    for cluster in orphaned_clusters:
        earliest_art = (
            db.session.execute(
                db.select(Article)
                .where(Article.story_cluster_id == cluster.id)
                .order_by(Article.published_at.asc(), Article.id.asc())
            )
            .scalars()
            .first()
        )
        if earliest_art is not None:
            cluster.lead_article_id = earliest_art.id
            count = db.session.execute(
                db.select(func.count(Article.id)).where(Article.story_cluster_id == cluster.id)
            ).scalar_one()
            cluster.article_count = count
            db.session.flush()


def _prune_empty_clusters(batch_size: int = BATCH_SIZE) -> int:
    """Delete story clusters that have no articles attached."""
    deleted_total = 0
    has_articles = db.select(1).where(Article.story_cluster_id == StoryCluster.id).exists()

    while True:
        subquery = db.select(StoryCluster.id).where(~has_articles).limit(batch_size)
        ids = list(db.session.execute(subquery).scalars().all())
        if not ids:
            break

        db.session.execute(db.delete(StoryCluster).where(StoryCluster.id.in_(ids)))
        db.session.flush()
        deleted_total += len(ids)

    return deleted_total


def _prune_orphaned_images(batch_size: int = BATCH_SIZE) -> int:
    """Delete image records not referenced by any article."""
    deleted_total = 0
    has_articles = db.select(1).where(Article.image_id == Image.id).exists()

    while True:
        subquery = db.select(Image.id).where(~has_articles).limit(batch_size)
        ids = list(db.session.execute(subquery).scalars().all())
        if not ids:
            break

        db.session.execute(db.delete(Image).where(Image.id.in_(ids)))
        db.session.flush()
        deleted_total += len(ids)

    return deleted_total


def _prune_old_fetch_runs(cutoff: datetime, batch_size: int = BATCH_SIZE) -> int:
    """Delete fetch_runs records older than cutoff."""
    deleted_total = 0

    while True:
        subquery = db.select(FetchRun.id).where(FetchRun.started_at < cutoff).limit(batch_size)
        ids = list(db.session.execute(subquery).scalars().all())
        if not ids:
            break

        db.session.execute(db.delete(FetchRun).where(FetchRun.id.in_(ids)))
        db.session.flush()
        deleted_total += len(ids)

    return deleted_total


def _prune_old_rejected_items(cutoff: datetime, batch_size: int = BATCH_SIZE) -> int:
    """Delete rejected_items records older than cutoff."""
    deleted_total = 0

    while True:
        subquery = (
            db.select(RejectedItem.id).where(RejectedItem.created_at < cutoff).limit(batch_size)
        )
        ids = list(db.session.execute(subquery).scalars().all())
        if not ids:
            break

        db.session.execute(db.delete(RejectedItem).where(RejectedItem.id.in_(ids)))
        db.session.flush()
        deleted_total += len(ids)

    return deleted_total


def prune_expired_data(
    *,
    reference_time: datetime | None = None,
    dry_run: bool = False,
    article_retention_days: int = DEFAULT_ARTICLE_RETENTION_DAYS,
    log_retention_days: int = DEFAULT_LOG_RETENTION_DAYS,
    batch_size: int = BATCH_SIZE,
) -> RetentionResult:
    """Execute retention pruning for expired articles, orphan clusters, and logs.

    Args:
        reference_time: Time anchor for calculating cutoffs (defaults to current UTC time).
        dry_run: When True, previews changes inside a savepoint and rolls back.
        article_retention_days: Days before articles expire (default 180).
        log_retention_days: Days before fetch runs and rejected items expire (default 30).
        batch_size: Chunk size for batch deletions to avoid large transaction locks.
    """
    now = reference_time or datetime.now(UTC)
    article_cutoff = now - timedelta(days=article_retention_days)
    log_cutoff = now - timedelta(days=log_retention_days)

    if dry_run:
        savepoint = db.session.begin_nested()
        try:
            articles_count = _prune_expired_articles(article_cutoff, batch_size)
            _repair_surviving_clusters()
            clusters_count = _prune_empty_clusters(batch_size)
            images_count = _prune_orphaned_images(batch_size)
            fetch_runs_count = _prune_old_fetch_runs(log_cutoff, batch_size)
            rejected_items_count = _prune_old_rejected_items(log_cutoff, batch_size)
        finally:
            savepoint.rollback()

        logger.info(
            "retention_prune_dry_run_completed",
            extra={
                "articles_pruned": articles_count,
                "clusters_pruned": clusters_count,
                "images_pruned": images_count,
                "fetch_runs_pruned": fetch_runs_count,
                "rejected_items_pruned": rejected_items_count,
            },
        )
        return RetentionResult(
            articles_pruned=articles_count,
            clusters_pruned=clusters_count,
            images_pruned=images_count,
            fetch_runs_pruned=fetch_runs_count,
            rejected_items_pruned=rejected_items_count,
            dry_run=True,
        )

    articles_count = _prune_expired_articles(article_cutoff, batch_size)
    _repair_surviving_clusters()
    clusters_count = _prune_empty_clusters(batch_size)
    images_count = _prune_orphaned_images(batch_size)
    fetch_runs_count = _prune_old_fetch_runs(log_cutoff, batch_size)
    rejected_items_count = _prune_old_rejected_items(log_cutoff, batch_size)
    db.session.commit()

    logger.info(
        "retention_prune_completed",
        extra={
            "articles_pruned": articles_count,
            "clusters_pruned": clusters_count,
            "images_pruned": images_count,
            "fetch_runs_pruned": fetch_runs_count,
            "rejected_items_pruned": rejected_items_count,
        },
    )
    return RetentionResult(
        articles_pruned=articles_count,
        clusters_pruned=clusters_count,
        images_pruned=images_count,
        fetch_runs_pruned=fetch_runs_count,
        rejected_items_pruned=rejected_items_count,
        dry_run=False,
    )
