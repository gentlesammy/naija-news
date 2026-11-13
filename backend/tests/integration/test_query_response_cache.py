"""Real query cache identities, race recovery, immutable freshness and Redis budgets."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import update

from app import create_app
from app.core import query_cache, response_cache, snapshots
from app.core.cache import bump_versions, invalidate_after_commit
from app.errors import ServiceUnavailable
from app.extensions import db, redis_client
from app.models.articles import Article, ArticleCategory, ArticleTag
from app.models.categories import Category
from app.models.public_reads import PublicReadState
from app.models.publishers import Feed, Publisher
from app.models.tags import Tag
from app.services import publisher_search, search_navigation
from app.services.publishers import list_public_publishers
from app.services.search import list_search
from tests.contracts import validate_response
from tests.factories import create_article, create_category, create_publisher, create_tag
from tests.integration.conftest import IsolatedHTTPClient

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database):
    redis_client.client.flushdb()
    yield
    db.session.remove()
    redis_client.client.flushdb()


@pytest.fixture
def clock(monkeypatch):
    ticks = [float(int(datetime.now(UTC).timestamp()) // 5 * 5)]
    monkeypatch.setattr(response_cache, "now", lambda: ticks[0])
    return ticks


@pytest.fixture
def data(clock):
    category = create_category(slug="politics")
    create_category(slug="empty")
    tag = create_tag(slug="topic")
    a = create_article(title="Tinubu Original", published_at=datetime.now(UTC))
    a.publisher.name = "Outlet Alpha"
    b = create_article(
        title="Tinubu Second",
        publisher=a.publisher,
        feed=a.feed,
        story_cluster=a.story_cluster,
        published_at=a.published_at,
    )
    other = create_publisher(name="Outlet Beta")
    other.name = "Outlet Beta"
    db.session.add(ArticleCategory(article_id=a.id, category_id=category.id))
    db.session.add(ArticleTag(article_id=a.id, tag_id=tag.id))
    values = dict(
        article=a.id,
        second=b.id,
        publisher=a.publisher_id,
        feed=a.feed_id,
        slug=a.publisher.slug,
        category=category.id,
        tag=tag.id,
        other=other.id,
    )
    invalidate_after_commit(["global"])
    db.session.commit()
    db.session.remove()
    return values


def path(kind):
    return "/api/v1/search?q=Tinubu" if kind == "search" else "/api/v1/publishers?q=Outlet"


def template(kind):
    return "/api/v1/search" if kind == "search" else "/api/v1/publishers"


def mutate(kind, data, *, publish=True):
    with db.engine.begin() as conn:
        if kind == "search":
            conn.execute(
                update(Article).where(Article.id == data["article"]).values(title="Tinubu Updated")
            )
        else:
            conn.execute(
                update(Publisher)
                .where(Publisher.id == data["publisher"])
                .values(name="Outlet Updated")
            )
    if publish:
        bump_versions(["global" if kind == "search" else "publishers"])


def updated(response, kind):
    field = "title" if kind == "search" else "name"
    return any("Updated" in value[field] for value in response.json["data"])


@pytest.mark.parametrize("kind", ["search", "publisher"])
@pytest.mark.parametrize("validator", ["weak", "strong", "multiple", "wildcard"])
def test_hits_head_and_304_preserve_original_age(
    integration_app, clock, data, monkeypatch, kind, validator
):
    client = integration_app.test_client()
    first = client.get(path(kind))
    assert first.status_code == 200 and first.headers["Age"] == "0"
    tag = first.headers["ETag"]
    supplied = {"weak": tag, "strong": tag[2:], "multiple": '"other", ' + tag, "wildcard": "*"}[
        validator
    ]
    module = search_navigation if kind == "search" else publisher_search

    def forbidden(*args, **kwargs):
        pytest.fail("A cache hit reprojected individual query members")

    monkeypatch.setattr(module, "_materialize", forbidden)
    for age in (1, 2):
        clock[0] += 1
        for method in ("get", "head"):
            response = getattr(client, method)(
                path(kind), headers={"If-None-Match": supplied, "Origin": "http://localhost:3000"}
            )
            assert response.status_code == 304 and response.data == b""
            assert response.headers["ETag"] == tag and response.headers["Age"] == str(age)
            assert response.headers["Expires"] == first.headers["Expires"]
            assert response.headers["Cache-Control"] == first.headers["Cache-Control"]
            assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
            validate_response(response, template(kind))
    head = client.head(path(kind))
    assert head.status_code == 200 and head.data == b""
    assert head.headers["Content-Length"] == str(len(first.data))


def test_query_filter_limit_and_discovery_isolation(integration_app, clock, data):
    client = integration_app.test_client()
    base = client.get(path("search"))
    equivalent = client.get("/api/v1/search?q=Tínubu")
    assert equivalent.json == base.json and equivalent.headers["ETag"] == base.headers["ETag"]
    variants = ["&category=politics", "&category=empty", "&publisher=" + data["slug"], "&limit=1"]
    tags = {base.headers["ETag"]}
    for variant in variants:
        response = client.get(path("search") + variant)
        assert response.status_code == 200
        assert response.headers["ETag"] not in tags
        tags.add(response.headers["ETag"])
    assert client.get(path("search") + "&category=empty").json["data"] == []
    discovery = client.get("/api/v1/publishers")
    query = client.get(path("publisher"), headers={"If-None-Match": discovery.headers["ETag"]})
    assert query.status_code == 200 and query.headers["ETag"] != discovery.headers["ETag"]
    assert redis_client.client.keys(response_cache.NAMESPACE + "*")
    assert redis_client.client.hlen(query_cache.KEY) >= 12


@pytest.mark.parametrize("kind", ["search", "publisher"])
@pytest.mark.parametrize("operation", ["get", "put"])
def test_identity_races_restart_the_owning_read(
    integration_app, clock, data, monkeypatch, kind, operation
):
    client = integration_app.test_client()
    if operation == "get":
        assert client.get(path(kind)).status_code == 200
    real = query_cache._call
    changes = []

    def race(op, *args, **kwargs):
        result = real(op, *args, **kwargs)
        if op == operation and not changes:
            mutate(kind, data)
            changes.append(True)
        return result

    monkeypatch.setattr(query_cache, "_call", race)
    response = client.get(path(kind))
    assert response.status_code == 200 and updated(response, kind)
    assert (
        client.get(path(kind), headers={"If-None-Match": response.headers["ETag"]}).status_code
        == 304
    )


@pytest.mark.parametrize("kind", ["search", "publisher"])
def test_generation_reset_during_hit_is_checked_in_fresh_transaction(
    integration_app, clock, data, monkeypatch, kind
):
    client = integration_app.test_client()
    first = client.get(path(kind))
    real = query_cache._call
    changed = []

    def race(op, *args, **kwargs):
        result = real(op, *args, **kwargs)
        if op == "get" and not changed:
            mutate(kind, data, publish=False)
            with db.engine.begin() as conn:
                conn.execute(update(PublicReadState).values(generation=uuid4()))
            changed.append(True)
        return result

    monkeypatch.setattr(query_cache, "_call", race)
    response = client.get(path(kind), headers={"If-None-Match": first.headers["ETag"]})
    assert response.status_code == 200 and updated(response, kind)


@pytest.mark.parametrize("kind", ["search", "publisher"])
@pytest.mark.parametrize("failure", ["expired", "evicted", "generation", "query"])
def test_continuation_validation_precedes_cached_304(
    integration_app, clock, data, monkeypatch, kind, failure
):
    client = integration_app.test_client()
    first = client.get(path(kind) + "&limit=1")
    token = first.json["meta"]["next_cursor"]
    url = path(kind) + "&cursor=" + token
    warm = client.get(url)
    assert warm.status_code == 200
    if failure == "expired":
        module = search_navigation if kind == "search" else publisher_search
        future = datetime.now(UTC) + timedelta(seconds=61)
        monkeypatch.setattr(module, "_now", lambda: future)
    elif failure == "evicted":
        redis_client.client.delete(snapshots.SNAPSHOT_KEY)
    elif failure == "generation":
        with db.engine.begin() as conn:
            conn.execute(update(PublicReadState).values(generation=uuid4()))
    else:
        url = url.replace("Tinubu", "Other").replace("Outlet", "Other")
    response = client.get(url, headers={"If-None-Match": warm.headers["ETag"]})
    assert response.status_code == 400 and response.json["code"] == "invalid_cursor"
    assert response.headers["Cache-Control"] == "no-store" and "ETag" not in response.headers
    validate_response(response, template(kind))


@pytest.mark.parametrize("kind", ["search", "publisher"])
@pytest.mark.parametrize("continuation", [False, True])
def test_snapshot_loss_during_hit_cannot_serve_discarded_page(
    integration_app, clock, data, monkeypatch, kind, continuation
):
    client = integration_app.test_client()
    url = path(kind) + "&limit=1"
    first = client.get(url)
    if continuation:
        url = path(kind) + "&cursor=" + first.json["meta"]["next_cursor"]
        first = client.get(url)
    real = query_cache._call
    lost = []

    def evict(op, *args, **kwargs):
        result = real(op, *args, **kwargs)
        if op == "get" and not lost:
            redis_client.client.delete(snapshots.SNAPSHOT_KEY)
            lost.append(True)
        return result

    monkeypatch.setattr(query_cache, "_call", evict)
    response = client.get(url, headers={"If-None-Match": first.headers["ETag"]})
    assert response.status_code == (400 if continuation else 200)


@pytest.mark.parametrize("kind", ["search", "publisher"])
@pytest.mark.parametrize("operation", ["get", "put"])
def test_response_store_outage_uses_nostore_without_304(
    integration_app, clock, data, monkeypatch, kind, operation
):
    client = integration_app.test_client()
    first = client.get(path(kind))
    if operation == "put":
        redis_client.client.delete(query_cache.KEY)
    real = query_cache._call

    def offline(op, *args, **kwargs):
        if op == operation:
            raise RedisConnectionError("synthetic response store outage")
        return real(op, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(query_cache, "_call", offline)
        for _ in range(2):
            response = client.get(path(kind), headers={"If-None-Match": first.headers["ETag"]})
            assert response.status_code == 200 and response.json == first.json
            assert response.headers["Cache-Control"] == "no-store"
            assert "ETag" not in response.headers and "Age" not in response.headers
    assert "ETag" in client.get(path(kind)).headers


@pytest.mark.parametrize("kind", ["search", "publisher"])
def test_lost_invalidation_has_finite_original_deadline(integration_app, clock, data, kind):
    client = integration_app.test_client()
    first = client.get(path(kind))
    mutate(kind, data, publish=False)
    clock[0] += 1
    old = client.get(path(kind), headers={"If-None-Match": first.headers["ETag"]})
    assert old.status_code == 304 and old.headers["Age"] == "1"
    assert old.headers["Expires"] == first.headers["Expires"]
    clock[0] += 5 if kind == "search" else 60
    fresh = client.get(path(kind), headers={"If-None-Match": first.headers["ETag"]})
    assert fresh.status_code == 200 and updated(fresh, kind)


@pytest.mark.parametrize("kind", ["search", "publisher"])
def test_commit_and_rollback_publish_only_after_commit(integration_app, clock, data, kind):
    client = integration_app.test_client()
    first = client.get(path(kind))
    model, item_id = (
        (Article, data["article"]) if kind == "search" else (Publisher, data["publisher"])
    )
    changes = {"title": "Tinubu Updated"} if kind == "search" else {"name": "Outlet Updated"}
    for commit in (False, True):
        db.session.execute(update(model).where(model.id == item_id).values(**changes))
        invalidate_after_commit(["global" if kind == "search" else "publishers"])
        assert (
            client.get(path(kind), headers={"If-None-Match": first.headers["ETag"]}).status_code
            == 304
        )
        db.session.commit() if commit else db.session.rollback()
    response = client.get(path(kind))
    assert updated(response, kind) and response.headers["ETag"] != first.headers["ETag"]


@pytest.mark.parametrize(
    "dependency", ["article", "visibility", "feed", "publisher", "category", "tag"]
)
def test_search_dependencies_invalidate_after_committed_writes(
    integration_app, clock, data, dependency
):
    client = integration_app.test_client()
    first = client.get(path("search"))
    if dependency in {"article", "visibility"}:
        values = (
            {"title": "Tinubu Updated"} if dependency == "article" else {"visibility": "hidden"}
        )
        db.session.execute(update(Article).where(Article.id == data["article"]).values(**values))
        invalidate_after_commit(["global"])
    elif dependency == "feed":
        db.session.execute(update(Feed).where(Feed.id == data["feed"]).values(is_active=False))
        invalidate_after_commit(["global"])
    else:
        model = {"publisher": Publisher, "category": Category, "tag": Tag}[dependency]
        db.session.execute(update(model).where(model.id == data[dependency]).values(name="Updated"))
    db.session.commit()
    response = client.get(path("search"), headers={"If-None-Match": first.headers["ETag"]})
    assert response.status_code == 200 and response.headers["ETag"] != first.headers["ETag"]


def test_unrelated_article_writes_do_not_invalidate_publisher_query(integration_app, clock, data):
    client = integration_app.test_client()
    first = client.get(path("publisher"))
    mutate("search", data)
    assert (
        client.get(path("publisher"), headers={"If-None-Match": first.headers["ETag"]}).status_code
        == 304
    )


@pytest.mark.parametrize("kind", ["search", "publisher"])
def test_caller_writes_are_rejected_before_cache_reuse(integration_app, clock, data, kind):
    assert integration_app.test_client().get(path(kind)).status_code == 200
    pending = Publisher(name="Private", slug="pending", website_url="https://example.com")
    db.session.add(pending)
    with pytest.raises(ServiceUnavailable):
        list_search(q="Tinubu") if kind == "search" else list_public_publishers(q="Outlet")
    assert pending in db.session.new and pending.id is None


@pytest.mark.parametrize("failure", ["count", "entry"])
def test_admission_refusal_is_nostore_and_preserves_other_caches(
    integration_app, clock, data, monkeypatch, failure
):
    client = integration_app.test_client()
    metadata = client.get("/api/v1/tags/topic")
    old_keys = redis_client.client.keys(response_cache.NAMESPACE + "*")
    if failure == "count":
        monkeypatch.setattr(query_cache, "MAX_ENTRIES", 1)
        assert query_cache._call("put", "other", "occupied", clock[0] + 60)
    else:
        monkeypatch.setattr(query_cache, "MAX_ENTRY_BYTES", 100)
    response = client.get(path("search"))
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert "ETag" not in response.headers
    assert redis_client.client.keys(response_cache.NAMESPACE + "*") == old_keys
    assert client.get("/api/v1/tags/topic").headers["ETag"] == metadata.headers["ETag"]


def test_atomic_store_memory_bounds_expiry_and_duplicate_winner(clock):
    measurements = {}
    for mode, count, size in (("entries", 128, 32), ("bytes", 16, 1024 * 1024)):
        redis_client.client.delete(query_cache.KEY)
        payload = "x" * size
        for i in range(count):
            assert query_cache._call("put", str(i), payload, clock[0] + 2) == payload
        assert not query_cache._call("put", "overflow", "extra", clock[0] + 2)
        assert redis_client.client.hlen(query_cache.KEY) == count * 2
        # Default sampling can overestimate a hash of mixed tiny expiry fields
        # and MiB payloads. Exhaustively measure these at most 256 fields.
        measured = redis_client.client.memory_usage(query_cache.KEY, samples=0)
        measurements[mode] = dict(entries=count, payload_bytes=count * size, redis_bytes=measured)
        assert measured < 2 * query_cache.MAX_TOTAL_BYTES
        # Same key and a later requested expiry cannot replace or refresh the winner.
        assert query_cache._call("put", "0", "replacement", clock[0] + 60) == payload
        assert float(redis_client.client.hget(query_cache.KEY, "m:0")) == clock[0] + 2
        clock[0] += 3
        assert query_cache._call("put", "new", "fresh", clock[0] + 60) == "fresh"
        assert redis_client.client.hlen(query_cache.KEY) == 2
    redis_client.client.delete(query_cache.KEY)
    assert not query_cache._call("put", "oversize", "x" * (1024 * 1024 + 1), clock[0] + 60)
    assert not redis_client.client.exists(query_cache.KEY)
    Path("test-results/phase570-memory.json").write_text(json.dumps(measurements, indent=2) + "\n")


@pytest.mark.parametrize("kind", ["search", "publisher"])
def test_cache_and_304_cannot_bypass_quota_or_limiter_outage(
    integration_app, clock, data, monkeypatch, kind
):
    apps = [
        create_app("testing", {"RATELIMIT_ENABLED": True, "SEARCH_RATE_LIMIT_PER_MINUTE": 3})
        for _ in range(2)
    ]
    for app in apps:
        app.test_client_class = IsolatedHTTPClient
    a, b = [app.test_client() for app in apps]
    first = a.get(path(kind))
    assert b.get(path(kind), headers={"If-None-Match": first.headers["ETag"]}).status_code == 304
    assert a.head(path(kind)).status_code == 200
    response = b.get(path(kind))
    assert response.status_code == 429 and response.headers["Retry-After"].isdigit()

    def offline(*args, **kwargs):
        raise RedisConnectionError("synthetic limiter outage")

    monkeypatch.setattr(
        apps[0].extensions["public_limiter"].storage.get_connection(), "evalsha", offline
    )
    failure = a.get(path(kind), headers={"If-None-Match": first.headers["ETag"]})
    assert failure.status_code == 503 and failure.headers["Retry-After"] == "5"
    assert failure.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("corrupt", ["checksum", "projection", "cursor"])
def test_corrupt_cached_page_is_replaced_by_valid_materialization(
    integration_app, clock, data, corrupt
):
    client = integration_app.test_client()
    url = path("search") + "&limit=1"
    first = client.get(url)
    field, encoded = next(
        (k, v)
        for k, v in redis_client.client.hgetall(query_cache.KEY).items()
        if k.startswith("d:")
    )
    body = json.loads(encoded)
    if corrupt == "checksum":
        body["checksum"] = "wrong"
    else:
        if corrupt == "projection":
            body["payload"]["data"][0]["id"] = "wrong-type"
        else:
            body["payload"]["meta"]["next_cursor"] = "invalid"
        import hashlib

        body.pop("checksum")
        body["checksum"] = hashlib.sha256(response_cache.canonical(body).encode()).hexdigest()
    redis_client.client.hset(query_cache.KEY, field, json.dumps(body))
    response = client.get(url)
    assert response.status_code == 200 and response.json == first.json
    validate_response(response, template("search"))
