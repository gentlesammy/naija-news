"""Public projections enforce visibility, bounded queries, and read-only sessions."""

from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import event

from app.errors import NotFound, ServiceUnavailable, ValidationFailed
from app.extensions import db
from app.models.articles import ArticleCategory, ArticleTag
from app.schemas.articles import ArticleSchema
from app.schemas.stories import StorySchema
from app.services import public_queries as reads
from app.services import stories
from app.services.public_eligibility import eligible_article_ids
from tests.factories import (
    create_article,
    create_category,
    create_publisher,
    create_story_cluster,
    create_tag,
)

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 10, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    "excluded", ["held", "hidden", "duplicate", "feed", "publisher", "mismatch"]
)
def test_visibility_is_shared_by_reads_and_aggregate_members(
    integration_app: Flask, clean_database: None, excluded: str
) -> None:
    visible = create_article()
    other = create_article()
    if excluded in {"held", "hidden"}:
        other.visibility = excluded
    elif excluded == "duplicate":
        other.duplicate_of_id = visible.id
    elif excluded == "feed":
        other.feed.is_active = False
    elif excluded == "publisher":
        other.publisher.is_active = False
    else:
        other.feed.publisher = visible.publisher
    ids = [visible.id, other.id]
    cluster_id = other.story_cluster_id
    db.session.commit()
    assert [a.id for a in reads.project_articles(ids)] == [visible.id]
    assert db.session.execute(stories.eligible_member_ids(cluster_id)).scalars().all() == []
    with pytest.raises(NotFound):
        reads.get_public_article(other.id)
    with pytest.raises(NotFound):
        reads.get_public_story(cluster_id, reference_time=NOW)


def test_filters_and_nested_tag_visibility(integration_app: Flask, clean_database: None) -> None:
    article = create_article(published_at=NOW)
    categories = [create_category() for _ in range(2)]
    tags = [create_tag(), create_tag(is_active=False)]
    db.session.add_all(
        [ArticleCategory(article_id=article.id, category_id=c.id) for c in categories]
    )
    db.session.add_all([ArticleTag(article_id=article.id, tag_id=t.id) for t in tags])
    db.session.commit()
    query = eligible_article_ids(
        category_id=categories[0].id,
        tag_id=tags[0].id,
        publisher_id=article.publisher_id,
        since=NOW,
    )
    assert db.session.execute(query).scalars().all() == [article.id]
    assert db.session.execute(eligible_article_ids(tag_id=tags[1].id)).scalars().all() == []
    data = ArticleSchema().dump(reads.get_public_article(article.id))
    assert len(data["categories"]) == 2 and [t["id"] for t in data["tags"]] == [tags[0].id]
    assert data["image"] is None
    assert not ({"feed_id", "hidden_reason", "content_hash", "flags"} & data.keys())


def test_locked_lead_fallback_and_live_aggregates(
    integration_app: Flask, clean_database: None
) -> None:
    cluster = create_story_cluster(is_locked=True, publisher_count=999, score=999.0)
    members = [create_article(story_cluster=cluster, published_at=NOW) for _ in range(6)]
    cluster.lead_article_id = members[-1].id
    db.session.commit()
    view = reads.get_public_story(cluster.id, reference_time=NOW)
    assert view.lead_article.id == members[-1].id
    assert view.publisher_count == 6 and view.score == pytest.approx(6**0.8)
    assert len(view.other_outlets) == 3
    assert view.lead_article.publisher.id not in {p.id for p in view.other_outlets}
    members[-1].visibility = "held"
    db.session.commit()
    view = reads.get_public_story(cluster.id, reference_time=NOW)
    assert view.lead_article.id == members[0].id
    assert view.publisher_count == 5 and view.score == pytest.approx(5**0.8)
    assert cluster.lead_article_id == members[-1].id  # GET never repairs persisted state.
    stories.recompute_cluster(cluster.id, reference_time=NOW)
    assert cluster.publisher_count == view.publisher_count and cluster.score == view.score
    db.session.rollback()


def test_read_queries_are_constant_and_do_not_autoflush(
    integration_app: Flask, clean_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    articles = [create_article(published_at=NOW) for _ in range(20)]
    ids = [a.id for a in articles]
    cluster_ids = [a.story_cluster_id for a in articles]
    publisher = articles[0].publisher
    original_name = publisher.name
    db.session.commit()
    publisher.name = "Uncommitted name"
    statements: list[str] = []

    def observe(conn, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().upper().startswith(("SELECT", "WITH")), statement
        statements.append(statement)

    def no_commit():
        pytest.fail("Read committed")

    event.listen(db.engine, "before_cursor_execute", observe)
    monkeypatch.setattr(db.session(), "commit", no_commit)
    try:
        one = reads.project_articles(ids[:1])
        small = len(statements)
        statements.clear()
        many = reads.project_articles(ids)
        assert len(statements) == small == 3 and len(many) == 20
        assert one[0].publisher.name == original_name and publisher.name == "Uncommitted name"
        statements.clear()
        reads.project_stories(cluster_ids[:1], reference_time=NOW)
        small = len(statements)
        statements.clear()
        projected = reads.project_stories(cluster_ids, reference_time=NOW)
        assert len(statements) == small == 5 and len(projected) == 20
        statements.clear()
        ArticleSchema(many=True).dump(many)
        StorySchema(many=True).dump(projected)
        assert statements == []
    finally:
        event.remove(db.engine, "before_cursor_execute", observe)


def test_reference_details_and_bounds(integration_app: Flask, clean_database: None) -> None:
    tag = create_tag(is_active=False)
    publisher = create_publisher(is_active=False)
    db.session.commit()
    with pytest.raises(NotFound):
        reads.get_public_tag(tag.slug)
    with pytest.raises(NotFound):
        reads.get_public_publisher(publisher.slug)
    with pytest.raises(ValidationFailed):
        reads.project_articles(list(range(1, 102)))
    assert reads.project_articles([]) == reads.project_stories([], reference_time=NOW) == ()


def test_excess_metadata_is_not_silently_truncated(
    integration_app: Flask, clean_database: None
) -> None:
    article = create_article()
    for _ in range(101):
        tag = create_tag()
        db.session.add(ArticleTag(article_id=article.id, tag_id=tag.id))
    db.session.commit()
    with pytest.raises(ServiceUnavailable):
        reads.get_public_article(article.id)
