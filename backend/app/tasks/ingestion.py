"""Celery tasks for scheduled and asynchronous feed ingestion.

Tasks are thin wrappers calling ingestion logic (architecture.md §5).
"""

from __future__ import annotations

import logging
from typing import Any

from celery import shared_task

from app.ingestion.scheduler import fetch_feed_with_lock, get_due_feed_ids

logger = logging.getLogger(__name__)


@shared_task(name="ingestion.schedule_due_feeds")
def schedule_due_feeds_task() -> int:
    """Query due feeds and dispatch individual fetch tasks to the ingestion queue."""
    feed_ids = get_due_feed_ids()
    enqueued = 0

    for feed_id in feed_ids:
        fetch_feed_task.apply_async(args=[feed_id], queue="ingestion")
        enqueued += 1

    logger.info("schedule_due_feeds_task_dispatched", extra={"enqueued": enqueued})
    return enqueued


@shared_task(name="ingestion.fetch_feed", queue="ingestion")
def fetch_feed_task(feed_id: int) -> dict[str, Any]:
    """Execute ingestion pipeline for a single feed under a distributed lock."""
    result = fetch_feed_with_lock(feed_id)
    return {
        "status": result.status,
        "items_seen": result.items_seen,
        "items_new": result.items_new,
        "items_rejected": result.items_rejected,
        "items_duplicate": result.items_duplicate,
        "items_failed": result.items_failed,
        "error": result.error,
    }
