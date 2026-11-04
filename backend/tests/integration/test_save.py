"""Integration tests for Stage 6: Save article and update story cluster against PostgreSQL."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest

from app.extensions import db
from app.ingestion.stages.save import save_article
from app.ingestion.stages.validate import ValidatedEntry
from app.models.articles import ArticleCategory, ArticleFlag
from app.models.media import Image
from app.models.stories import StoryCluster
from tests.factories import create_category, create_feed, create_publisher

pytestmark = [pytest.mark.integration]


def _make_entry(
    url: str,
    title: str = "Test Headline for Save Stage",
    image_url: str | None = None,
    flags: list[str] | None = None,
) -> ValidatedEntry:
    canonical = url.rstrip("/")
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
    return ValidatedEntry(
        raw_url=url,
        canonical_url=canonical,
        url_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        content_hash=hashlib.sha256(title.encode("utf-8")).hexdigest(),
        title=title,
        title_normalised=title.lower(),
        summary="Test summary",
        published_at=now,
        guid=f"guid-{canonical}",
        author="Author",
        image_url=image_url,
        flags=flags or [],
    )


def test_save_article_creates_cluster_and_links(
    integration_app: object, clean_database: None
) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    cat = create_category(slug="politics", name="Politics")
    feed = create_feed(publisher=pub, default_category=cat)
    db.session.commit()

    entry = _make_entry(
        url="https://punchng.com/article-save-test",
        title="Headline to be saved with cluster",
        image_url="https://punchng.com/images/headline.jpg",
    )

    result = save_article(entry, feed=feed)
    assert result.saved is True
    assert result.article is not None

    art = result.article
    assert art.url_hash == entry.url_hash
    assert art.visibility == "visible"

    # Verify cluster
    cluster = db.session.get(StoryCluster, art.story_cluster_id)
    assert cluster is not None
    assert cluster.lead_article_id == art.id
    assert cluster.article_count == 1
    assert cluster.publisher_count == 1
    assert cluster.primary_category_id == cat.id

    # Verify image record created
    assert art.image_id is not None
    img = db.session.get(Image, art.image_id)
    assert img is not None
    assert img.source_url == "https://punchng.com/images/headline.jpg"
    assert img.status == "pending"

    # Verify default category linked
    cat_link = (
        db.session.execute(db.select(ArticleCategory).where(ArticleCategory.article_id == art.id))
        .scalars()
        .first()
    )
    assert cat_link is not None
    assert cat_link.category_id == cat.id


def test_save_article_held_visibility_on_soft_flags(
    integration_app: object, clean_database: None
) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(publisher=pub)
    db.session.commit()

    entry = _make_entry(
        url="https://punchng.com/sponsored-article",
        title="Special Sponsored Report on Real Estate",
        flags=["sponsored_suspect"],
    )

    result = save_article(entry, feed=feed)
    assert result.saved is True
    assert result.article is not None
    assert result.article.visibility == "held"
    assert "held_by_flag:sponsored_suspect" in (result.article.hidden_reason or "")

    # Verify flag recorded
    flags = (
        db.session.execute(
            db.select(ArticleFlag).where(ArticleFlag.article_id == result.article.id)
        )
        .scalars()
        .all()
    )
    assert len(flags) == 1
    assert flags[0].flag == "sponsored_suspect"


def test_save_article_conflict_returns_unsaved_result(
    integration_app: object, clean_database: None
) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(publisher=pub)
    db.session.commit()

    entry = _make_entry(url="https://punchng.com/conflict-test")

    # First save succeeds
    res1 = save_article(entry, feed=feed)
    assert res1.saved is True

    # Second save with exact same url_hash triggers conflict handling
    res2 = save_article(entry, feed=feed)
    assert res2.saved is False
    assert res2.article is not None
    assert res2.article.id == res1.article.id
