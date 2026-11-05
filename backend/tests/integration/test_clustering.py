"""Actual PostgreSQL candidate filters, Jaccard, ordering, and read-only behavior."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask

from app.core.entries import CategoryAssignment, ClassificationResult, TagAssignment, ValidatedEntry
from app.extensions import db
from app.models.articles import Article, ArticleTag
from app.models.categories import Category
from app.models.publishers import Feed
from app.models.tags import Tag
from app.services.clustering import ClusteringInput, propose_cluster, propose_for_entry
from tests.factories import (
    create_article,
    create_category,
    create_feed,
    create_story_cluster,
    create_tag,
)

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 5, 12, tzinfo=UTC)


@pytest.fixture
def scene(
    integration_app: Flask, clean_database: None
) -> tuple[ClusteringInput, Feed, tuple[int, ...]]:
    category = create_category()
    source_feed = create_feed()
    candidate_feed = create_feed()
    tags = tuple(create_tag().id for _ in range(3))
    incoming = ClusteringInput(
        source_feed.publisher_id,
        source_feed.id,
        "president meets central bank governor",
        NOW,
        category.id,
        frozenset(tags[:2]),
    )
    return incoming, candidate_feed, tags


def candidate(incoming: ClusteringInput, feed: Feed, *, tags: tuple[int, ...] = ()) -> Article:
    cluster = create_story_cluster(
        primary_category=db.session.get(Category, incoming.primary_category_id)
        if incoming.primary_category_id is not None
        else None
    )
    article = create_article(
        feed=feed,
        publisher=feed.publisher,
        story_cluster=cluster,
        title_normalised=incoming.title_normalised,
        published_at=incoming.published_at,
    )
    db.session.add_all(
        ArticleTag(article_id=article.id, tag_id=tag, source="alias_match") for tag in tags
    )
    db.session.flush()
    return article


def test_score_uses_real_trigrams_and_union(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]],
) -> None:
    incoming, feed, tags = scene
    article = candidate(incoming, feed, tags=tags)
    result = propose_cluster(incoming)
    assert result.action == "join"
    assert result.best_candidate is not None
    assert result.best_candidate.article_id == article.id
    assert result.best_candidate.title_similarity == 1.0
    assert result.best_candidate.tag_jaccard == pytest.approx(2 / 3)
    assert result.best_candidate.score == pytest.approx(0.6 + 0.4 * 2 / 3)


@pytest.mark.parametrize(
    "offset,eligible", [(36, True), (-36, True), (36.000001, False), (-36.000001, False)]
)
def test_publication_window_boundaries(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]], offset: float, eligible: bool
) -> None:
    incoming, feed, _ = scene
    candidate(replace(incoming, published_at=NOW + timedelta(hours=offset)), feed)
    result = propose_cluster(incoming)
    assert result.candidates_considered == int(eligible)


@pytest.mark.parametrize(
    "excluded", ["publisher", "feed", "locked", "held", "hidden", "duplicate", "same-publisher"]
)
def test_candidate_exclusions(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]], excluded: str
) -> None:
    incoming, feed, _ = scene
    if excluded == "same-publisher":
        feed = db.session.get(Feed, incoming.feed_id)
    article = candidate(incoming, feed)
    if excluded == "publisher":
        feed.publisher.is_active = False
    elif excluded == "feed":
        feed.is_active = False
    elif excluded == "locked":
        article.story_cluster.is_locked = True
    elif excluded in ("held", "hidden"):
        article.visibility = excluded
    elif excluded == "duplicate":
        article.duplicate_of_id = article.id
    db.session.flush()
    result = propose_cluster(incoming)
    assert result.action == "new"
    assert result.candidates_considered == 0


def test_category_or_two_active_tags(scene: tuple[ClusteringInput, Feed, tuple[int, ...]]) -> None:
    incoming, feed, tags = scene
    article = candidate(incoming, feed, tags=tags[:2])
    without_category = replace(incoming, primary_category_id=None)
    assert propose_cluster(without_category).action == "join"
    assert propose_cluster(replace(without_category, tag_ids=frozenset(tags[:1]))).action == "new"
    db.session.get(Tag, tags[1]).is_active = False
    db.session.flush()
    assert propose_cluster(without_category).action == "new"
    assert article.story_cluster_id is not None


def test_empty_union_and_grey_zone(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]], integration_app: Flask
) -> None:
    incoming, feed, tags = scene
    article = candidate(incoming, feed)
    result = propose_cluster(replace(incoming, tag_ids=frozenset()))
    assert result.best_candidate.tag_jaccard == 0
    assert result.best_candidate.score == 0.6
    # Explicit threshold setup makes this a boundary test independent of later
    # reviewed default tuning against development-only real headline pairs.
    integration_app.config.update(
        CLUSTERING_JOIN_THRESHOLD=0.45, CLUSTERING_SUGGESTION_THRESHOLD=0.35
    )
    article.title_normalised = "zzzz zzzz zz"
    db.session.add_all(
        ArticleTag(article_id=article.id, tag_id=tag, source="alias_match") for tag in tags[:2]
    )
    db.session.flush()
    grey = propose_cluster(replace(incoming, title_normalised="aaaa aaaa aa"))
    assert grey.action == "suggest"
    assert grey.best_candidate.score == 0.4


@pytest.mark.parametrize(
    "excluded", ["held", "hidden", "duplicate", "feed", "publisher", "mismatch"]
)
def test_incoming_eligibility(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]], excluded: str
) -> None:
    incoming, feed, _ = scene
    candidate(incoming, feed)
    source_feed = db.session.get(Feed, incoming.feed_id)
    if excluded in ("held", "hidden"):
        incoming = replace(incoming, visibility=excluded)
    elif excluded == "duplicate":
        incoming = replace(incoming, duplicate_of_id=1)
    elif excluded == "feed":
        source_feed.is_active = False
    elif excluded == "publisher":
        source_feed.publisher.is_active = False
    else:
        incoming = replace(incoming, publisher_id=feed.publisher_id)
    db.session.flush()
    assert propose_cluster(incoming).action == "new"


def test_stable_ties_streaming_and_no_autoflush(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]], integration_app: Flask
) -> None:
    incoming, feed, _ = scene
    first = candidate(incoming, feed)
    candidate(incoming, feed)
    candidate(incoming, feed)
    integration_app.config["CLUSTERING_BATCH_SIZE"] = 1
    pending = Tag(slug="pending", name="Pending", kind="topic")
    db.session.add(pending)
    result = propose_cluster(incoming)
    assert result.candidates_considered == 3
    assert result.best_candidate.article_id == first.id
    assert pending in db.session.new
    assert not db.session.dirty


def test_stage_value_adapter_keeps_hold_flags(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]],
) -> None:
    incoming, feed, _ = scene
    candidate(incoming, feed)
    entry = ValidatedEntry(
        "https://example.com/item",
        "https://example.com/item",
        "a" * 64,
        "b" * 64,
        "A normal headline",
        incoming.title_normalised,
        None,
        NOW,
        None,
        None,
        None,
        flags=["sponsored_suspect"],
    )
    classification = ClassificationResult(
        categories=(CategoryAssignment(incoming.primary_category_id, "feed"),),
        tags=tuple(TagAssignment(t, "alias_match") for t in incoming.tag_ids),
    )
    assert (
        propose_for_entry(
            entry, classification, publisher_id=incoming.publisher_id, feed_id=incoming.feed_id
        ).action
        == "new"
    )


def test_later_batch_can_replace_best_candidate(
    scene: tuple[ClusteringInput, Feed, tuple[int, ...]], integration_app: Flask
) -> None:
    incoming, feed, tags = scene
    candidate(incoming, feed)
    better = candidate(incoming, feed, tags=tags[:2])
    integration_app.config["CLUSTERING_BATCH_SIZE"] = 1
    result = propose_cluster(incoming)
    assert result.candidates_considered == 2
    assert result.best_candidate is not None
    assert result.best_candidate.article_id == better.id
    assert result.best_candidate.score == 1.0
