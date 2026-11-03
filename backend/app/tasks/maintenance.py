"""Celery tasks for database maintenance and retention pruning.

Tasks are thin wrappers calling ingestion or service logic (architecture.md §5).
"""

from __future__ import annotations

import logging
from typing import Any

from celery import shared_task

from app.ingestion.retention import prune_expired_data

logger = logging.getLogger(__name__)


@shared_task(name="maintenance.prune_expired_data", queue="maintenance")
def prune_expired_data_task(dry_run: bool = False) -> dict[str, Any]:
    """Execute 180-day article pruning, orphaned clusters/images cleanup, and 30-day log pruning."""
    logger.info("maintenance_prune_task_started", extra={"dry_run": dry_run})
    result = prune_expired_data(dry_run=dry_run)
    return {
        "articles_pruned": result.articles_pruned,
        "clusters_pruned": result.clusters_pruned,
        "images_pruned": result.images_pruned,
        "fetch_runs_pruned": result.fetch_runs_pruned,
        "rejected_items_pruned": result.rejected_items_pruned,
        "dry_run": result.dry_run,
    }
