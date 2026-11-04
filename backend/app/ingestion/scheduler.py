"""Feed scheduling and concurrency-locked execution logic."""

from __future__ import annotations

import logging

from app.core.lock import redis_lock
from app.extensions import redis_client
from app.ingestion.pipeline import PipelineResult, run_pipeline
from app.services.publishers import get_due_feed_ids

logger = logging.getLogger(__name__)

# Lock duration: 5 minutes (exceeds 20s fetch timeout + processing)
FEED_LOCK_TIMEOUT_SECONDS = 300

__all__ = [
    "FEED_LOCK_TIMEOUT_SECONDS",
    "PipelineResult",
    "fetch_feed_with_lock",
    "get_due_feed_ids",
    "run_pipeline",
]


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
