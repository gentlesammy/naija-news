"""Real PostgreSQL/Redis publisher query ordering, snapshot mutations and isolation."""

import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import REAL, cast, delete, event, func, insert, select, update

from app.core.snapshots import SNAPSHOT_KEY, store_snapshot
from app.errors import InvalidCursor, ServiceUnavailable
from app.extensions import db, redis_client
from app.models.public_reads import PublicReadState
from app.models.publishers import Publisher
from app.services import publisher_search as service
from app.services.publishers import list_public_publishers as public_facade
from tests.factories import create_publisher

pytestmark = pytest.mark.integration


def list_public_publishers(**query):
    # These cases isolate navigation; HTTP/cache cases exercise the public facade.
    return service.list_publisher_query(**query) if "q" in query else public_facade(**query)


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database):
    redis_client.client.flushdb()
    yield
    db.session.remove()
    redis_client.client.flushdb()


def publisher(name, **kwargs):
    value = create_publisher(**kwargs)
    value.name = name
    db.session.flush()
    return value.id


def commit():
    db.session.commit()
    db.session.remove()


def ids(page):
    return [p.id for p in page["data"]]


def bulk(count):
    rows = [
        Publisher(
            name=f"Outlet {i:04}",
            slug=f"outlet-{i:04}",
            website_url="https://example.com",
            allowed_domains=["example.com"],
        )
        for i in range(count)
    ]
    db.session.add_all(rows)
    db.session.flush()
    result = [p.id for p in rows]
    commit()
    return result


def test_exact_prefix_order_and_fallback_suppression():
    beta = publisher("Punch Beta", slug="beta")
    exact_z = publisher("PUNCH", slug="zeta")
    alpha = publisher("Púnch Alpha", slug="alpha-news")
    exact_a = publisher("Punch", slug="alpha")
    suffix = publisher("Punchng")
    publisher("The Punch")  # Similar full name, excluded whenever a prefix exists.
    publisher("Punch Inactive", is_active=False)
    commit()
    assert ids(list_public_publishers(q="punch")) == [exact_a, exact_z, alpha, beta, suffix]


def test_fuzzy_fallback_uses_full_names_and_excludes_inactive_prefix():
    exact = publisher("Punch")
    news = publisher("Punch News")
    publisher("Vanguard")
    publisher("Punchng", is_active=False)
    commit()
    page = list_public_publishers(q="punchng")
    assert ids(page) == [exact, news]
    assert page["meta"] == {"has_more": False, "next_cursor": None}


def test_fuzzy_threshold_is_strict_at_float4_precision():
    boundary = publisher("abcxyz")
    accepted = publisher("abcdx")
    assert db.session.execute(
        select(func.public.similarity("abcde", "abcxyz") == cast(0.30, REAL))
    ).scalar_one()
    commit()
    assert ids(list_public_publishers(q="abcde")) == [accepted]
    assert boundary != accepted


@pytest.mark.parametrize(
    "q,name,other",
    [
        ("a%", "a% News", "abcd"),
        ("a_", "a_ News", "ab News"),
        ("a\\", "a\\ News", "ab News"),
        ("--", "-- Daily", "Daily"),
        ("!!!", "!!! News", "News"),
    ],
)
def test_prefix_wildcards_backslash_and_punctuation_are_literal(q, name, other):
    wanted = publisher(name)
    publisher(other)
    commit()
    assert ids(list_public_publishers(q=q)) == [wanted]


# Fullwidth O/y/o deliberately exercise compatibility normalization.
@pytest.mark.parametrize("q", ["Oyo", " Ọ̀yọ́ ", "\uff2f\uff59\uff4f", "ọ̀YỌ́"])
def test_accent_and_compatibility_folding(q):
    wanted = publisher("Ọ̀yọ́ News")
    publisher("Lagos News")
    commit()
    assert ids(list_public_publishers(q=q)) == [wanted]


def test_two_character_query_does_not_run_fuzzy_sql():
    publisher("Vanguard")
    commit()
    statements = []

    def observe(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(db.engine, "before_cursor_execute", observe)
    try:
        assert not list_public_publishers(q="pu")["data"]
    finally:
        event.remove(db.engine, "before_cursor_execute", observe)
    assert not any("public.similarity(" in s or "OPERATOR(public." in s for s in statements)


def test_500_publisher_traversal_skips_renamed_disabled_deleted_and_new_rows():
    expected = bulk(500)
    first = list_public_publishers(q="outlet", limit=17)
    seen = ids(first)
    removed = {expected[50], expected[100], expected[250]}
    db.session.execute(
        update(Publisher).where(Publisher.id == expected[50]).values(is_active=False)
    )
    db.session.execute(delete(Publisher).where(Publisher.id == expected[100]))
    db.session.execute(update(Publisher).where(Publisher.id == expected[250]).values(name="Other"))
    db.session.execute(
        update(Publisher).where(Publisher.id == expected[350]).values(name="Outlet A")
    )
    publisher("Outlet 0000 Arrival")
    commit()
    cursor = first["meta"]["next_cursor"]
    for limit in (1, 100, 31, 100, 100, 100, 100):
        if cursor is None:
            break
        page = list_public_publishers(q="OUTLET", cursor=cursor, limit=limit)
        seen.extend(ids(page))
        cursor = page["meta"]["next_cursor"]
    assert cursor is None and seen == [i for i in expected if i not in removed]
    assert len(seen) == len(set(seen))


def test_fuzzy_mode_stays_frozen_after_a_prefix_arrives():
    first_id = publisher("Punch")
    others = {publisher("Punch News"), publisher("Punch Daily")}
    commit()
    first = list_public_publishers(q="punchng", limit=1)
    assert ids(first) == [first_id]
    arrival = publisher("Punchng")
    commit()
    second = list_public_publishers(q="punchng", cursor=first["meta"]["next_cursor"])
    assert set(ids(second)) == others
    assert ids(list_public_publishers(q="punchng")) == [arrival]


@pytest.mark.parametrize("failure", ["query", "expired", "evicted", "generation", "tampered"])
def test_query_cursor_requires_explicit_restart(failure, monkeypatch):
    bulk(3)
    cursor = list_public_publishers(q="outlet", limit=1)["meta"]["next_cursor"]
    q = "outlet"
    if failure == "query":
        q = "different"
    elif failure == "expired":
        future = datetime.now(UTC) + timedelta(seconds=61)
        monkeypatch.setattr(service, "_now", lambda: future)
    elif failure == "evicted":
        redis_client.client.delete(SNAPSHOT_KEY)
    elif failure == "generation":
        db.session.execute(update(PublicReadState).values(generation=uuid4()))
        commit()
    else:
        cursor = ("A" if cursor[0] != "A" else "B") + cursor[1:]
    with pytest.raises(InvalidCursor):
        list_public_publishers(q=q, cursor=cursor)


def test_query_and_discovery_tokens_are_not_interchangeable():
    bulk(3)
    discovery = list_public_publishers(limit=1)
    db.session.remove()  # Historical discovery facade ends its read at request teardown.
    query = list_public_publishers(q="outlet", limit=1)
    with pytest.raises(InvalidCursor):
        list_public_publishers(q="outlet", cursor=discovery["meta"]["next_cursor"])
    with pytest.raises(InvalidCursor):
        list_public_publishers(cursor=query["meta"]["next_cursor"])


def test_pending_writer_is_preserved_without_sql_or_publication():
    pending = Publisher(name="Outlet", slug="pending", website_url="https://example.com")
    db.session.add(pending)
    assert db.session().in_transaction()
    with pytest.raises(ServiceUnavailable):
        list_public_publishers(q="outlet")
    assert pending in db.session.new and pending.id is None
    assert db.session().in_transaction()
    assert redis_client.client.hlen(SNAPSHOT_KEY) == 0


@pytest.mark.parametrize("capacity", ["items", "bytes", "aggregate"])
def test_capacity_refuses_partial_publication(capacity, monkeypatch):
    bulk(3)
    if capacity == "items":
        monkeypatch.setattr(service, "MAX_SNAPSHOT_ITEMS", 2)
    elif capacity == "bytes":
        monkeypatch.setattr(service, "MAX_SNAPSHOT_BYTES", 256)
    else:
        for i in range(128):
            store_snapshot(f"other-{i}", "other", [], now=datetime.now(UTC))
    with pytest.raises(ServiceUnavailable):
        list_public_publishers(q="outlet")
    if capacity != "aggregate":
        assert redis_client.client.hlen(SNAPSHOT_KEY) == 0


def test_identity_drift_restarts_the_owning_snapshot(monkeypatch):
    original = bulk(2)
    real = service.store_snapshot
    arrivals = []

    def store(*args, **kwargs):
        snapshot = real(*args, **kwargs)
        if not arrivals:
            with db.engine.begin() as conn:
                arrivals.append(
                    conn.execute(
                        insert(Publisher)
                        .values(
                            name="Outlet Arrival", slug="arrival", website_url="https://example.com"
                        )
                        .returning(Publisher.id)
                    ).scalar_one()
                )
            redis_client.client.incr("v:publishers")
        return snapshot

    monkeypatch.setattr(service, "store_snapshot", store)
    assert set(ids(list_public_publishers(q="outlet"))) == set(original + arrivals)


def test_fuzzy_setting_is_transaction_local():
    publisher("Punch")
    commit()
    with db.engine.begin() as conn:
        conn.execute(select(func.public.similarity("punch", "punch")))
        previous = conn.execute(
            select(func.current_setting("pg_trgm.similarity_threshold"))
        ).scalar_one()
        conn.execute(select(func.set_config("pg_trgm.similarity_threshold", "0.91", False)))
    try:
        assert list_public_publishers(q="punchng")["data"]
        with db.engine.begin() as conn:
            assert (
                conn.execute(
                    select(func.current_setting("pg_trgm.similarity_threshold"))
                ).scalar_one()
                == "0.91"
            )
    finally:
        with db.engine.begin() as conn:
            conn.execute(select(func.set_config("pg_trgm.similarity_threshold", previous, False)))


@pytest.mark.parametrize("error", [RedisConnectionError, ValueError, IndexError])
def test_snapshot_dependency_failure_and_recovery(error, monkeypatch):
    bulk(3)
    cursor = list_public_publishers(q="outlet", limit=1)["meta"]["next_cursor"]

    def offline(*args, **kwargs):
        raise error("synthetic version failure")

    with monkeypatch.context() as patch:
        patch.setattr(service, "read_versions", offline)
        with pytest.raises(ServiceUnavailable):
            list_public_publishers(q="outlet")
        with pytest.raises(InvalidCursor):
            list_public_publishers(q="outlet", cursor=cursor)
    assert list_public_publishers(q="outlet")["data"]


def test_corrupt_selection_mode_is_not_materialized():
    bulk(3)
    cursor = list_public_publishers(q="outlet", limit=1)["meta"]["next_cursor"]
    key, raw = next(
        (k, v) for k, v in redis_client.client.hgetall(SNAPSHOT_KEY).items() if k.startswith("d:")
    )
    body = json.loads(raw)
    body["positions"][1][0] = "fuzzy"
    redis_client.client.hset(SNAPSHOT_KEY, key, json.dumps(body))
    with pytest.raises(InvalidCursor):
        list_public_publishers(q="outlet", cursor=cursor)


def test_query_mode_cannot_enter_the_unfiltered_response_cache():
    from app.services.public_cache import read_public

    with pytest.raises(ValueError, match="own response-cache policy"):
        read_public("v1.publishers.list", lambda: pytest.fail("Unsafe loader invoked"), q="outlet")


def test_fold_equivalent_continuation_keeps_original_expiry_and_snapshot():
    bulk(4)
    first = list_public_publishers(q="ÓUTLET", limit=1)
    second = list_public_publishers(q="outlet", limit=1, cursor=first["meta"]["next_cursor"])

    def body(token):
        payload = token.split(".")[0]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))

    a, b = body(first["meta"]["next_cursor"]), body(second["meta"]["next_cursor"])
    assert a["snapshot"] == b["snapshot"] and a["expires"] == b["expires"]
    assert a["position"] == [1] and b["position"] == [2]


def test_reused_snapshot_drift_restarts_instead_of_serving_old_activation(monkeypatch):
    expected = bulk(3)
    captured = []
    real_store, real_find = service.store_snapshot, service.find_snapshot

    def store(*args, **kwargs):
        value = real_store(*args, **kwargs)
        captured.append(value)
        return value

    monkeypatch.setattr(service, "store_snapshot", store)
    list_public_publishers(q="outlet")
    changed = []

    def find(*args, **kwargs):
        if not changed:
            with db.engine.begin() as conn:
                conn.execute(
                    update(Publisher).where(Publisher.id == expected[0]).values(is_active=False)
                )
            redis_client.client.incr("v:publishers")
            changed.append(True)
            return captured[0]
        return real_find(*args, **kwargs)

    monkeypatch.setattr(service, "find_snapshot", find)
    assert ids(list_public_publishers(q="outlet")) == expected[1:]


def test_fresh_generation_check_retries_without_redis_publication(monkeypatch):
    expected = bulk(2)
    real = service.store_snapshot
    arrivals = []

    def store(*args, **kwargs):
        value = real(*args, **kwargs)
        if not arrivals:
            # Simulate database restore/reset during an already established RR read.
            with db.engine.begin() as conn:
                conn.execute(update(PublicReadState).values(generation=uuid4()))
                arrivals.append(
                    conn.execute(
                        insert(Publisher)
                        .values(
                            name="Outlet Arrival", slug="arrival", website_url="https://example.com"
                        )
                        .returning(Publisher.id)
                    ).scalar_one()
                )
        return value

    monkeypatch.setattr(service, "store_snapshot", store)
    assert set(ids(list_public_publishers(q="outlet"))) == set(expected + arrivals)


def test_fuzzy_continuation_skips_newly_nonmatching_names():
    first_id = publisher("Punch")
    removed = publisher("Punch News")
    survivor = publisher("Punch Daily")
    commit()
    first = list_public_publishers(q="punchng", limit=1)
    assert ids(first) == [first_id]
    db.session.execute(update(Publisher).where(Publisher.id == removed).values(name="Unrelated"))
    commit()
    assert ids(list_public_publishers(q="punchng", cursor=first["meta"]["next_cursor"])) == [
        survivor
    ]


@pytest.mark.parametrize("policy", ["RANK_VERSION", "NORMALIZATION_VERSION"])
def test_policy_changes_invalidate_query_tokens(monkeypatch, policy):
    bulk(3)
    token = list_public_publishers(q="outlet", limit=1)["meta"]["next_cursor"]
    monkeypatch.setattr(service, policy, "changed_policy_v2")
    with pytest.raises(InvalidCursor):
        list_public_publishers(q="outlet", cursor=token)


def test_repeated_identity_drift_has_bounded_retries(monkeypatch):
    from app.core.snapshots import SnapshotChanged

    bulk(3)
    calls = []

    def unstable(before):
        calls.append(before)
        raise SnapshotChanged("synthetic drift")

    monkeypatch.setattr(service, "_stable", unstable)
    with pytest.raises(ServiceUnavailable):
        list_public_publishers(q="outlet")
    assert len(calls) == 3
    assert not db.session().in_transaction()


def test_streaming_fetches_share_the_request_deadline(monkeypatch):
    from app.services import search

    bulk(600)
    ticks = [0.0]
    monkeypatch.setattr(search, "monotonic", lambda: ticks[0])
    real = search.SearchReader.refresh_timeout

    def refresh(reader):
        real(reader)
        ticks[0] += 2.1

    monkeypatch.setattr(search.SearchReader, "refresh_timeout", refresh)
    with pytest.raises(ServiceUnavailable):
        list_public_publishers(q="outlet")
    assert not db.session().in_transaction()
    assert redis_client.client.hlen(SNAPSHOT_KEY) == 0


def test_query_count_is_bounded_for_small_and_large_pages():
    bulk(150)
    statements = []

    def observe(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(db.engine, "before_cursor_execute", observe)
    try:
        counts = []
        for limit in (1, 100):
            redis_client.client.delete(SNAPSHOT_KEY)
            statements.clear()
            assert len(list_public_publishers(q="outlet", limit=limit)["data"]) == limit
            counts.append(len(statements))
        assert max(counts) <= 12 and abs(counts[0] - counts[1]) <= 1
    finally:
        event.remove(db.engine, "before_cursor_execute", observe)
