"""Integration tests for the ingestion pipeline against PostgreSQL."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
import respx
from freezegun import freeze_time

from app.extensions import db
from app.ingestion.pipeline import run_pipeline
from app.models.articles import Article, ArticleCategory
from app.models.publishers import FetchRun, RejectedItem
from app.models.stories import StoryCluster
from tests.factories import create_category, create_feed, create_publisher

pytestmark = [pytest.mark.integration]


@pytest.fixture(autouse=True)
def fixture_clock() -> Generator[None, None, None]:
    # Recorded publisher dates must not expire when the hosted gate runs later.
    with freeze_time("2026-11-06 12:00:00"):
        yield


_FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "feeds"


def _read_fixture(filename: str) -> bytes:
    return (_FIXTURES_DIR / filename).read_bytes()


@respx.mock
def test_pipeline_rss_e2e(
    integration_app: object, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Full RSS ingestion creates articles, clusters, image records, and fetch_runs."""
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    cat = create_category(slug="top-stories", name="Top Stories")
    pub = create_publisher(
        slug="punch",
        name="Punch",
        website_url="https://punchng.com",
        allowed_domains=["punchng.com"],
    )
    feed = create_feed(
        publisher=pub,
        url="https://punchng.com/feed.xml",
        source_type="rss",
        default_category=cat,
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()

    rss_bytes = _read_fixture("rss_sample.xml")
    respx.get(feed.url).respond(
        status_code=200,
        content=rss_bytes,
        headers={"etag": '"etag-rss-1"', "last-modified": "Tue, 03 Nov 2026 10:00:00 GMT"},
    )

    result = run_pipeline(feed.id)
    assert result.status == "ok"
    assert result.items_seen == 3
    assert result.items_new == 3
    assert result.items_rejected == 0

    # Verify articles created in database
    articles = (
        db.session.execute(db.select(Article).where(Article.feed_id == feed.id)).scalars().all()
    )
    assert len(articles) == 3

    # Verify single-article clusters and lead articles
    for art in articles:
        assert art.story_cluster_id is not None
        cluster = db.session.get(StoryCluster, art.story_cluster_id)
        assert cluster is not None
        assert cluster.lead_article_id == art.id
        assert cluster.article_count == 1
        assert cluster.publisher_count == 1

        # Verify category linked
        cat_links = (
            db.session.execute(
                db.select(ArticleCategory).where(ArticleCategory.article_id == art.id)
            )
            .scalars()
            .all()
        )
        assert len(cat_links) >= 1
        assert cat_links[0].category_id == cat.id

    # Verify fetch_run recorded
    runs = (
        db.session.execute(db.select(FetchRun).where(FetchRun.feed_id == feed.id)).scalars().all()
    )
    assert len(runs) == 1
    assert runs[0].status == "ok"
    assert runs[0].items_new == 3


@respx.mock
def test_pipeline_news_sitemap_e2e(
    integration_app: object, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """News sitemap ingestion extracts articles and attributes to publisher."""
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    cat = create_category(slug="top-stories", name="Top Stories")
    pub = create_publisher(
        slug="thecable",
        name="TheCable",
        website_url="https://thecable.ng",
        allowed_domains=["thecable.ng"],
    )
    feed = create_feed(
        publisher=pub,
        url="https://thecable.ng/news-sitemap.xml",
        source_type="news_sitemap",
        default_category=cat,
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()

    sitemap_bytes = _read_fixture("news_sitemap.xml")
    respx.get(feed.url).respond(status_code=200, content=sitemap_bytes)

    result = run_pipeline(feed.id)
    assert result.status == "ok"
    assert result.items_seen == 2
    assert result.items_new == 2

    articles = (
        db.session.execute(db.select(Article).where(Article.feed_id == feed.id)).scalars().all()
    )
    assert len(articles) == 2


@respx.mock
def test_pipeline_idempotency_running_twice_inserts_once(
    integration_app: object, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Running the pipeline twice with identical feed content inserts articles only once."""
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    cat = create_category()
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(
        publisher=pub,
        url="https://punchng.com/feed.xml",
        source_type="rss",
        default_category=cat,
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()

    rss_bytes = _read_fixture("rss_sample.xml")
    respx.get(feed.url).respond(status_code=200, content=rss_bytes)

    # First run
    run1 = run_pipeline(feed.id)
    assert run1.items_new == 3

    # Second run
    run2 = run_pipeline(feed.id)
    assert run2.items_new == 0
    assert run2.items_duplicate == 3

    # Total articles in DB remain 3
    total = db.session.execute(db.select(Article).where(Article.feed_id == feed.id)).scalars().all()
    assert len(total) == 3


@respx.mock
def test_pipeline_multi_feed_category_merge(
    integration_app: object, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same article appearing in two feeds of one publisher gets both categories linked."""
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    cat_politics = create_category(slug="politics", name="Politics")
    cat_latest = create_category(slug="latest", name="Latest")
    pub = create_publisher(allowed_domains=["punchng.com"])

    feed1 = create_feed(
        publisher=pub,
        url="https://punchng.com/politics.xml",
        source_type="rss",
        default_category=cat_politics,
        approval_status="approved",
        is_active=True,
    )
    feed2 = create_feed(
        publisher=pub,
        url="https://punchng.com/latest.xml",
        source_type="rss",
        default_category=cat_latest,
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()

    sample_rss = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Punch</title>
    <link>https://punchng.com</link>
    <item>
      <title>Presidential speech delivered at inauguration ceremony</title>
      <link>https://punchng.com/presidential-speech-delivered/</link>
      <guid>shared-guid-12345</guid>
      <description>Full text of the speech.</description>
    </item>
  </channel>
</rss>
"""
    respx.get(feed1.url).respond(status_code=200, content=sample_rss.encode())
    respx.get(feed2.url).respond(status_code=200, content=sample_rss.encode())

    # Run Feed 1
    r1 = run_pipeline(feed1.id)
    assert r1.items_new == 1

    # Run Feed 2
    r2 = run_pipeline(feed2.id)
    assert r2.items_new == 0
    assert r2.items_duplicate == 1

    # Verify article has BOTH categories linked
    article = (
        db.session.execute(
            db.select(Article).where(
                Article.canonical_url == "https://punchng.com/presidential-speech-delivered"
            )
        )
        .scalars()
        .first()
    )
    assert article is not None

    cats = (
        db.session.execute(
            db.select(ArticleCategory).where(ArticleCategory.article_id == article.id)
        )
        .scalars()
        .all()
    )
    cat_ids = {c.category_id for c in cats}
    assert cat_politics.id in cat_ids
    assert cat_latest.id in cat_ids


@respx.mock
def test_pipeline_rejection_isolation(
    integration_app: object, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry linking outside publisher allowed_domains is dropped to rejected_items.

    Other valid items in the fetch must still succeed.
    """
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    cat = create_category()
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(
        publisher=pub,
        url="https://punchng.com/feed-with-bad-item.xml",
        source_type="rss",
        default_category=cat,
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()

    mixed_rss = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Punch</title>
    <link>https://punchng.com</link>
    <item>
      <title>Legitimate article about national sports development</title>
      <link>https://punchng.com/sports-development/</link>
      <description>Good story.</description>
    </item>
    <item>
      <title>Phishing scam pointing to malicious external domain</title>
      <link>https://external-phishing-site.com/steal-creds/</link>
      <description>Bad link.</description>
    </item>
    <item>
      <title>Another good article about economic growth indicators</title>
      <link>https://punchng.com/economic-growth-indicators/</link>
      <description>Good story 2.</description>
    </item>
  </channel>
</rss>
"""
    respx.get(feed.url).respond(status_code=200, content=mixed_rss.encode())

    res = run_pipeline(feed.id)
    assert res.status == "ok"
    assert res.items_seen == 3
    assert res.items_new == 2
    assert res.items_rejected == 1

    # Verify rejected item recorded
    rejected = (
        db.session.execute(db.select(RejectedItem).where(RejectedItem.feed_id == feed.id))
        .scalars()
        .all()
    )
    assert len(rejected) == 1
    assert rejected[0].reason == "domain_not_allowed"
    assert "external-phishing-site.com" in (rejected[0].raw_url or "")

    # Verify the 2 valid articles were saved
    saved = db.session.execute(db.select(Article).where(Article.feed_id == feed.id)).scalars().all()
    assert len(saved) == 2


@respx.mock
def test_pipeline_304_not_modified(
    integration_app: object, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """304 response records not_modified and inserts zero articles."""
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(
        publisher=pub,
        url="https://punchng.com/feed.xml",
        etag='"cached-etag"',
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()

    respx.get(feed.url).respond(status_code=304)

    res = run_pipeline(feed.id)
    assert res.status == "not_modified"
    assert res.items_new == 0

    runs = (
        db.session.execute(db.select(FetchRun).where(FetchRun.feed_id == feed.id)).scalars().all()
    )
    assert len(runs) == 1
    assert runs[0].status == "not_modified"
    assert runs[0].http_status == 304


def test_pipeline_unapproved_or_inactive_feed_skipped(
    integration_app: object, clean_database: None
) -> None:
    """Unapproved and inactive feeds are skipped."""
    pub = create_publisher()
    feed_pending = create_feed(publisher=pub, approval_status="pending", is_active=True)
    feed_inactive = create_feed(publisher=pub, approval_status="approved", is_active=False)
    db.session.commit()

    res_pending = run_pipeline(feed_pending.id)
    assert res_pending.status == "skipped"
    assert "not approved" in (res_pending.error or "")

    res_inactive = run_pipeline(feed_inactive.id)
    assert res_inactive.status == "skipped"
    assert "inactive" in (res_inactive.error or "")

    # Inactive publisher skips feed even if feed is approved and active
    pub_inactive = create_publisher(is_active=False)
    feed_pub_inactive = create_feed(
        publisher=pub_inactive, approval_status="approved", is_active=True
    )
    db.session.commit()

    res_pub_inactive = run_pipeline(feed_pub_inactive.id)
    assert res_pub_inactive.status == "skipped"
    assert "Publisher is inactive" in (res_pub_inactive.error or "")


@respx.mock
def test_pipeline_consecutive_failure_and_backoff(
    integration_app: object, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Consecutive failures increment backoff and auto-disable feed at 20 failures."""
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(
        publisher=pub,
        url="https://punchng.com/failing-feed.xml",
        consecutive_failures=19,
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()

    respx.get(feed.url).respond(status_code=500)

    res = run_pipeline(feed.id)
    assert res.status == "error"

    runs = (
        db.session.execute(db.select(FetchRun).where(FetchRun.feed_id == feed.id)).scalars().all()
    )
    assert len(runs) == 1
    assert runs[0].status == "error"

    db.session.refresh(feed)
    assert feed.consecutive_failures == 20
    assert feed.is_active is False  # Auto-disabled
