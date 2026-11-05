"""Read-only stage 5 classification using real PostgreSQL and Redis."""

from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import event

from app.core.entries import CategoryAssignment, TagAssignment, ValidatedEntry
from app.extensions import db, redis_client
from app.ingestion.classifier import classify_entry
from app.models.articles import Article, ArticleCategory, ArticleFlag, ArticleTag
from app.models.categories import CategoryMapping, UnmappedLabelObservation
from app.models.reviews import ReviewItem
from app.models.tags import Tag, TagAlias
from app.services.categories import resolve_categories
from app.services.tags import DICTIONARY_VERSION_KEY, get_dictionary, match_tags
from tests.factories import create_article, create_category, create_feed, create_tag

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def dictionary_version(integration_app: Flask) -> Generator[None, None, None]:
    redis_client.client.delete(DICTIONARY_VERSION_KEY)
    yield
    redis_client.client.delete(DICTIONARY_VERSION_KEY)


def test_category_service_uses_two_queries_for_many_labels(
    integration_app: Flask, clean_database: None
) -> None:
    create_category(slug="top-stories", sort_order=0)
    politics = create_category(slug="politics", sort_order=10)
    economy = create_category(slug="economy", sort_order=20)
    feed = create_feed(default_category=economy)
    db.session.add_all(
        [
            CategoryMapping(scope="global", source_label_normalised="metro", category=economy),
            CategoryMapping(
                scope="publisher",
                scope_id=feed.publisher_id,
                source_label_normalised="metro",
                category=politics,
            ),
            CategoryMapping(
                scope="feed", scope_id=feed.id, source_label_normalised="skip", is_ignored=True
            ),
        ]
    )
    db.session.commit()
    # Capture scalar values before the query counter: commit expires ORM objects.
    feed_id, publisher_id, default_id = feed.id, feed.publisher_id, economy.id
    queries = []

    def record(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        queries.append(statement)

    event.listen(db.engine, "before_cursor_execute", record)
    try:
        result = resolve_categories(
            "",
            ["metro", "skip", *[f"unknown {i}" for i in range(200)]],
            feed_id=feed_id,
            publisher_id=publisher_id,
            default_category_id=default_id,
        )
    finally:
        event.remove(db.engine, "before_cursor_execute", record)
    assert len(queries) == 2
    assert result.categories == (
        CategoryAssignment(economy.id, "feed"),
        CategoryAssignment(politics.id, "feed"),
    )
    assert len(result.unmapped_labels) == 200


def test_example_manual_links_and_no_persistence_or_autoflush(
    integration_app: Flask, clean_database: None
) -> None:
    create_category(slug="top-stories")
    politics = create_category(slug="politics")
    manual = create_category(slug="health")
    feed = create_feed(default_category=politics)
    tinubu = create_tag(slug="bola-tinubu", kind="person")
    cbn = create_tag(slug="cbn", kind="organisation")
    abuja = create_tag(slug="fct-abuja", kind="place")
    inactive = create_tag(is_active=False)
    db.session.add_all(
        [
            TagAlias(tag=tinubu, alias="tinubu"),
            TagAlias(tag=cbn, alias="cbn", is_acronym=True),
            TagAlias(tag=abuja, alias="abuja"),
            TagAlias(tag=inactive, alias="governor"),
        ]
    )
    article = create_article(feed=feed, publisher=feed.publisher)
    db.session.add_all(
        [
            ArticleCategory(article=article, category=manual, source="manual"),
            ArticleTag(article=article, tag=tinubu, source="manual"),
        ]
    )
    db.session.commit()
    ids = (feed.id, feed.publisher_id, politics.id, manual.id, tinubu.id, cbn.id, abuja.id)
    tables = (
        Article,
        ArticleCategory,
        ArticleTag,
        ArticleFlag,
        ReviewItem,
        UnmappedLabelObservation,
    )
    with db.engine.connect() as connection:
        before = [
            connection.execute(db.select(db.func.count()).select_from(t)).scalar_one()
            for t in tables
        ]
    pending = Tag(slug="pending", name="Pending", kind="topic")
    db.session.add(pending)
    entry = ValidatedEntry(
        raw_url="https://example.com/article",
        canonical_url="https://example.com/article",
        url_hash="a" * 64,
        content_hash="b" * 64,
        title="President Bola Tinubu meets CBN governor in Abuja",
        title_normalised="example",
        summary=None,
        published_at=datetime(2026, 11, 5, tzinfo=UTC),
        guid=None,
        author=None,
        image_url=None,
        feed_categories=["unmapped"],
        flags=["date_suspect"],
    )
    result = classify_entry(
        entry,
        feed_id=ids[0],
        publisher_id=ids[1],
        default_category_id=ids[2],
        existing_categories=(CategoryAssignment(ids[3], "manual"),),
        existing_tags=(TagAssignment(ids[4], "manual"),),
    )
    assert result.categories == (
        CategoryAssignment(ids[2], "feed"),
        CategoryAssignment(ids[3], "manual"),
    )
    assert result.tags == (
        TagAssignment(ids[4], "manual"),
        TagAssignment(ids[5], "alias_match"),
        TagAssignment(ids[6], "alias_match"),
    )
    assert result.unmapped_labels == ("unmapped",)
    assert result.flags == ()
    assert entry.flags == ["date_suspect"]
    assert pending in db.session.new
    with db.engine.connect() as connection:
        assert before == [
            connection.execute(db.select(db.func.count()).select_from(t)).scalar_one()
            for t in tables
        ]
        assert connection.execute(db.select(db.func.count(Tag.id))).scalar_one() == 4


def test_dictionary_sees_only_committed_data_and_version_changes(
    integration_app: Flask, clean_database: None
) -> None:
    tag = create_tag()
    alias = TagAlias(tag=tag, alias="tinubu")
    db.session.add(alias)
    db.session.commit()
    tag_id = tag.id
    alias.alias = "renamed"
    db.session.flush()
    # Independent loader must not cache this uncommitted spelling.
    assert match_tags("Tinubu") == (TagAssignment(tag_id, "alias_match"),)
    assert match_tags("Renamed") == ()
    db.session.rollback()
    tag.is_active = False
    db.session.commit()
    redis_client.client.incr(DICTIONARY_VERSION_KEY)
    assert get_dictionary() == ()
