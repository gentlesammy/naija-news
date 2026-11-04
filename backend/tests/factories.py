"""Model test factories for creating test database entities."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from app.extensions import db
from app.models.articles import Article
from app.models.categories import Category
from app.models.media import Image
from app.models.publishers import Feed, FetchRun, Publisher, RejectedItem
from app.models.stories import StoryCluster
from app.models.tags import Tag

_counter = 0


def _next_id() -> int:
    global _counter
    _counter += 1
    return _counter


def create_publisher(
    slug: str | None = None,
    name: str = "Test Publisher",
    website_url: str = "https://example.com",
    allowed_domains: list[str] | None = None,
    **kwargs: Any,
) -> Publisher:
    uid = _next_id()
    pub = Publisher(
        slug=slug or f"test-publisher-{uid}",
        name=f"{name} {uid}",
        website_url=website_url,
        allowed_domains=allowed_domains or ["example.com"],
        **kwargs,
    )
    db.session.add(pub)
    db.session.flush()
    return pub


def create_category(
    slug: str | None = None,
    name: str = "Test Category",
    keywords: list[str] | None = None,
    **kwargs: Any,
) -> Category:
    uid = _next_id()
    cat = Category(
        slug=slug or f"test-cat-{uid}",
        name=f"{name} {uid}",
        keywords=keywords or ["test"],
        **kwargs,
    )
    db.session.add(cat)
    db.session.flush()
    return cat


def create_feed(
    publisher: Publisher | None = None,
    url: str | None = None,
    default_category: Category | None = None,
    **kwargs: Any,
) -> Feed:
    uid = _next_id()
    if publisher is None:
        publisher = create_publisher()
    feed = Feed(
        publisher=publisher,
        url=url or f"https://example.com/feed-{uid}.xml",
        default_category=default_category,
        **kwargs,
    )
    db.session.add(feed)
    db.session.flush()
    return feed


def create_tag(
    slug: str | None = None,
    name: str = "Test Tag",
    kind: str = "topic",
    **kwargs: Any,
) -> Tag:
    uid = _next_id()
    tag = Tag(
        slug=slug or f"test-tag-{uid}",
        name=f"{name} {uid}",
        kind=kind,
        **kwargs,
    )
    db.session.add(tag)
    db.session.flush()
    return tag


def create_image(
    source_url: str | None = None,
    status: str = "pending",
    **kwargs: Any,
) -> Image:
    uid = _next_id()
    url = source_url or f"https://example.com/images/img-{uid}.jpg"
    img = Image(
        source_url=url,
        source_url_hash=hashlib.sha256(url.encode("utf-8")).hexdigest(),
        status=status,
        **kwargs,
    )
    db.session.add(img)
    db.session.flush()
    return img


def create_story_cluster(
    primary_category: Category | None = None,
    first_seen_at: datetime | None = None,
    last_updated_at: datetime | None = None,
    **kwargs: Any,
) -> StoryCluster:
    now = datetime.now(UTC)
    cluster = StoryCluster(
        primary_category=primary_category,
        first_seen_at=first_seen_at or now,
        last_updated_at=last_updated_at or now,
        **kwargs,
    )
    db.session.add(cluster)
    db.session.flush()
    return cluster


def create_article(
    publisher: Publisher | None = None,
    feed: Feed | None = None,
    story_cluster: StoryCluster | None = None,
    title: str = "Test Article Headline",
    url: str | None = None,
    guid: str | None = None,
    published_at: datetime | None = None,
    **kwargs: Any,
) -> Article:
    uid = _next_id()
    if publisher is None:
        publisher = create_publisher()
    if feed is None:
        feed = create_feed(publisher=publisher)
    if story_cluster is None:
        story_cluster = create_story_cluster()

    article_url = url or f"https://example.com/articles/article-{uid}"
    default_url_hash = hashlib.sha256(article_url.encode("utf-8")).hexdigest()
    default_content_hash = hashlib.sha256(f"content-{uid}".encode()).hexdigest()
    calc_url_hash = kwargs.pop("url_hash", default_url_hash)
    calc_content_hash = kwargs.pop("content_hash", default_content_hash)
    calc_title_norm = kwargs.pop("title_normalised", f"{title.lower()} {uid}")
    now = datetime.now(UTC)

    article = Article(
        publisher=publisher,
        feed=feed,
        story_cluster=story_cluster,
        guid=guid if guid is not None else f"guid-{uid}",
        url=article_url,
        canonical_url=article_url,
        url_hash=calc_url_hash,
        content_hash=calc_content_hash,
        title=f"{title} {uid}",
        title_normalised=calc_title_norm,
        published_at=published_at or now,
        fetched_at=now,
        **kwargs,
    )
    db.session.add(article)
    db.session.flush()
    return article


def create_fetch_run(
    feed: Feed | None = None,
    started_at: datetime | None = None,
    status: str = "success",
    **kwargs: Any,
) -> FetchRun:
    if feed is None:
        feed = create_feed()
    now = datetime.now(UTC)
    run = FetchRun(
        feed=feed,
        started_at=started_at or now,
        status=status,
        **kwargs,
    )
    db.session.add(run)
    db.session.flush()
    return run


def create_rejected_item(
    feed: Feed | None = None,
    created_at: datetime | None = None,
    reason: str = "stale_date",
    **kwargs: Any,
) -> RejectedItem:
    if feed is None:
        feed = create_feed()
    now = datetime.now(UTC)
    item = RejectedItem(
        feed=feed,
        reason=reason,
        created_at=created_at or now,
        **kwargs,
    )
    db.session.add(item)
    db.session.flush()
    return item
