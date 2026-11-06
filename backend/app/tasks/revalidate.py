"""Thin wrapper; scheduling, debounce and HTTP policy live outside tasks."""

import logging

from celery import shared_task

from app.services.revalidation import flush_revalidation

logger = logging.getLogger(__name__)


@shared_task(name="revalidation.flush_pending", queue="celery")
def flush_revalidation_task(ticket: str | None = None) -> str:
    outcome = flush_revalidation(ticket=ticket)
    logger.info("revalidation_batch_finished", extra={"outcome": outcome})
    return outcome
