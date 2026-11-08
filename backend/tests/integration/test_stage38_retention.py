"""Retention repairs every affected public story and has a SELECT-only preview."""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import event, func

from app.core import cache
from app.extensions import db, redis_client
from app.models.articles import Article, ArticleCategory
from app.models.categories import UnmappedLabelObservation
from app.models.stories import StoryCluster
from app.services import retention, stories
from tests.factories import (
    create_article,
    create_category,
    create_feed,
    create_image,
    create_story_cluster,
)

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 6, 12, tzinfo=UTC)


@pytest.fixture
def calls(
    integration_app: Flask, clean_database: None
) -> Generator[list[tuple[str, ...]], None, None]:
    redis_client.client.flushdb()
    seen: list[tuple[str, ...]] = []
    integration_app.extensions["cache_dispatcher"] = seen.append
    yield seen
    db.session.rollback()
    redis_client.client.flushdb()


@pytest.mark.parametrize("expired_lead", [False, True])
def test_prune_repairs_locked_cluster_even_when_lead_survives(
    calls: list[tuple[str, ...]],
    expired_lead: bool,
) -> None:
    category = create_category(slug="retained")
    expired_category = create_category(slug="expired")
    cluster = create_story_cluster(is_locked=True)
    feed = create_feed(default_category=category)
    old_feed = create_feed(default_category=expired_category)
    live = create_article(
        publisher=feed.publisher,
        feed=feed,
        story_cluster=cluster,
        published_at=NOW - timedelta(hours=1),
    )
    old = create_article(
        publisher=old_feed.publisher,
        feed=old_feed,
        story_cluster=cluster,
        published_at=NOW - timedelta(days=181),
    )
    db.session.add_all(
        [
            ArticleCategory(article_id=live.id, category_id=category.id, source="feed"),
            ArticleCategory(article_id=old.id, category_id=expired_category.id, source="feed"),
        ]
    )
    cluster.lead_article_id = old.id if expired_lead else live.id
    cluster.article_count = cluster.publisher_count = 2
    cluster.score = 123
    db.session.commit()
    cluster_id, live_id, old_id = cluster.id, live.id, old.id
    calls.clear()
    result = retention.prune_expired_data(reference_time=NOW, batch_size=1)
    assert result.articles_pruned == 1
    db.session.expire_all()
    repaired = db.session.get(StoryCluster, cluster_id)
    assert repaired.is_locked and repaired.lead_article_id == live_id
    assert repaired.article_count == repaired.publisher_count == 1
    assert repaired.primary_category_id == category.id
    assert repaired.score == pytest.approx(stories.decayed_score(1, live.published_at, NOW))
    assert db.session.get(Article, old_id) is None
    assert len(calls) == 1
    assert {"articles", "category:retained", "category:expired", f"story:{cluster_id}"} <= set(
        calls[0]
    )
    assert redis_client.client.get("v:global") == "1"


def test_prune_repairs_duplicate_references_and_invalidates_deleted_story(
    calls: list[tuple[str, ...]],
) -> None:
    feed = create_feed()
    original = create_article(
        feed=feed, publisher=feed.publisher, published_at=NOW - timedelta(days=190)
    )
    live = create_article(
        feed=feed,
        publisher=feed.publisher,
        duplicate_of_id=original.id,
        published_at=NOW - timedelta(hours=1),
    )
    db.session.commit()
    original_id, old_cluster_id, live_cluster_id = (
        original.id,
        original.story_cluster_id,
        live.story_cluster_id,
    )
    result = retention.prune_expired_data(reference_time=NOW, batch_size=1)
    assert result.articles_pruned == result.clusters_pruned == 1
    db.session.expire_all()
    assert db.session.get(Article, original_id) is None
    assert live.duplicate_of_id is None
    assert db.session.get(StoryCluster, live_cluster_id).article_count == 1
    assert {f"story:{old_cluster_id}", f"story:{live_cluster_id}", "articles"} <= set(calls[0])


def test_dry_run_is_select_only_and_preserves_versions_until_real_prune(
    calls: list[tuple[str, ...]],
) -> None:
    feed = create_feed()
    image = create_image()
    old = create_article(
        feed=feed,
        publisher=feed.publisher,
        image_id=image.id,
        published_at=NOW - timedelta(days=190),
    )
    db.session.add_all(
        [
            UnmappedLabelObservation(
                feed_id=feed.id,
                source_label_normalised="old",
                article_url_hash="a" * 64,
                observed_day=(NOW - timedelta(days=31)).date(),
                sample_title="Old",
            ),
            UnmappedLabelObservation(
                feed_id=feed.id,
                source_label_normalised="new",
                article_url_hash="b" * 64,
                observed_day=(NOW - timedelta(days=30)).date(),
                sample_title="New",
            ),
        ]
    )
    db.session.commit()
    before = cache.read_versions(["global", "tag_dictionary"]).identity
    statements: list[str] = []

    def record(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        statements.append(statement)

    event.listen(db.engine, "before_cursor_execute", record)
    try:
        preview = retention.prune_expired_data(reference_time=NOW, dry_run=True, batch_size=1)
    finally:
        event.remove(db.engine, "before_cursor_execute", record)
    assert statements and all(s.lstrip().upper().startswith("SELECT") for s in statements)
    assert preview.articles_pruned == preview.clusters_pruned == preview.images_pruned == 1
    assert preview.observations_pruned == 1
    assert cache.read_versions(["global", "tag_dictionary"]).identity == before and calls == []
    assert db.session.get(Article, old.id) is not None
    real = retention.prune_expired_data(reference_time=NOW, batch_size=1)
    assert (
        real.articles_pruned
        == real.clusters_pruned
        == real.images_pruned
        == real.observations_pruned
        == 1
    )
    assert db.session.execute(db.select(func.count(UnmappedLabelObservation.id))).scalar_one() == 1
    assert len(calls) == 1
    calls.clear()
    second = retention.prune_expired_data(reference_time=NOW)
    assert second.articles_pruned == second.observations_pruned == 0 and calls == []


def test_prune_failure_rolls_back_rows_and_refresh_intent(
    calls: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = create_article(published_at=NOW - timedelta(days=190))
    db.session.commit()
    old_id = old.id
    before = cache.read_versions(["global"]).identity

    def fail() -> None:
        raise RuntimeError("injected commit failure")

    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", fail)
        with pytest.raises(RuntimeError, match="injected"):
            retention.prune_expired_data(reference_time=NOW)
    assert db.session.get(Article, old_id) is not None
    assert cache.read_versions(["global"]).identity == before and calls == []
    retention.prune_expired_data(reference_time=NOW)
    assert len(calls) == 1
