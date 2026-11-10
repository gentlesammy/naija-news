"""Article traversals and metadata discovery over disposable PostgreSQL/Redis."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core import snapshots
from app.extensions import db, redis_client
from app.models.articles import ArticleCategory, ArticleTag
from app.schemas.articles import ArticleListSchema
from app.services.arrivals import register_public_arrivals
from tests.factories import (
    create_article,
    create_category,
    create_feed,
    create_publisher,
    create_tag,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def clean_snapshots(integration_app: Flask, clean_database: None):
    redis_client.client.flushdb()
    yield
    db.session.rollback()
    redis_client.client.flushdb()


def publish(*articles):
    db.session.flush()
    register_public_arrivals([a.id for a in articles])
    db.session.commit()


def test_all_public_routes_and_nested_fields(integration_app: Flask) -> None:
    category = create_category(slug="politics")
    tag = create_tag(slug="abuja", kind="place")
    publisher = create_publisher(slug="outlet")
    article = create_article(publisher=publisher)
    db.session.add(ArticleCategory(article_id=article.id, category_id=category.id))
    db.session.add(ArticleTag(article_id=article.id, tag_id=tag.id))
    publish(article)
    client = integration_app.test_client()
    for path in (
        "/articles",
        f"/articles/{article.id}",
        "/categories",
        "/tags",
        "/tags/abuja",
        "/publishers",
        "/publishers/outlet",
    ):
        response = client.get("/api/v1" + path)
        assert response.status_code == 200, response.json
        assert set(response.json) == {"data", "meta"}
    response = client.get(
        "/api/v1/articles",
        query_string={
            "category": "politics",
            "tag": "abuja",
            "publisher": "outlet",
            "since": article.published_at.isoformat(),
        },
    )
    ArticleListSchema().load(response.json)
    data = response.json["data"][0]
    assert data["id"] == article.id and data["image"] is None
    assert set(data["publisher"]) == {"id", "slug", "name", "website_url"}
    baseline, signature = response.json["meta"]["updates_version"].split(".")
    expected = hmac.new(
        integration_app.config["SECRET_KEY"].encode(),
        b"naijanews.updates.v1." + baseline.encode(),
        hashlib.sha256,
    ).hexdigest()
    assert signature == expected
    body = json.loads(base64.urlsafe_b64decode(baseline + "=" * (-len(baseline) % 4)))
    assert body["sequence"] == 1 and body["v"] == 1


def test_500_article_traversal_excludes_concurrent_and_backdated_arrivals(
    integration_app: Flask,
) -> None:
    publisher = create_publisher()
    feed = create_feed(publisher=publisher)
    now = datetime.now(UTC)
    original = [
        create_article(publisher=publisher, feed=feed, published_at=now - timedelta(minutes=i // 3))
        for i in range(500)
    ]
    expected = [a.id for a in sorted(original, key=lambda a: (a.published_at, a.id), reverse=True)]
    publish(*original)
    client = integration_app.test_client()
    response = client.get("/api/v1/articles?limit=37")
    assert response.status_code == 200, response.json
    seen = [a["id"] for a in response.json["data"]]
    baseline = response.json["meta"]["updates_version"]
    additions = [
        create_article(publisher=publisher, feed=feed, published_at=stamp)
        for stamp in (now + timedelta(seconds=1), now - timedelta(days=2))
    ]
    publish(*additions)
    while response.json["meta"]["has_more"]:
        response = client.get(
            "/api/v1/articles",
            query_string={"cursor": response.json["meta"]["next_cursor"], "limit": 23},
        )
        assert response.status_code == 200, response.json
        seen.extend(a["id"] for a in response.json["data"])
        if len(seen) > 500:
            pytest.fail("Traversal repeated or included new arrivals")
    assert seen == expected and len(set(seen)) == 500
    assert response.json["meta"]["next_cursor"] is None
    assert baseline  # Every article page supplies a matching signed polling baseline.
    assert client.get("/api/v1/articles?limit=1").json["data"][0]["id"] == additions[0].id


@pytest.mark.parametrize("path", ["/articles", "/categories", "/tags", "/publishers"])
def test_validation_and_missing_filters(integration_app: Flask, path: str) -> None:
    client = integration_app.test_client()
    for query in ("limit=0", "limit=1000", "limit=20&limit=20", "unknown=x"):
        assert client.get("/api/v1" + path + "?" + query).status_code == 422
    response = client.get("/api/v1" + path + "?cursor=invalid")
    assert response.status_code == 400 and response.json["code"] == "invalid_cursor"
    if path == "/articles":
        assert client.get("/api/v1/articles?category=missing").status_code == 404
        assert client.get("/api/v1/articles/0").status_code == 422
        assert client.get("/api/v1/articles/not-a-number").status_code == 422


def test_reference_snapshot_survives_renames_and_skips_inactive_rows(
    integration_app: Flask,
) -> None:
    tags = [create_tag(slug=f"tag-{i}", name=f"Name {i}") for i in range(6)]
    db.session.commit()
    client = integration_app.test_client()
    first = client.get("/api/v1/tags?limit=2")
    assert first.status_code == 200, first.json
    seen = [t["id"] for t in first.json["data"]]
    tags[2].is_active = False
    tags[3].name = "AAAA moved before the boundary"
    db.session.commit()
    second = client.get(
        "/api/v1/tags", query_string={"limit": 2, "cursor": first.json["meta"]["next_cursor"]}
    )
    assert second.status_code == 200, second.json
    seen.extend(t["id"] for t in second.json["data"])
    last = client.get(
        "/api/v1/tags", query_string={"limit": 2, "cursor": second.json["meta"]["next_cursor"]}
    )
    assert last.status_code == 200 and not last.json["meta"]["has_more"]
    seen.extend(t["id"] for t in last.json["data"])
    assert seen == [t.id for t in tags if t.id != tags[2].id]
    # A fresh first page uses the newly committed metadata dependency version.
    assert client.get("/api/v1/tags?limit=1").json["data"][0]["id"] == tags[3].id


def test_tag_search_is_literal_and_inactive_details_are_404(integration_app: Flask) -> None:
    literal = create_tag(slug="literal", name="100%_news", kind="topic")
    create_tag(slug="other", name="100 ordinary news", kind="person")
    create_tag(slug="inactive", is_active=False)
    create_publisher(slug="inactive", is_active=False)
    db.session.commit()
    client = integration_app.test_client()
    response = client.get("/api/v1/tags", query_string={"q": "%_", "kind": "topic"})
    assert response.status_code == 200, response.json
    assert [t["id"] for t in response.json["data"]] == [literal.id]
    for path in ("/tags/inactive", "/publishers/inactive", "/tags/missing"):
        assert client.get("/api/v1" + path).status_code == 404
    assert client.get("/api/v1/tags?kind=invalid").status_code == 422


def test_missing_snapshot_and_redis_outage_behavior(
    integration_app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(3):
        create_publisher()
    db.session.commit()
    client = integration_app.test_client()
    first = client.get("/api/v1/publishers?limit=1")
    assert first.status_code == 200, first.json
    token = first.json["meta"]["next_cursor"]
    redis_client.client.delete(snapshots.SNAPSHOT_KEY)
    assert client.get("/api/v1/publishers", query_string={"cursor": token}).status_code == 400

    def unavailable(*args, **kwargs):
        raise RedisConnectionError("offline")

    monkeypatch.setattr(redis_client.client, "eval", unavailable)
    response = client.get("/api/v1/publishers")
    assert response.status_code == 503 and response.headers["Retry-After"] == "5"
    assert client.get("/api/v1/articles").status_code == 200


def test_snapshot_capacity_reuse_and_expiry(integration_app: Flask) -> None:
    now = datetime.now(UTC)
    first = snapshots.store_snapshot("same", "binding", [(1,)], now=now)
    assert snapshots.store_snapshot("same", "binding", [(2,)], now=now).id == first.id
    for i in range(127):
        snapshots.store_snapshot(f"reuse-{i}", "binding", [(i + 2,)], now=now)
    with pytest.raises(snapshots.SnapshotUnavailable):
        snapshots.store_snapshot("overflow", "binding", [(999,)], now=now)
    from app.errors import InvalidCursor

    with pytest.raises(InvalidCursor):
        snapshots.load_snapshot(first.id, "binding", now=now + timedelta(seconds=61))


def test_article_cursor_scope_and_utc_equivalence(
    integration_app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import public_articles

    category = create_category(slug="politics")
    now = datetime.now(UTC).replace(microsecond=0)
    articles = [create_article(published_at=now) for _ in range(2)]
    db.session.add_all(ArticleCategory(article_id=a.id, category_id=category.id) for a in articles)
    publish(*articles)
    client = integration_app.test_client()
    first = client.get(
        "/api/v1/articles",
        query_string={"category": "politics", "since": now.isoformat(), "limit": 1},
    )
    token = first.json["meta"]["next_cursor"]
    from datetime import timezone

    second = client.get(
        "/api/v1/articles",
        query_string={
            "category": "politics",
            "since": now.astimezone(timezone(timedelta(hours=1))).isoformat(),
            "limit": 2,
            "cursor": token,
        },
    )
    assert second.status_code == 200 and len(second.json["data"]) == 1

    def no_sql():
        pytest.fail("Invalid cursor reached the database state lookup")

    monkeypatch.setattr(public_articles, "read_state", no_sql)
    response = client.get("/api/v1/articles", query_string={"category": "missing", "cursor": token})
    assert response.status_code == 400 and response.json["code"] == "invalid_cursor"


def test_hidden_articles_and_inactive_nested_tags_never_leak(integration_app: Flask) -> None:
    visible = create_article()
    held = create_article(visibility="held")
    tag = create_tag(is_active=False)
    db.session.add(ArticleTag(article_id=visible.id, tag_id=tag.id))
    publish(visible, held)
    client = integration_app.test_client()
    result = client.get("/api/v1/articles").json
    assert [a["id"] for a in result["data"]] == [visible.id]
    assert result["data"][0]["tags"] == []
    response = client.get(f"/api/v1/articles/{held.id}")
    assert response.status_code == 404 and response.mimetype == "application/problem+json"


def test_future_and_wrong_generation_article_cursors(integration_app: Flask) -> None:
    from app.core.pagination import Cursor, encode_cursor
    from app.services.arrivals import read_state

    article = create_article()
    publish(article)
    state = read_state()
    now = datetime.now(UTC)
    for generation, watermark in (
        (state.generation, state.watermark + 1),
        ("0" * 32, state.watermark),
    ):
        token = encode_cursor(
            Cursor(
                (now.isoformat(), article.id),
                now + timedelta(minutes=1),
                watermark=watermark,
                generation=generation,
            ),
            endpoint="v1.articles.list",
            sort="published_desc",
            filters={},
            secret=integration_app.config["SECRET_KEY"],
            now=now,
            version=2,
        )
        response = integration_app.test_client().get(
            "/api/v1/articles", query_string={"cursor": token}
        )
        assert response.status_code == 400 and response.json["code"] == "invalid_cursor"
