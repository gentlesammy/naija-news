"""Feed scheduling and concurrency-locked execution logic."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from app.core.lock import redis_lock
from app.extensions import db, redis_client
from app.ingestion.pipeline import PipelineResult, run_pipeline
from app.models.publishers import Feed

logger = logging.getLogger(__name__)

# Lock duration: 5 minutes (exceeds 20s fetch timeout + processing)
FEED_LOCK_TIMEOUT_SECONDS = 300


def get_due_feed_ids(*, reference_time: datetime | None = None) -> list[int]:
    """Retrieve IDs of active, approved feeds that are due for fetching."""
    now = reference_time or datetime.now(UTC)

    query = (
        db.select(Feed.id)
        .where(
            Feed.is_active.is_(True),
            Feed.approval_status == "approved",
            (Feed.next_fetch_at.is_(None) | (Feed.next_fetch_at <= now)),
        )
        .order_by(Feed.next_fetch_at.asc().nulls_first())
    )

    feed_ids: list[int] = list(db.session.execute(query).scalars().all())
    logger.info("scheduled_due_feeds_checked", extra={"count": len(feed_ids)})
    return feed_ids


def fetch_feed_with_lock(feed_id: int) -> PipelineResult:
    """Execute pipeline for feed_id under a distributed Redis mutex."""
    lock_name = f"feed_lock:{feed_id}"

    with redis_lock(redis_client.client, lock_name, timeout=FEED_LOCK_TIMEOUT_SECONDS) as acquired:
        if not acquired:
            logger.info("feed_fetch_locked_by_another_worker", extra={"feed_id": feed_id})
            return PipelineResult(
                status="skipped",
                error=f"Feed {feed_id} is locked by another worker",
            )

        return run_pipeline(feed_id)
