"""Ranked search traversal across independent commits, bounded Redis and expiry."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, update

from app.core.snapshots import SNAPSHOT_KEY
from app.errors import InvalidCursor, ServiceUnavailable
from app.extensions import db, redis_client
from app.models.articles import Article, ArticleCategory
from app.models.categories import Category
from app.models.public_reads import PublicReadState
from app.models.publishers import Feed, Publisher
from app.services.search_navigation import list_search_page as list_search
from tests.factories import (
    create_article,
    create_category,
    create_feed,
    create_publisher,
    create_story_cluster,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database):
    redis_client.client.flushdb()
    yield
    db.session.remove()
    redis_client.client.flushdb()


def _commit():
    db.session.commit()
    db.session.remove()


def _articles(count):
    pub = create_publisher(slug="outlet")
    feed = create_feed(publisher=pub)
    story = create_story_cluster()
    cat = create_category(slug="politics")
    stamp = datetime.now(UTC) - timedelta(hours=1)
    ids = []
    for _ in range(count):
        a = create_article(
            title="Tinubu", publisher=pub, feed=feed, story_cluster=story, published_at=stamp
        )
        ids.append(a.id)
        db.session.add(ArticleCategory(article_id=a.id, category_id=cat.id, source="manual"))
    _commit()
    return ids[::-1]


def test_500_row_ranked_traversal_survives_mutations_and_limit_changes():
    expected = _articles(500)
    query = {"q": "Tinubu", "category": "politics", "publisher": "outlet"}
    first = list_search(**query, limit=37)
    seen = [a.id for a in first["data"]]
    removed = {expected[60], expected[150], expected[230], expected[310]}
    db.session.execute(
        update(Article).where(Article.id == expected[60]).values(visibility="hidden")
    )
    db.session.execute(delete(Article).where(Article.id == expected[150]))
    db.session.execute(update(Article).where(Article.id == expected[230]).values(title="Different"))
    db.session.execute(delete(ArticleCategory).where(ArticleCategory.article_id == expected[310]))
    # Still matches, but its new rank must not move it within the original traversal.
    db.session.execute(
        update(Article).where(Article.id == expected[400]).values(summary="Tinubu " * 20)
    )
    source = db.session.get(Article, expected[0])
    arrival = create_article(
        title="Tinubu",
        publisher=source.publisher,
        feed=source.feed,
        story_cluster=source.story_cluster,
        published_at=datetime.now(UTC),
    )
    category_id = db.session.execute(
        db.select(Category.id).where(Category.slug == "politics")
    ).scalar_one()
    db.session.add(ArticleCategory(article_id=arrival.id, category_id=category_id, source="manual"))
    _commit()
    redis_client.client.incr("v:global")
    cursor = first["meta"]["next_cursor"]
    for limit in (1, 100, 29, 100, 100, 100, 100):
        if cursor is None:
            break
        page = list_search(**query, cursor=cursor, limit=limit)
        seen.extend(a.id for a in page["data"])
        cursor = page["meta"]["next_cursor"]
    assert cursor is None
    assert seen == [i for i in expected if i not in removed]
    assert len(seen) == len(set(seen))


@pytest.mark.parametrize(
    "changed", [{"q": "Other"}, {"q": "!!!"}, {"category": "business"}, {"publisher": "other"}]
)
def test_cursor_is_bound_to_query_and_filters(changed):
    _articles(3)
    first = list_search(q="Tinubu", limit=1)
    with pytest.raises(InvalidCursor):
        list_search(**({"q": "Tinubu"} | changed), cursor=first["meta"]["next_cursor"])


@pytest.mark.parametrize("failure", ["expired", "evicted", "generation", "tampered"])
def test_cursor_restart_conditions(monkeypatch, failure):
    from app.services import search_navigation as nav

    _articles(3)
    first = list_search(q="Tinubu", limit=1)
    cursor = first["meta"]["next_cursor"]
    if failure == "expired":
        now = datetime.now(UTC)
        monkeypatch.setattr(nav, "_now", lambda: now + timedelta(seconds=61))
    elif failure == "evicted":
        redis_client.client.delete(SNAPSHOT_KEY)
    elif failure == "generation":
        db.session.execute(update(PublicReadState).values(generation=uuid4()))
        _commit()
    else:
        cursor = cursor[:-1] + ("0" if cursor[-1] != "0" else "1")
    with pytest.raises(InvalidCursor):
        list_search(q="Tinubu", cursor=cursor)


@pytest.mark.parametrize("capacity", ["items", "bytes"])
def test_capacity_failure_never_returns_a_truncated_page(monkeypatch, capacity):
    from app.services import search_navigation as nav

    _articles(4)
    monkeypatch.setattr(
        nav,
        "MAX_SNAPSHOT_ITEMS" if capacity == "items" else "MAX_SNAPSHOT_BYTES",
        3 if capacity == "items" else 260,
    )
    with pytest.raises(ServiceUnavailable) as error:
        list_search(q="Tinubu", limit=1)
    assert error.value.retry_after == 5
    assert redis_client.client.exists(SNAPSHOT_KEY) == 0


def test_active_writer_is_not_flushed_rolled_back_or_published():
    pending = Category(slug="pending", name="Pending", keywords=[])
    db.session.add(pending)
    with pytest.raises(ServiceUnavailable):
        list_search(q="Tinubu")
    assert pending in db.session.new and pending.id is None
    assert redis_client.client.exists(SNAPSHOT_KEY) == 0


def test_identity_drift_restarts_the_whole_read(monkeypatch):
    from app.services import search_navigation as nav

    expected = _articles(3)
    real_versions = nav.read_versions
    calls = []

    def versions(scopes):
        calls.append(1)
        if len(calls) == 2:
            with db.engine.begin() as writer:
                writer.execute(
                    update(Article).where(Article.id == expected[0]).values(title="Different")
                )
            redis_client.client.incr("v:global")
        return real_versions(scopes)

    monkeypatch.setattr(nav, "read_versions", versions)
    assert [a.id for a in list_search(q="Tinubu")["data"]] == expected[1:]
    assert len(calls) >= 4
    assert not db.session().in_transaction()


@pytest.mark.parametrize("error_kind", ["redis", "value", "index"])
def test_redis_failure_policies_and_recovery(monkeypatch, error_kind):
    from redis.exceptions import RedisError

    from app.services import search_navigation as nav

    _articles(3)
    cursor = list_search(q="Tinubu", limit=1)["meta"]["next_cursor"]
    real = nav.read_versions

    def unavailable(scopes):
        raise {"redis": RedisError, "value": ValueError, "index": IndexError}[error_kind](
            "private details"
        )

    monkeypatch.setattr(nav, "read_versions", unavailable)
    with pytest.raises(ServiceUnavailable):
        list_search(q="Tinubu")
    with pytest.raises(InvalidCursor):
        list_search(q="Tinubu", cursor=cursor)
    monkeypatch.setattr(nav, "read_versions", real)
    assert list_search(q="Tinubu")["data"]


@pytest.mark.parametrize("kind", [Feed, Publisher])
def test_live_source_deactivation_exhausts_the_page(kind):
    _articles(4)
    first = list_search(q="Tinubu", limit=1)
    db.session.execute(update(kind).values(is_active=False))
    _commit()
    page = list_search(q="Tinubu", cursor=first["meta"]["next_cursor"])
    assert page == {"data": (), "meta": {"next_cursor": None, "has_more": False}}


def test_sparse_refill_preserves_lookahead_and_progress():
    expected = _articles(230)
    cursor = list_search(q="Tinubu", limit=1)["meta"]["next_cursor"]
    db.session.execute(
        update(Article).where(Article.id.in_(expected[1:205])).values(visibility="hidden")
    )
    _commit()
    seen = []
    while cursor is not None:
        page = list_search(q="Tinubu", cursor=cursor, limit=10)
        seen.extend(a.id for a in page["data"])
        cursor = page["meta"]["next_cursor"]
    assert seen == expected[205:]


def test_shared_store_aggregate_admission_is_enforced():
    from app.core.snapshots import store_snapshot

    _articles(2)
    now = datetime.now(UTC)
    for i in range(128):
        store_snapshot(f"fill-{i}", f"{i:064x}", [], now=now)
    with pytest.raises(ServiceUnavailable):
        list_search(q="Tinubu")


def test_generation_change_during_capture_retries_with_a_fresh_read(monkeypatch):
    from app.services import search_navigation as nav

    expected = _articles(3)
    real_state = nav.read_state
    calls = []

    def state():
        calls.append(1)
        if len(calls) == 2:
            with db.engine.begin() as writer:
                writer.execute(update(PublicReadState).values(generation=uuid4()))
                writer.execute(
                    update(Article).where(Article.id == expected[0]).values(title="Different")
                )
        return real_state()

    monkeypatch.setattr(nav, "read_state", state)
    assert [a.id for a in list_search(q="Tinubu")["data"]] == expected[1:]
    assert len(calls) >= 4


def test_reuse_identity_drift_restarts_read_transaction(monkeypatch):
    from app.services import search_navigation as nav

    expected = _articles(3)
    captures = []
    real_store = nav.store_snapshot

    def store(*args, **kwargs):
        snapshot = real_store(*args, **kwargs)
        captures.append(snapshot)
        return snapshot

    monkeypatch.setattr(nav, "store_snapshot", store)
    list_search(q="Tinubu")
    real_find = nav.find_snapshot
    changes = []

    def find(reuse, binding):
        if not changes:
            changes.append(1)
            with db.engine.begin() as writer:
                writer.execute(
                    update(Article).where(Article.id == expected[0]).values(title="Different")
                )
            redis_client.client.incr("v:global")
            # Force a real captured hit independent of crossing a five-second frame.
            assert captures[0].binding == binding
            return captures[0]
        return real_find(reuse, binding)

    monkeypatch.setattr(nav, "find_snapshot", find)
    assert [a.id for a in list_search(q="Tinubu")["data"]] == expected[1:]
    assert changes == [1]


def test_repeated_drift_has_bounded_retries(monkeypatch):
    from app.core.snapshots import SnapshotChanged
    from app.services import search_navigation as nav

    _articles(3)
    calls = []

    def unstable(identity):
        calls.append(1)
        raise SnapshotChanged("changed")

    monkeypatch.setattr(nav, "_stable", unstable)
    with pytest.raises(ServiceUnavailable):
        list_search(q="Tinubu")
    assert len(calls) == 3 and not db.session().in_transaction()


def test_capture_fetches_share_one_deadline(monkeypatch):
    from app.services import search

    _articles(501)
    ticks = [100.0]
    monkeypatch.setattr(search, "monotonic", lambda: ticks[0])
    real = search.SearchReader.refresh_timeout
    calls = []

    def refresh(reader):
        calls.append(1)
        if len(calls) == 2:
            ticks[0] += 3
        real(reader)

    monkeypatch.setattr(search.SearchReader, "refresh_timeout", refresh)
    with pytest.raises(ServiceUnavailable):
        list_search(q="Tinubu")
    assert len(calls) == 2 and redis_client.client.exists(SNAPSHOT_KEY) == 0
    assert not db.session().in_transaction()


def test_retries_do_not_renew_the_deadline(monkeypatch):
    from app.core.snapshots import SnapshotChanged
    from app.services import search
    from app.services import search_navigation as nav

    _articles(3)
    ticks = [100.0]
    calls = []
    monkeypatch.setattr(search, "monotonic", lambda: ticks[0])

    def unstable(identity):
        calls.append(1)
        ticks[0] += 3
        raise SnapshotChanged("changed")

    monkeypatch.setattr(nav, "_stable", unstable)
    with pytest.raises(ServiceUnavailable, match="time budget"):
        list_search(q="Tinubu")
    assert len(calls) == 1 and not db.session().in_transaction()


@pytest.mark.parametrize("failure", ["namespace", "rank", "normalization", "ordinal", "lifetime"])
def test_validly_signed_but_mismatched_cursors_fail(failure):
    from app.core.pagination import Cursor, decode_cursor, encode_cursor
    from app.services import search_navigation as nav
    from app.services.arrivals import read_state
    from app.services.search import search_read

    _articles(3)
    first = list_search(q="Tinubu", limit=1)
    with search_read() as reader:
        folded = reader.fold("Tinubu")
        options = nav._options(folded.identity, read_state().generation, None, None)
    original = decode_cursor(first["meta"]["next_cursor"], **options)
    position, expiry = original.position, original.expires_at
    if failure == "namespace":
        options["endpoint"] = "v1.stories.list"
    elif failure in {"rank", "normalization"}:
        options["filters"][failure] = "unsupported"
    elif failure == "ordinal":
        position = (999,)
    else:
        expiry += timedelta(seconds=1)
    altered = encode_cursor(Cursor(position, expiry, original.snapshot_id), **options)
    with pytest.raises(InvalidCursor):
        list_search(q="Tinubu", cursor=altered)


def test_fold_equivalent_query_can_continue_without_renewing_expiry():
    from app.core.pagination import decode_cursor
    from app.services import search_navigation as nav
    from app.services.arrivals import read_state
    from app.services.search import search_read

    expected = _articles(4)
    first = list_search(q="Tinubu", limit=1)
    second = list_search(q="Tínubu", cursor=first["meta"]["next_cursor"], limit=1)
    assert [a.id for a in second["data"]] == expected[1:2]
    with search_read() as reader:
        folded = reader.fold("Tinubu")
        options = nav._options(folded.identity, read_state().generation, None, None)
    old = decode_cursor(first["meta"]["next_cursor"], **options)
    new = decode_cursor(second["meta"]["next_cursor"], **options)
    assert old.expires_at == new.expires_at and old.snapshot_id == new.snapshot_id


def test_corrupt_domain_snapshot_requires_explicit_restart():
    import json

    _articles(3)
    cursor = list_search(q="Tinubu", limit=1)["meta"]["next_cursor"]
    raw = redis_client.client.hgetall(SNAPSHOT_KEY)
    field = next(k for k in raw if k.startswith("d:"))
    body = json.loads(raw[field])
    # Valid generic snapshot positions, invalid search-specific ID-only positions.
    body["positions"][0] = [0, body["positions"][0][0]]
    redis_client.client.hset(SNAPSHOT_KEY, field, json.dumps(body))
    with pytest.raises(InvalidCursor):
        list_search(q="Tinubu", cursor=cursor)
