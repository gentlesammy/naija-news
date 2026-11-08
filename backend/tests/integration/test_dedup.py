"""Integration tests for Stage 4: Three-level deduplication against PostgreSQL.

Tests Level 1 (feed_id, guid), Level 2 (url_hash + category merge),
and Level 3 (content_hash within 72h window for same publisher).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.extensions import db
from app.ingestion.stages.dedup import check_duplicate
from app.ingestion.stages.validate import ValidatedEntry
from app.models.articles import ArticleCategory
from tests.factories import create_category, create_feed, create_publisher

pytestmark = [pytest.mark.integration]


def _make_entry(
    url: str,
    title: str,
    title_normalised: str,
    content_hash: str,
    published_at: datetime,
    guid: str | None = None,
) -> ValidatedEntry:
    import hashlib

    canonical_url = url.rstrip("/")
    url_hash = hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()
    return ValidatedEntry(
        raw_url=url,
        canonical_url=canonical_url,
        url_hash=url_hash,
        content_hash=content_hash,
        title=title,
        title_normalised=title_normalised,
        summary="Sample summary text",
        published_at=published_at,
        guid=guid,
        author="Reporter",
        image_url=None,
    )


def test_dedup_level1_same_feed_same_guid(integration_app: object, clean_database: None) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(publisher=pub)
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    entry = _make_entry(
        url="https://punchng.com/article-1",
        title="Breaking News Article 1",
        title_normalised="breaking news article 1",
        content_hash="content-hash-1",
        published_at=now,
        guid="guid-12345",
    )

    # Initial check: not duplicate
    res1 = check_duplicate(entry, feed)
    assert res1.is_duplicate is False

    # Insert an article with the same guid and feed_id
    from tests.factories import create_article

    create_article(publisher=pub, feed=feed, guid="guid-12345", url=entry.canonical_url)
    db.session.commit()

    # Second check: caught by Level 1
    res2 = check_duplicate(entry, feed)
    assert res2.is_duplicate is True
    assert res2.level == 1
    assert res2.existing_article is not None


def test_dedup_level2_url_hash_merges_category(
    integration_app: object, clean_database: None
) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    cat1 = create_category(slug="politics", name="Politics")
    cat2 = create_category(slug="business", name="Business")

    feed1 = create_feed(publisher=pub, default_category=cat1)
    feed2 = create_feed(publisher=pub, default_category=cat2)
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    entry = _make_entry(
        url="https://punchng.com/shared-url",
        title="Headline across multiple categories",
        title_normalised="headline across multiple categories",
        content_hash="content-hash-shared",
        published_at=now,
        guid="guid-diff-1",
    )

    # Insert under feed1 with cat1
    from tests.factories import create_article

    art = create_article(
        publisher=pub,
        feed=feed1,
        url=entry.canonical_url,
        published_at=now,
    )
    db.session.add(ArticleCategory(article_id=art.id, category_id=cat1.id, source="feed"))
    db.session.commit()

    # Second entry on feed2 with different guid but same URL
    entry2 = _make_entry(
        url="https://punchng.com/shared-url",
        title="Headline across multiple categories",
        title_normalised="headline across multiple categories",
        content_hash="content-hash-shared",
        published_at=now,
        guid="guid-diff-2",
    )

    res = check_duplicate(entry2, feed2)
    assert res.is_duplicate is True
    assert res.level == 2
    assert res.existing_article is not None
    assert res.existing_article.id == art.id

    # Lookup is read-only. The owning save service applies the additive merge.
    assert db.session.get(ArticleCategory, (art.id, cat2.id)) is None
    from app.services.articles import save_article

    merged = save_article(entry2, feed2, fetched_at=now)
    assert not merged.saved and merged.metadata_updated

    # Verify cat2 was merged into article_categories
    cats = (
        db.session.execute(db.select(ArticleCategory).where(ArticleCategory.article_id == art.id))
        .scalars()
        .all()
    )
    linked_cat_ids = {c.category_id for c in cats}
    assert cat1.id in linked_cat_ids
    assert cat2.id in linked_cat_ids


def test_dedup_level3_same_publisher_same_content_hash_within_72h(
    integration_app: object, clean_database: None
) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(publisher=pub)
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    shared_content_hash = "abcdef0123456789abcdef0123456789"

    # Insert original article with url A
    from tests.factories import create_article

    art = create_article(
        publisher=pub,
        feed=feed,
        url="https://punchng.com/original-slug",
        published_at=now,
        content_hash=shared_content_hash,
    )
    db.session.commit()

    # Republished entry with DIFFERENT url and DIFFERENT guid (e.g. updated slug)
    entry_republished = _make_entry(
        url="https://punchng.com/updated-slug-modified",
        title="President Tinubu addresses the national economic summit",
        title_normalised="president tinubu addresses the national economic summit",
        content_hash=shared_content_hash,
        published_at=now + timedelta(hours=24),  # within 72h
        guid="new-guid-999",
    )

    res = check_duplicate(entry_republished, feed)
    assert res.is_duplicate is True
    assert res.level == 3
    assert res.existing_article is not None
    assert res.existing_article.id == art.id


def test_dedup_level3_bypassed_if_outside_72h_window(
    integration_app: object, clean_database: None
) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(publisher=pub)
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    shared_content_hash = "same-hash-old"

    from tests.factories import create_article

    create_article(
        publisher=pub,
        feed=feed,
        url="https://punchng.com/old-slug",
        published_at=now - timedelta(hours=80),  # > 72h ago
        content_hash=shared_content_hash,
    )
    db.session.commit()

    entry = _make_entry(
        url="https://punchng.com/new-slug",
        title="President Tinubu addresses the national economic summit",
        title_normalised="president tinubu addresses the national economic summit",
        content_hash=shared_content_hash,
        published_at=now,
        guid="different-guid",
    )

    res = check_duplicate(entry, feed)
    assert res.is_duplicate is False


def test_dedup_level3_bypassed_for_different_publisher(
    integration_app: object, clean_database: None
) -> None:
    pub1 = create_publisher(slug="punch", allowed_domains=["punchng.com"])
    pub2 = create_publisher(slug="vanguard", allowed_domains=["vanguardngr.com"])

    feed1 = create_feed(publisher=pub1)
    feed2 = create_feed(publisher=pub2)
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    shared_content_hash = "same-hash-different-pub"

    from tests.factories import create_article

    create_article(
        publisher=pub1,
        feed=feed1,
        url="https://punchng.com/story",
        published_at=now,
        content_hash=shared_content_hash,
    )
    db.session.commit()

    # Outlets covering the same story are NOT deduplicated across publishers
    entry = _make_entry(
        url="https://vanguardngr.com/story",
        title="President Tinubu addresses the national economic summit",
        title_normalised="president tinubu addresses the national economic summit",
        content_hash=shared_content_hash,
        published_at=now,
        guid="vanguard-guid",
    )

    res = check_duplicate(entry, feed2)
    assert res.is_duplicate is False


def test_dedup_level3_bypassed_for_generic_stoplist_title(
    integration_app: object, clean_database: None
) -> None:
    pub = create_publisher(allowed_domains=["punchng.com"])
    feed = create_feed(publisher=pub)
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    shared_content_hash = "stoplist-hash"

    from tests.factories import create_article

    create_article(
        publisher=pub,
        feed=feed,
        url="https://punchng.com/live-updates-day-1",
        published_at=now,
        content_hash=shared_content_hash,
    )
    db.session.commit()

    # Generic title in stoplist: should NOT be merged
    entry = _make_entry(
        url="https://punchng.com/live-updates-day-2",
        title="Live updates",
        title_normalised="live updates",
        content_hash=shared_content_hash,
        published_at=now,
        guid="guid-day-2",
    )

    res = check_duplicate(entry, feed)
    assert res.is_duplicate is False
