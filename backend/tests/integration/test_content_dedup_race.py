"""Two feeds can both miss Stage 4; Stage 6 must serialize content deduplication."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import format_datetime
from threading import Barrier

import pytest
import respx
from flask import Flask
from sqlalchemy import func, select

from app.core import security
from app.core.entries import ValidatedEntry
from app.extensions import db, redis_client
from app.ingestion import pipeline
from app.models.articles import Article, ArticleCategory
from app.models.publishers import Feed, FetchRun
from app.models.stories import StoryCluster
from app.services.articles import DedupResult
from tests.factories import create_category, create_feed, create_publisher

pytestmark = pytest.mark.integration


@respx.mock
def test_concurrent_feeds_recheck_content_after_assignment_lock(
    integration_app: Flask, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])
    redis_client.client.flushdb()
    publisher = create_publisher()
    feeds = [
        create_feed(
            publisher=publisher,
            default_category=create_category(slug=f"section-{index}"),
            approval_status="approved",
        )
        for index in range(2)
    ]
    feed_ids = [feed.id for feed in feeds]
    stamp = format_datetime(datetime.now(UTC))
    for index, feed in enumerate(feeds):
        body = (
            "<rss version='2.0'><channel><title>News</title><item>"
            "<title>Government announces new national transport investment programme</title>"
            f"<link>https://example.com/report-{index}</link><guid>race-{index}</guid>"
            f"<pubDate>{stamp}</pubDate><description>Latest coverage</description>"
            "</item></channel></rss>"
        )
        respx.get(feed.url).respond(200, text=body)
    db.session.commit()
    db.session.remove()
    original = pipeline.check_duplicate
    both_missed = Barrier(2)

    def synchronized_check(entry: ValidatedEntry, *, feed: Feed) -> DedupResult:
        result = original(entry, feed=feed)
        assert not result.is_duplicate
        both_missed.wait(timeout=30)
        return result

    monkeypatch.setattr(pipeline, "check_duplicate", synchronized_check)

    def ingest(feed_id: int) -> pipeline.PipelineResult:
        with integration_app.app_context():
            return pipeline.run_pipeline(feed_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(ingest, feed_id) for feed_id in feed_ids]
        results = [future.result(timeout=120) for future in futures]

    assert all(result.status == "ok" and result.items_failed == 0 for result in results)
    assert sum(result.items_new for result in results) == 1
    assert sum(result.items_duplicate for result in results) == 1
    assert db.session.scalar(select(func.count(Article.id))) == 1
    assert db.session.scalar(select(func.count(StoryCluster.id))) == 1
    # Level 3 skips must not merge the losing feed's classification or publish a version.
    assert db.session.scalar(select(func.count()).select_from(ArticleCategory)) == 1
    assert redis_client.client.get("v:global") == "1"
    runs = db.session.execute(select(FetchRun)).scalars().all()
    assert len(runs) == 2 and sum(run.items_new for run in runs) == 1
