"""Real Redis Lua transitions; HTTP is mocked and time is injected."""

import json
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import httpx
import pytest
import respx
from flask import Flask
from sqlalchemy import select

from app.core.cache import invalidate_after_commit
from app.extensions import db, redis_client
from app.models.articles import Article
from app.services import revalidation as service
from app.services.articles import save_article
from tests.factories import create_category, create_feed
from tests.integration.test_save import _make_entry

pytestmark = pytest.mark.integration
URL = "http://frontend:3000/internal/revalidate"


@pytest.fixture
def ready(integration_app: Flask) -> Generator[list[tuple[float, str]], None, None]:
    redis_client.client.flushdb()
    integration_app.config.update(REVALIDATION_ENABLED=True, REVALIDATION_SECRET="test-only-" * 8)
    scheduled: list[tuple[float, str]] = []
    integration_app.extensions["revalidation_schedule"] = lambda delay, token: scheduled.append(
        (delay, token)
    )
    yield scheduled
    db.session.rollback()
    redis_client.client.flushdb()


def test_thirty_concurrent_notifications_union_tags_into_one_request(
    integration_app: Flask,
    ready: list[tuple[float, str]],
    respx_mock: respx.MockRouter,
) -> None:
    def producer(index: int) -> None:
        with integration_app.app_context():
            service.queue_revalidation(["articles", f"story:{index + 1}"], now=0)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(producer, range(30)))
    assert len(ready) == 1 and ready[0][0] == 10
    route = respx_mock.post(URL).respond(200)
    assert service.flush_revalidation(now=9.999) == "waiting"
    assert route.call_count == 0
    assert service.flush_revalidation(ticket=ready[0][1], now=10) == "sent"
    tags = json.loads(route.calls[0].request.content)["tags"]
    assert set(tags) == {"articles", *(f"story:{index + 1}" for index in range(30))}
    assert service.flush_revalidation(now=20) == "waiting" and route.call_count == 1


def test_arrivals_during_http_survive_acknowledgement(
    ready: list[tuple[float, str]],
    respx_mock: respx.MockRouter,
) -> None:
    service.queue_revalidation(["articles", "tag:old"], now=0)
    sent: list[list[str]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["tags"])
        if len(sent) == 1:
            service.queue_revalidation(["articles", "tag:new"], now=10.1)
        return httpx.Response(200)

    respx_mock.post(URL).mock(side_effect=respond)
    assert service.flush_revalidation(ticket=ready[0][1], now=10) == "sent"
    assert service.flush_revalidation(now=20) == "waiting"
    assert service.flush_revalidation(now=20.1) == "sent"
    assert sent == [["articles", "tag:old"], ["articles", "tag:new"]]
    assert redis_client.client.hlen("revalidate:pending") == 0


def test_separate_tag_windows_and_success_cooldown(
    ready: list[tuple[float, str]],
    respx_mock: respx.MockRouter,
) -> None:
    route = respx_mock.post(URL).respond(200)
    service.queue_revalidation(["tag:first"], now=0)
    service.queue_revalidation(["tag:second"], now=5)
    assert service.flush_revalidation(now=10) == "sent"
    service.queue_revalidation(["tag:first"], now=10.1)
    assert service.flush_revalidation(now=15) == "sent"
    assert service.flush_revalidation(now=20) == "waiting"
    assert service.flush_revalidation(now=20.1) == "sent"
    assert [json.loads(call.request.content)["tags"] for call in route.calls] == [
        ["tag:first"],
        ["tag:second"],
        ["tag:first"],
    ]


def test_failed_broker_publication_preserves_pending_for_periodic_recovery(
    integration_app: Flask,
    ready: list[tuple[float, str]],
    respx_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broker_down(delay: float, ticket: str) -> None:
        raise RuntimeError("private-broker-details")

    integration_app.extensions["revalidation_schedule"] = broker_down
    service.queue_revalidation(["articles"], now=0)
    assert redis_client.client.exists("revalidate:scheduled") == 0
    assert redis_client.client.hlen("revalidate:pending") == 1
    route = respx_mock.post(URL).respond(200)
    assert service.flush_revalidation(now=10) == "sent"
    assert route.call_count == 1 and "private-broker-details" not in caplog.text


def test_expired_owner_recovers_snapshot_and_stale_ack_cannot_delete_new_owner(
    ready: list[tuple[float, str]],
) -> None:
    service.queue_revalidation(["articles"], now=0)
    assert service._claim_batch("old-owner", now=10)[0] == "claimed"
    service.queue_revalidation(["articles", "tag:new"], now=11)
    redis_client.client.delete("revalidate:lease")  # Simulate TTL expiry after a worker crash.
    status, _, tags = service._claim_batch("new-owner", now=70)
    assert status == "claimed" and set(tags) == {"articles", "tag:new"}
    assert service._finish_batch("old-owner", True, now=70)[0] == -1
    assert redis_client.client.get("revalidate:lease") == "new-owner"
    assert service._finish_batch("new-owner", True, now=70)[0] == 0
    assert redis_client.client.hlen("revalidate:pending") == 0


def test_http_failures_retry_boundedly_and_new_events_get_new_budget(
    ready: list[tuple[float, str]],
    respx_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    route = respx_mock.post(URL).respond(503)
    service.queue_revalidation(["articles"], now=0)
    for now in (10, 20, 40, 80, 140):
        assert service.flush_revalidation(now=now) == "retry"
    assert route.call_count == service.MAX_ATTEMPTS
    assert redis_client.client.hlen("revalidate:pending") == 0
    assert "revalidation_retries_exhausted" in caplog.text
    route.respond(200)
    service.queue_revalidation(["articles"], now=141)
    assert service.flush_revalidation(now=151) == "sent"


def test_repeated_consumer_crashes_also_exhaust_attempt_budget(
    ready: list[tuple[float, str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    service.queue_revalidation(["articles"], now=0)
    for attempt in range(service.MAX_ATTEMPTS):
        assert service._claim_batch(f"owner-{attempt}", now=10 + attempt * 60)[0] == "claimed"
        redis_client.client.delete("revalidate:lease")
    assert service._claim_batch("exhausted", now=400)[0] == "waiting"
    assert redis_client.client.hlen("revalidate:pending") == 0
    assert "revalidation_retries_exhausted" in caplog.text


def test_delivery_disabled_keeps_versions_but_queues_no_http(
    integration_app: Flask,
    ready: list[tuple[float, str]],
    respx_mock: respx.MockRouter,
) -> None:
    integration_app.config["REVALIDATION_ENABLED"] = False
    invalidate_after_commit(["global"])
    db.session.commit()
    assert redis_client.client.get("v:global") == "1"
    assert service.flush_revalidation(now=10) == "disabled"
    assert ready == [] and len(respx_mock.calls) == 0
    assert redis_client.client.hlen("revalidate:pending") == 0


def test_two_consumers_send_once_with_real_redis_lease(
    integration_app: Flask,
    ready: list[tuple[float, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service.queue_revalidation(["articles"], now=0)
    barrier = Barrier(2, timeout=30)
    sending, contender_returned, release = Event(), Event(), Event()
    requests: list[tuple[str, ...]] = []

    def send(tags: tuple[str, ...]) -> bool:
        requests.append(tags)
        sending.set()
        if not release.wait(30):
            raise TimeoutError("test did not release sender")
        return True

    monkeypatch.setattr(service, "send_revalidation", send)

    def worker() -> str:
        with integration_app.app_context():
            barrier.wait()
            result = service.flush_revalidation(now=10)
            if result == "busy":
                contender_returned.set()
            return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        try:
            assert sending.wait(30) and contender_returned.wait(30)
        finally:
            release.set()
        assert sorted(future.result(timeout=45) for future in futures) == ["busy", "sent"]
    assert requests == [("articles",)]


def test_large_tag_union_uses_bounded_batches(
    ready: list[tuple[float, str]], respx_mock: respx.MockRouter
) -> None:
    service.queue_revalidation([f"story:{i + 1}" for i in range(101)], now=0)
    route = respx_mock.post(URL).respond(200)
    assert service.flush_revalidation(now=10) == "sent"
    assert service.flush_revalidation(now=10) == "sent"
    sizes = [len(json.loads(call.request.content)["tags"]) for call in route.calls]
    assert sizes == [100, 1]


def test_committed_save_queues_then_independent_consumer_observes_committed_data(
    integration_app: Flask,
    ready: list[tuple[float, str]],
    clean_database: None,
    respx_mock: respx.MockRouter,
) -> None:
    feed = create_feed(default_category=create_category(slug="politics"))
    db.session.commit()
    value = _make_entry("https://example.com/commit-before-refresh")
    engine = db.engine

    def respond(request: httpx.Request) -> httpx.Response:
        with engine.connect() as observer:
            assert observer.execute(
                select(Article.id).where(Article.url_hash == value.url_hash)
            ).scalar_one()
        assert "articles" in json.loads(request.content)["tags"]
        return httpx.Response(200)

    route = respx_mock.post(URL).mock(side_effect=respond)
    assert save_article(value, feed).saved
    assert route.call_count == 0 and len(ready) == 1
    due = redis_client.client.zscore("revalidate:due", "articles")
    assert due is not None
    with integration_app.app_context():
        assert service.flush_revalidation(ticket=ready[0][1], now=due / 1000) == "sent"
    assert route.call_count == 1
