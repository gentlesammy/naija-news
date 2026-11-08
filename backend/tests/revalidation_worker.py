"""Spawned test worker: real Celery/Redis/SQL, mocked internal HTTP only."""

import hashlib
import hmac
import json
import os
from multiprocessing.synchronize import Event

import httpx
import respx
from celery import Task
from celery.contrib.testing.worker import start_worker
from celery.signals import task_postrun
from sqlalchemy import func, select

from app import create_app
from app.config import TestingConfig
from app.extensions import db, redis_client
from app.models.articles import Article

TEST_SECRET = "test-only-phase3-revalidation-" * 3
DESTINATION = "http://frontend:3000/internal/revalidate"


def worker_settings(database_url: str, redis_url: str) -> dict[str, object]:
    return {
        "SQLALCHEMY_DATABASE_URI": database_url,
        "REDIS_URL": redis_url,
        "REVALIDATION_ENABLED": True,
        "REVALIDATION_FRONTEND_ORIGIN": "http://frontend:3000",
        "REVALIDATION_SECRET": TEST_SECRET,
        "CELERY": {
            **TestingConfig.CELERY,
            "broker_url": redis_url,
            "result_backend": redis_url,
            "task_always_eager": False,
            "broker_connection_retry_on_startup": False,
            "beat_schedule": {},
        },
    }


def serve(
    database_url: str,
    redis_url: str,
    ready: Event,
    stop: Event,
    report_key: str,
) -> None:
    app = create_app("testing", overrides=worker_settings(database_url, redis_url))
    celery = app.extensions["celery"]
    celery.loader.import_default_modules()

    def respond(request: httpx.Request) -> httpx.Response:
        with db.engine.connect() as observer:
            hashes = list(observer.execute(select(Article.url_hash)).scalars())
            backend_pid = observer.execute(select(func.pg_backend_pid())).scalar_one()
        expected = (
            "sha256="
            + hmac.new(
                TEST_SECRET.encode(),
                request.headers["X-Revalidation-Timestamp"].encode("ascii")
                + b"."
                + request.content,
                hashlib.sha256,
            ).hexdigest()
        )
        redis_client.client.rpush(
            report_key + ":http",
            json.dumps(
                {
                    "worker_pid": os.getpid(),
                    "database_pid": backend_pid,
                    "article_hashes": sorted(hashes),
                    "tags": json.loads(request.content)["tags"],
                    "valid_signature": hmac.compare_digest(
                        expected, request.headers["X-Revalidation-Signature"]
                    ),
                }
            ),
        )
        return httpx.Response(200, content=b"{}")

    def finished(
        sender: Task | None = None,
        task_id: str | None = None,
        retval: object = None,
        **kwargs: object,
    ) -> None:
        if sender is not None and sender.name == "revalidation.flush_pending":
            with app.app_context():
                redis_client.client.rpush(
                    report_key + ":done",
                    json.dumps(
                        {
                            "task_id": task_id,
                            "outcome": retval,
                            "worker_pid": os.getpid(),
                        }
                    ),
                )

    task_postrun.connect(finished, weak=False)
    try:
        # No publisher or frontend HTTP can escape this process-local mock.
        with respx.mock(assert_all_called=False) as router:
            router.post(DESTINATION).mock(side_effect=respond)
            with start_worker(
                celery,
                pool="solo",
                perform_ping_check=False,
                queues=["celery"],
                hostname=f"phase3-{os.getpid()}@test",
                loglevel="WARNING",
                shutdown_timeout=10,
            ):
                ready.set()
                if not stop.wait(180):
                    raise TimeoutError("Parent did not stop the test worker")
    finally:
        task_postrun.disconnect(finished)
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        redis_client.close_app(app)
        celery.close()
