"""Real Redis/PostgreSQL representation freshness and HTTP conditional requests."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event, update

from app.core import response_cache, snapshots
from app.core.cache import bump_versions, invalidate_after_commit
from app.extensions import db, redis_client
from app.models.articles import Article
from app.models.tags import Tag
from app.services.arrivals import register_public_arrivals
from tests.factories import create_article, create_feed, create_publisher, create_tag
from tests.integration.test_save import _make_entry

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database):
    redis_client.client.flushdb()
    yield
    db.session.remove()
    redis_client.client.flushdb()


@pytest.fixture
def clock(monkeypatch):
    value = [float(int(datetime.now(UTC).timestamp()) // 5 * 5)]
    monkeypatch.setattr(response_cache, "now", lambda: value[0])
    return value


def request(client, path, *, method="get", **kwargs):
    # A real WSGI request owns a fresh session. The integration fixture deliberately
    # keeps an outer app context, so model that lifecycle explicitly here.
    db.session.remove()
    return getattr(client, method)(path, **kwargs)


def publish(*articles):
    db.session.flush()
    register_public_arrivals([a.id for a in articles])
    invalidate_after_commit(["global", *(f"story:{a.story_cluster_id}" for a in articles)])
    db.session.commit()


def test_all_resource_families_cache_public_projections(integration_app, clock):
    article = create_article()
    tag = create_tag(slug="abuja")
    article_id, story_id, publisher_slug = (
        article.id,
        article.story_cluster_id,
        article.publisher.slug,
    )
    publish(article)
    client = integration_app.test_client()
    for path in (
        "/articles",
        f"/articles/{article_id}",
        "/categories",
        "/tags",
        f"/tags/{tag.slug}",
        "/publishers",
        f"/publishers/{publisher_slug}",
        "/stories",
        f"/stories/{story_id}",
    ):
        first = request(client, "/api/v1" + path)
        assert first.status_code == 200, first.json
        assert first.headers["ETag"].startswith('W/"')
        second = request(client, "/api/v1" + path)
        assert second.json == first.json and second.headers["ETag"] == first.headers["ETag"]
        assert int(second.headers["Age"]) == 0
    keys = redis_client.client.keys(response_cache.NAMESPACE + "*")
    assert len(keys) == 9
    for key in keys:
        body = json.loads(redis_client.client.get(key))
        assert set(body["payload"]) == {"data", "meta"}
        assert "source_url" not in json.dumps(body)


@pytest.mark.parametrize("validator", ["weak", "strong", "multiple", "wildcard"])
def test_conditional_get_and_head_keep_cors_and_age(integration_app, clock, validator):
    create_tag(slug="abuja")
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/tags/abuja")
    etag = first.headers["ETag"]
    supplied = {"weak": etag, "strong": etag[2:], "multiple": '"other", ' + etag, "wildcard": "*"}[
        validator
    ]
    clock[0] += 59
    headers = {"If-None-Match": supplied, "Origin": "http://localhost:3000"}
    for method in ("get", "head"):
        response = request(client, "/api/v1/tags/abuja", method=method, headers=headers)
        assert response.status_code == 304 and response.data == b""
        assert "Content-Type" not in response.headers and "Content-Length" not in response.headers
        assert response.headers["ETag"] == etag and response.headers["Age"] == "59"
        assert response.headers["Cache-Control"] == "public, max-age=60, must-revalidate"
        assert response.headers["Expires"] == first.headers["Expires"]
        assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
        assert "Origin" in response.vary and response.headers["X-Request-ID"]
    head = request(client, "/api/v1/tags/abuja", method="head")
    assert head.status_code == 200 and head.data == b"" and head.headers["ETag"] == etag


def test_lost_invalidation_and_repeated_304_cannot_extend_old_data(integration_app, clock):
    response_cache_start = clock[0]
    tag = create_tag(slug="abuja")
    tag_id = tag.id
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/tags/abuja")
    headers = {"If-None-Match": first.headers["ETag"]}
    # Deliberately bypass the service/ORM invalidation producer to model a lost
    # publication after a real committed database change.
    with db.engine.begin() as connection:
        connection.execute(
            update(Tag.__table__).where(Tag.id == tag_id).values(name="Current name")
        )
    for seconds in (10, 30, 59):
        clock[0] = response_cache_start + seconds
        response = request(client, "/api/v1/tags/abuja", headers=headers)
        assert response.status_code == 304 and response.headers["Age"] == str(seconds)
    clock[0] = response_cache_start + 60
    fresh = request(client, "/api/v1/tags/abuja", headers=headers)
    assert fresh.status_code == 200 and fresh.json["data"]["name"] == "Current name"
    assert fresh.headers["ETag"] != first.headers["ETag"] and fresh.headers["Age"] == "0"


def test_cache_hit_version_race_does_not_return_the_discarded_payload(
    integration_app, clock, monkeypatch
):
    tag = create_tag(slug="abuja", name="Before commit")
    tag_id = tag.id
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/tags/abuja")
    original = response_cache.read_versions
    observations = 0

    def commit_rename():
        with integration_app.app_context():
            db.session.execute(update(Tag).where(Tag.id == tag_id).values(name="After commit"))
            invalidate_after_commit(["tags", "tag_dictionary"])
            db.session.commit()

    def observe(scopes):
        nonlocal observations
        observations += 1
        if observations == 2:
            # The hit has been validated, but its identity has not been rechecked.
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(commit_rename).result(timeout=30)
        return original(scopes)

    monkeypatch.setattr(response_cache, "read_versions", observe)
    fresh = request(client, "/api/v1/tags/abuja")
    assert fresh.status_code == 200 and fresh.json["data"]["name"] == "After commit"
    assert fresh.headers["ETag"] != first.headers["ETag"]
    assert request(client, "/api/v1/tags/abuja").json == fresh.json


def test_committed_save_changes_next_article_read_and_rollback_does_not(integration_app, clock):
    from app.services.articles import save_article

    feed = create_feed()
    feed_id = feed.id
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/articles")
    assert first.json["data"] == []
    from app.models.publishers import Feed

    feed = db.session.get(Feed, feed_id)
    db.session.commit()
    assert save_article(_make_entry("https://example.com/current-story"), feed).saved
    fresh = request(client, "/api/v1/articles", headers={"If-None-Match": first.headers["ETag"]})
    assert fresh.status_code == 200 and len(fresh.json["data"]) == 1
    article_id = fresh.json["data"][0]["id"]
    db.session.execute(update(Article).where(Article.id == article_id).values(visibility="held"))
    invalidate_after_commit(["global"])
    db.session.rollback()
    unchanged = request(
        client, "/api/v1/articles", headers={"If-None-Match": fresh.headers["ETag"]}
    )
    assert unchanged.status_code == 304


def test_metadata_commit_changes_embedded_data_but_unrelated_scope_keeps_validator(
    integration_app, clock
):
    article = create_article()
    publisher_id, article_id = article.publisher_id, article.id
    create_tag(slug="abuja")
    publish(article)
    client = integration_app.test_client()
    first = request(client, f"/api/v1/articles/{article_id}")
    tag = request(client, "/api/v1/tags/abuja")
    from app.models.publishers import Publisher

    db.session.execute(
        update(Publisher).where(Publisher.id == publisher_id).values(name="New outlet")
    )
    db.session.commit()
    changed = request(
        client, f"/api/v1/articles/{article_id}", headers={"If-None-Match": first.headers["ETag"]}
    )
    assert changed.status_code == 200 and changed.json["data"]["publisher"]["name"] == "New outlet"
    same = request(client, "/api/v1/tags/abuja", headers={"If-None-Match": tag.headers["ETag"]})
    assert same.status_code == 304


@pytest.mark.parametrize("isolation", ["READ COMMITTED", "REPEATABLE READ"])
def test_commit_during_http_cache_fill_uses_new_generation(
    integration_app, clock, monkeypatch, isolation
):
    from app.services import public_queries

    db.session.remove()
    db.engine.update_execution_options(isolation_level=isolation)
    tag = create_tag(slug="abuja")
    tag_id = tag.id
    db.session.commit()
    original = public_queries.get_public_tag
    observed = []

    def writer():
        with integration_app.app_context():
            db.session.execute(update(Tag).where(Tag.id == tag_id).values(name="Committed name"))
            db.session.commit()

    def racing_read(slug):
        value = original(slug)
        observed.append(value.name)
        if len(observed) == 1:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(writer).result(timeout=30)
        return value

    monkeypatch.setattr(public_queries, "get_public_tag", racing_read)
    client = integration_app.test_client()
    first = request(client, "/api/v1/tags/abuja")
    assert first.status_code == 200 and first.json["data"]["name"] == "Committed name"
    assert len(observed) == 2
    assert request(client, "/api/v1/tags/abuja").json == first.json
    assert len(observed) == 2


@pytest.mark.parametrize("failure", ["get", "set", "versions"])
def test_redis_failures_query_database_with_no_store(integration_app, clock, monkeypatch, failure):
    create_tag(slug="abuja")
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/tags/abuja")

    def offline(*args, **kwargs):
        raise RedisConnectionError("unavailable")

    if failure == "set":
        redis_client.client.delete(*redis_client.client.keys(response_cache.NAMESPACE + "*"))
    if failure == "versions":
        monkeypatch.setattr(response_cache, "read_versions", offline)
    else:
        monkeypatch.setattr(redis_client.client, failure, offline)
    result = request(client, "/api/v1/tags/abuja", headers={"If-None-Match": first.headers["ETag"]})
    assert result.status_code == 200 and result.json == first.json
    assert result.headers["Cache-Control"] == "no-store" and "ETag" not in result.headers


def test_corruption_eviction_partial_reset_and_full_reset_never_revive_entries(
    integration_app, clock
):
    create_tag(slug="abuja")
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/tags/abuja")
    key = redis_client.client.keys(response_cache.NAMESPACE + "*")[0]
    redis_client.client.set(key, "bad-json")
    assert request(client, "/api/v1/tags/abuja").json == first.json
    redis_client.client.delete(key)
    assert request(client, "/api/v1/tags/abuja").json == first.json
    redis_client.client.delete("v:tags")
    partial = request(
        client, "/api/v1/tags/abuja", headers={"If-None-Match": first.headers["ETag"]}
    )
    assert partial.status_code == 200 and partial.headers["ETag"] != first.headers["ETag"]
    redis_client.client.flushdb()
    reset = request(
        client, "/api/v1/tags/abuja", headers={"If-None-Match": partial.headers["ETag"]}
    )
    assert reset.status_code == 200 and reset.headers["ETag"] != partial.headers["ETag"]


def test_cached_snapshot_cannot_bypass_missing_state_or_expired_cursor(integration_app, clock):
    for _ in range(3):
        create_publisher()
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/publishers?limit=1")
    token = first.json["meta"]["next_cursor"]
    page = request(client, "/api/v1/publishers", query_string={"limit": 1, "cursor": token})
    assert page.status_code == 200
    redis_client.client.delete(snapshots.SNAPSHOT_KEY)
    lost = request(client, "/api/v1/publishers", query_string={"limit": 1, "cursor": token})
    assert lost.status_code == 400 and lost.headers["Cache-Control"] == "no-store"
    new = request(client, "/api/v1/publishers?limit=1")
    assert new.status_code == 200 and new.json["meta"]["next_cursor"] != token
    clock[0] += 65
    expired = request(
        client, "/api/v1/publishers", query_string={"cursor": new.json["meta"]["next_cursor"]}
    )
    assert expired.status_code == 400


def test_story_freshness_is_capped_at_epoch_boundary(integration_app, clock):
    article = create_article(published_at=datetime.now(UTC) - timedelta(hours=2))
    story_id = article.story_cluster_id
    publish(article)
    client = integration_app.test_client()
    first = request(client, f"/api/v1/stories/{story_id}")
    assert first.headers["Cache-Control"] == "public, max-age=5, must-revalidate"
    clock[0] += 4
    same = request(
        client, f"/api/v1/stories/{story_id}", headers={"If-None-Match": first.headers["ETag"]}
    )
    assert same.status_code == 304 and same.headers["Age"] == "4"
    clock[0] += 1
    changed = request(
        client, f"/api/v1/stories/{story_id}", headers={"If-None-Match": first.headers["ETag"]}
    )
    assert changed.status_code == 200 and changed.headers["ETag"] != first.headers["ETag"]


def test_updates_errors_and_health_are_never_shared(integration_app, clock, healthy_dependencies):
    create_tag(slug="abuja")
    db.session.commit()
    client = integration_app.test_client()
    request(client, "/api/v1/tags/abuja")
    for path in (
        "/updates?since=initial",
        "/updates?since=invalid",
        "/tags/missing",
        "/tags?limit=0",
        "/health",
        "/health/ready",
    ):
        response = request(client, "/api/v1" + path, headers={"If-None-Match": "*"})
        assert response.status_code != 304 and response.headers["Cache-Control"] == "no-store"
        assert "ETag" not in response.headers


def test_warm_metadata_reads_do_not_query_or_commit(integration_app, clock, monkeypatch):
    from sqlalchemy.orm import Session

    create_tag(slug="abuja")
    db.session.commit()
    client = integration_app.test_client()
    first = request(client, "/api/v1/tags/abuja")

    def no_sql(*args, **kwargs):
        pytest.fail("A warm metadata read reached SQL")

    event.listen(db.engine, "before_cursor_execute", no_sql)
    event.listen(Session, "before_commit", no_sql)
    try:
        assert request(client, "/api/v1/tags/abuja").json == first.json
    finally:
        event.remove(db.engine, "before_cursor_execute", no_sql)
        event.remove(Session, "before_commit", no_sql)


def test_active_writer_session_cannot_publish_uncommitted_projection(integration_app, clock):
    tag = create_tag(slug="abuja")
    tag_id = tag.id
    db.session.commit()
    client = integration_app.test_client(isolate_app_context=False)
    original = request(client, "/api/v1/tags/abuja")
    tag = db.session.get(Tag, tag_id)
    tag.name = "Uncommitted name"
    db.session.flush()
    local = client.get("/api/v1/tags/abuja")
    assert local.json["data"]["name"] == "Uncommitted name"
    assert local.headers["Cache-Control"] == "no-store" and "ETag" not in local.headers
    db.session.rollback()
    same = request(
        client, "/api/v1/tags/abuja", headers={"If-None-Match": original.headers["ETag"]}
    )
    assert same.status_code == 304


def test_cached_article_cursor_rechecks_database_generation(integration_app, clock):
    from uuid import uuid4

    from app.models.public_reads import PublicReadState

    publish(create_article(), create_article())
    client = integration_app.test_client()
    first = request(client, "/api/v1/articles?limit=1")
    query = {"limit": 1, "cursor": first.json["meta"]["next_cursor"]}
    second = request(client, "/api/v1/articles", query_string=query)
    assert second.status_code == 200
    db.session.execute(update(PublicReadState).values(generation=uuid4()))
    db.session.commit()
    invalid = request(
        client,
        "/api/v1/articles",
        query_string=query,
        headers={"If-None-Match": second.headers["ETag"]},
    )
    assert invalid.status_code == 400 and invalid.json["code"] == "invalid_cursor"


def test_sustained_version_churn_returns_no_store(integration_app, clock, monkeypatch):
    create_tag(slug="abuja")
    db.session.commit()
    real_versions = response_cache.read_versions

    def churning(scopes):
        value = real_versions(scopes)
        bump_versions(scopes)
        return value

    monkeypatch.setattr(response_cache, "read_versions", churning)
    response = request(integration_app.test_client(), "/api/v1/tags/abuja")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert "ETag" not in response.headers
