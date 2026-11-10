"""Ranked story navigation and exact arrival polling against PostgreSQL/Redis."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from flask import Flask
from sqlalchemy import event, update

from app.core import snapshots
from app.core.public_versions import encode_update_version
from app.extensions import db, redis_client
from app.models.articles import ArticleCategory, ArticleTag
from app.models.public_reads import PublicReadState
from app.services.arrivals import read_state, register_public_arrivals
from app.services.stories import acquire_assignment_lock
from tests.factories import (
    create_article,
    create_category,
    create_story_cluster,
    create_tag,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated(integration_app: Flask, clean_database: None):
    redis_client.client.flushdb()
    yield
    db.session.rollback()
    redis_client.client.flushdb()


def publish(*articles):
    db.session.flush()
    register_public_arrivals([a.id for a in articles])
    db.session.commit()


def story(*, outlets=1, published=None):
    cluster = create_story_cluster()
    articles = [
        create_article(story_cluster=cluster, published_at=published) for _ in range(outlets)
    ]
    publish(*articles)
    return cluster, articles


def test_five_outlets_outrank_singleton_with_live_distinct_counts(integration_app: Flask):
    now = datetime.now(UTC)
    multiple, members = story(outlets=5, published=now - timedelta(hours=1))
    singleton, _ = story(published=now - timedelta(minutes=10))
    duplicate_outlet = create_article(
        story_cluster=multiple,
        publisher=members[0].publisher,
        feed=members[0].feed,
        published_at=now - timedelta(hours=1),
    )
    publish(duplicate_outlet)
    result = integration_app.test_client().get("/api/v1/stories")
    assert result.status_code == 200, result.json
    data = result.json["data"]
    assert [row["id"] for row in data] == [multiple.id, singleton.id]
    assert data[0]["publisher_count"] == 5 and len(data[0]["other_outlets"]) == 3
    assert data[0]["score"] == pytest.approx(5**0.8 * 2 ** (-1 / 6), rel=0.002)
    assert data[0]["lead_article"]["publisher"]["id"] not in {
        p["id"] for p in data[0]["other_outlets"]
    }


@pytest.mark.parametrize("age_hours", [0, -1, 6, 12, 24 * 1000, 6 * 1074.5])
def test_decay_future_clamp_and_extreme_old_dates(
    integration_app: Flask, age_hours: float, monkeypatch: pytest.MonkeyPatch
):
    from app.services import public_stories

    now = datetime.now(UTC).replace(microsecond=0)
    # Freeze the scoring clock, leaving Redis admission on its real server clock.
    monkeypatch.setattr(public_stories, "_reference_time", lambda value: now)
    _, _ = story(published=now - timedelta(hours=age_hours))
    response = integration_app.test_client().get("/api/v1/stories")
    assert response.status_code == 200, response.json
    expected = 2 ** (-max(0, age_hours) / 6)
    assert response.json["data"][0]["score"] == pytest.approx(expected, rel=1e-12)


def test_rank_snapshot_freezes_order_and_scores_while_hiding_members(integration_app: Flask):
    now = datetime.now(UTC).replace(microsecond=0)
    scenes = [story(published=now) for _ in range(5)]
    client = integration_app.test_client()
    first = client.get("/api/v1/stories?limit=1")
    assert first.status_code == 200, first.json
    assert first.json["data"][0]["id"] == scenes[-1][0].id  # Equal timestamp/count: ID DESC.
    scenes[-2][1][0].visibility = "held"
    db.session.commit()
    target, _ = scenes[0]
    extra = [create_article(story_cluster=target, published_at=now) for _ in range(4)]
    publish(*extra)
    token = first.json["meta"]["next_cursor"]
    seen = [first.json["data"][0]]
    while token:
        response = client.get("/api/v1/stories", query_string={"limit": 2, "cursor": token})
        assert response.status_code == 200, response.json
        seen.extend(response.json["data"])
        token = response.json["meta"]["next_cursor"]
    assert [row["id"] for row in seen] == [
        c.id for c, _ in reversed(scenes) if c.id != scenes[-2][0].id
    ]
    frozen = next(row for row in seen if row["id"] == target.id)
    assert frozen["publisher_count"] == 5 and frozen["score"] == pytest.approx(
        first.json["data"][0]["score"]
    )
    assert client.get("/api/v1/stories?limit=1").json["data"][0]["id"] == target.id
    redis_client.client.delete(snapshots.SNAPSHOT_KEY)
    assert (
        client.get(
            "/api/v1/stories", query_string={"cursor": first.json["meta"]["next_cursor"]}
        ).status_code
        == 400
    )


def test_story_filters_apply_to_same_public_member(integration_app: Flask):
    category, tag = create_category(slug="politics"), create_tag(slug="abuja")
    cluster, members = story(outlets=2)
    db.session.add(ArticleCategory(article_id=members[0].id, category_id=category.id))
    db.session.add(ArticleTag(article_id=members[1].id, tag_id=tag.id))
    db.session.commit()
    client = integration_app.test_client()
    assert client.get("/api/v1/stories?category=politics&tag=abuja").json["data"] == []
    db.session.add(ArticleTag(article_id=members[0].id, tag_id=tag.id))
    # Membership edits must register the same invalidation contract as ingestion.
    from app.core.cache import invalidate_after_commit

    invalidate_after_commit(["global"])
    db.session.commit()
    data = client.get("/api/v1/stories?category=politics&tag=abuja").json["data"]
    assert [row["id"] for row in data] == [cluster.id] and data[0]["publisher_count"] == 2
    assert client.get("/api/v1/stories?category=unknown").status_code == 404


def test_coverage_pages_locked_lead_fallback_and_story_cursor_binding(integration_app: Flask):
    cluster = create_story_cluster(is_locked=True)
    members = [create_article(story_cluster=cluster) for _ in range(125)]
    cluster.lead_article_id = members[-1].id
    publish(*members)
    client = integration_app.test_client()
    first = client.get(f"/api/v1/stories/{cluster.id}?limit=50")
    assert first.status_code == 200, first.json
    assert first.json["data"]["lead_article"]["id"] == members[-1].id
    token = first.json["meta"]["next_cursor"]
    seen = [a["id"] for a in first.json["data"]["articles"]]
    while token:
        response = client.get(
            f"/api/v1/stories/{cluster.id}", query_string={"limit": 37, "cursor": token}
        )
        assert response.status_code == 200, response.json
        seen.extend(a["id"] for a in response.json["data"]["articles"])
        token = response.json["meta"]["next_cursor"]
    assert len(seen) == len(set(seen)) == 125
    members[-1].visibility = "held"
    db.session.commit()
    fallback = client.get(f"/api/v1/stories/{cluster.id}").json["data"]
    assert fallback["lead_article"]["id"] != members[-1].id
    db.session.refresh(cluster)
    assert cluster.lead_article_id == members[-1].id
    other, _ = story()
    bad = client.get(
        f"/api/v1/stories/{other.id}", query_string={"cursor": first.json["meta"]["next_cursor"]}
    )
    assert bad.status_code == 400


def test_polling_count_uses_arrivals_and_surviving_visibility(integration_app: Flask):
    client = integration_app.test_client()
    initial = client.get("/api/v1/updates?since=initial")
    assert initial.status_code == 200 and initial.json["data"]["new_count"] == 0
    baseline = initial.json["data"]["version"]
    articles = [
        create_article(published_at=datetime.now(UTC) - timedelta(days=30)) for _ in range(5)
    ]
    publish(*articles)
    assert (
        client.get("/api/v1/updates", query_string={"since": baseline}).json["data"]["new_count"]
        == 5
    )
    articles[0].visibility = "hidden"
    articles[1].feed.is_active = False
    db.session.delete(articles[2])
    db.session.commit()
    redis_client.client.flushdb()
    result = client.get("/api/v1/updates", query_string={"since": baseline})
    assert result.json["data"]["new_count"] == 2 and result.headers["Cache-Control"] == "no-store"
    version = result.json["data"]["version"]
    articles[0].visibility = "visible"
    articles[1].feed.is_active = True
    register_public_arrivals([articles[0].id, articles[1].id])
    db.session.commit()
    assert (
        client.get("/api/v1/updates", query_string={"since": version}).json["data"]["new_count"]
        == 0
    )
    held = create_article(visibility="held")
    db.session.commit()
    acquire_assignment_lock()
    held.visibility = "visible"
    db.session.flush()
    register_public_arrivals([held.id])
    db.session.commit()
    assert (
        client.get("/api/v1/updates", query_string={"since": version}).json["data"]["new_count"]
        == 1
    )


def test_article_baseline_rollback_and_metadata_only_changes(integration_app: Flask):
    client = integration_app.test_client()
    first = create_article()
    publish(first)
    baseline = client.get("/api/v1/articles").json["meta"]["updates_version"]
    uncommitted = create_article()
    register_public_arrivals([uncommitted.id])
    db.session.rollback()
    first.title = "Edited metadata"
    db.session.commit()
    assert (
        client.get("/api/v1/updates", query_string={"since": baseline}).json["data"]["new_count"]
        == 0
    )
    later = create_article()
    publish(later)
    assert (
        client.get("/api/v1/updates", query_string={"since": baseline}).json["data"]["new_count"]
        == 1
    )


def test_reset_expiry_invalid_query_and_no_store_errors(integration_app: Flask):
    client = integration_app.test_client()
    baseline = client.get("/api/v1/updates?since=initial").json["data"]["version"]
    state = read_state()
    now = datetime.now(UTC)
    future = encode_update_version(
        state.generation,
        state.watermark + 1,
        expires_at=now + timedelta(hours=1),
        secret=integration_app.config["SECRET_KEY"],
    )
    expired = encode_update_version(
        state.generation,
        0,
        expires_at=now - timedelta(seconds=1),
        secret=integration_app.config["SECRET_KEY"],
    )
    response = client.get("/api/v1/updates", query_string={"since": future})
    assert response.status_code == 400 and response.json["code"] == "invalid_update_version"
    db.session.execute(update(PublicReadState).values(generation=uuid4()))
    db.session.commit()
    for value in (baseline, future, expired, "invalid", "x" * 4097):
        response = client.get("/api/v1/updates", query_string={"since": value})
        assert response.status_code == (422 if len(value) > 4096 else 400)
        assert response.headers["Cache-Control"] == "no-store"
        if response.status_code == 400:
            assert response.json["code"] == "invalid_update_version"
    assert client.get("/api/v1/updates").status_code == 422
    assert client.get("/api/v1/updates?since=initial&since=initial").status_code == 422


def test_polling_is_one_read_only_sql_statement(
    integration_app: Flask, monkeypatch: pytest.MonkeyPatch
):
    article = create_article()
    publish(article)
    client = integration_app.test_client()
    baseline = client.get("/api/v1/updates?since=initial").json["data"]["version"]
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().upper().startswith(("SELECT", "WITH"))
        statements.append(statement)

    def no_commit():
        pytest.fail("Polling committed")

    monkeypatch.setattr(db.session(), "commit", no_commit)
    event.listen(db.engine, "before_cursor_execute", record)
    try:
        response = client.get("/api/v1/updates", query_string={"since": baseline})
        assert response.status_code == 200 and len(statements) == 1
        statements.clear()
        assert client.get("/api/v1/updates?since=invalid").status_code == 400
        assert statements == []
    finally:
        event.remove(db.engine, "before_cursor_execute", record)


def test_missing_publication_date_rolls_back_allocated_arrival(integration_app: Flask):
    from sqlalchemy.exc import IntegrityError

    client = integration_app.test_client()
    baseline = client.get("/api/v1/updates?since=initial").json["data"]["version"]
    article = create_article()
    register_public_arrivals([article.id])
    article.published_at = None
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    assert read_state().watermark == 0
    assert (
        client.get("/api/v1/updates", query_string={"since": baseline}).json["data"]["new_count"]
        == 0
    )
    valid = create_article()
    publish(valid)
    assert valid.public_arrival_seq == 1
    assert (
        client.get("/api/v1/updates", query_string={"since": baseline}).json["data"]["new_count"]
        == 1
    )


def test_zero_public_story_and_redis_outage_boundaries(
    integration_app: Flask, monkeypatch: pytest.MonkeyPatch
):
    from redis.exceptions import ConnectionError as RedisConnectionError

    hidden = create_article(visibility="held")
    db.session.commit()
    client = integration_app.test_client()
    assert client.get("/api/v1/stories").json["data"] == []
    assert client.get(f"/api/v1/stories/{hidden.story_cluster_id}").status_code == 404
    visible, _ = story()

    def offline(*args, **kwargs):
        raise RedisConnectionError("offline")

    monkeypatch.setattr(redis_client.client, "eval", offline)
    response = client.get("/api/v1/stories")
    assert response.status_code == 503 and response.headers["Retry-After"] == "5"
    assert client.get(f"/api/v1/stories/{visible.id}").status_code == 200
    assert client.get("/api/v1/updates?since=initial").status_code == 200
