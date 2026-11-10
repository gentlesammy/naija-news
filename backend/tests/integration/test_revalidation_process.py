"""Actual post-commit publication and dispatch across two independent processes."""

import json
import multiprocessing
import os
from collections.abc import Callable
from time import monotonic
from uuid import uuid4

import pytest
from flask import Flask
from sqlalchemy import func, select

from app import create_app
from app.extensions import db, redis_client
from app.services.articles import save_article
from app.services.revalidation import queue_revalidation
from tests.factories import create_category, create_feed
from tests.integration.test_save import _make_entry
from tests.revalidation_worker import serve, worker_settings

pytestmark = pytest.mark.integration


def test_thirty_commits_dispatch_to_independent_workers(
    integration_app: Flask,
    clean_database: None,
    pytestconfig: pytest.Config,
    record_property: Callable[[str, object], None],
) -> None:
    database_url = integration_app.config["SQLALCHEMY_DATABASE_URI"]
    redis_url = integration_app.config["REDIS_URL"]
    app = create_app("testing", overrides=worker_settings(database_url, redis_url))
    context = multiprocessing.get_context("spawn")
    stop = context.Event()
    readiness = [context.Event(), context.Event()]
    report_key = f"test:phase3:{uuid4().hex}"
    workers = [
        context.Process(
            target=serve,
            args=(
                database_url,
                redis_url,
                event,
                stop,
                report_key,
            ),
        )
        for event in readiness
    ]
    started = []
    try:
        with app.app_context():
            client = redis_client.client
            client.flushdb()  # This test owns the disposable Redis database.
            feed = create_feed(
                default_category=create_category(slug="politics"), approval_status="approved"
            )
            db.session.commit()
            parent_database_pid = db.session.execute(select(func.pg_backend_pid())).scalar_one()
            seconds, micros = client.time()
            anchor = seconds + micros / 1_000_000
            # Align producer deadlines deterministically, keeping the real ten-second
            # consumer window. The production scheduler and broker are not replaced.
            app.extensions["cache_dispatcher"] = lambda tags: queue_revalidation(tags, now=anchor)
            expected: set[str] = set()
            assert client.llen("celery") == 0
            for index in range(30):
                entry = _make_entry(
                    f"https://example.com/async-{index}",
                    title=f"Independent transport investment report number {index}",
                )
                expected.add(entry.url_hash)
                assert save_article(entry, feed).saved
            assert client.get("v:global") == "30"
            assert client.llen("celery") == 1  # One actual broker publication after 30 commits.
            expected_tags = set(client.hkeys("revalidate:pending"))
            assert len(expected_tags) == 33
            for process in workers:
                process.start()
                started.append(process)
            # Bind-mounted Windows sources can take more than 30 seconds to import
            # in spawned processes. Bound startup separately from task delivery.
            ready_deadline = monotonic() + 90
            assert all(event.wait(max(0.0, ready_deadline - monotonic())) for event in readiness), (
                f"Test workers did not become ready: {[(p.pid, p.exitcode) for p in workers]}"
            )
            deadline = monotonic() + 90
            done = None
            while monotonic() < deadline:
                if message := client.blpop(report_key + ":done", timeout=1):
                    done = json.loads(message[1])
                    break
            assert done is not None, "No asynchronous task completion was observed"
            assert done["outcome"] == "sent"
            requests = [json.loads(value) for value in client.lrange(report_key + ":http", 0, -1)]
            assert len(requests) == 1
            delivery = requests[0]
            assert set(delivery["article_hashes"]) == expected
            assert set(delivery["tags"]) == expected_tags
            assert delivery["valid_signature"]
            assert delivery["worker_pid"] in {process.pid for process in workers}
            assert delivery["worker_pid"] != os.getpid()
            assert delivery["database_pid"] != parent_database_pid
            assert client.hlen("revalidate:pending") == client.zcard("revalidate:due") == 0
            assert client.hlen("revalidate:inflight") == client.llen("celery") == 0
            summary = {
                "committed_articles": len(expected),
                "broker_publications": 1,
                "http_requests": len(requests),
                "affected_tags": len(expected_tags),
                "worker_processes": len(workers),
                "parent_pid": os.getpid(),
                "worker_pids": [process.pid for process in workers],
                "observer_pid": delivery["worker_pid"],
                "committed_rows_visible": len(delivery["article_hashes"]),
                "valid_signature": delivery["valid_signature"],
            }
            record_property("cross_process_refresh", json.dumps(summary))
            if evidence := pytestconfig.getoption("--phase3-evidence-dir"):
                evidence.mkdir(parents=True, exist_ok=True)
                (evidence / "cross-process-refresh.json").write_text(
                    json.dumps(summary, indent=2) + "\n", encoding="utf-8"
                )
    finally:
        stop.set()
        for process in started:
            process.join(15)
            if process.is_alive():
                process.terminate()
                process.join(5)
        with app.app_context():
            db.session.remove()
            redis_client.client.flushdb()
            db.engine.dispose()
        redis_client.close_app(app)
        app.extensions["celery"].close()
        integration_app.extensions["celery"].set_default()
    assert len(started) == 2 and all(process.exitcode == 0 for process in started)
