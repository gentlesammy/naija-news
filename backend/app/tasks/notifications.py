"""Thin Celery wrapper for the durable security outbox."""

from celery import shared_task

from app.services.notifications import TASK_NAME, dispatch_pending


@shared_task(name=TASK_NAME, queue="celery", soft_time_limit=40, time_limit=45)
def dispatch_notifications() -> int:
    return dispatch_pending()
