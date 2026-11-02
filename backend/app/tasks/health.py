"""Worker smoke-test task."""

from celery import shared_task


@shared_task(name="health.ping", ignore_result=False)
def ping() -> str:
    """Return "pong". Proves the broker, worker, and result backend are wired up."""
    return "pong"
