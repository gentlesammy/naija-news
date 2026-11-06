"""Real PostgreSQL transactions and Redis versions, including nested failure paths."""

from collections.abc import Generator

import pytest
from flask import Flask
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import create_app
from app.core import cache
from app.core.entries import CategoryAssignment, ClassificationResult, TagAssignment
from app.extensions import db, redis_client
from app.models.articles import Article
from app.models.tags import Tag, TagAlias
from app.services.articles import save_article
from app.services.seed import seed_all
from app.services.tags import get_dictionary
from tests.factories import create_category, create_feed, create_tag
from tests.integration.test_save import _make_entry

pytestmark = pytest.mark.integration


@pytest.fixture
def state(
    integration_app: Flask, clean_database: None
) -> Generator[list[tuple[str, ...]], None, None]:
    redis_client.client.flushdb()
    calls: list[tuple[str, ...]] = []
    integration_app.extensions["cache_dispatcher"] = calls.append
    yield calls
    db.session.rollback()
    redis_client.client.flushdb()


def values(*scopes: str) -> list[str | None]:
    return redis_client.client.mget([f"v:{scope}" for scope in scopes])


def test_outer_commit_deduplicates_scopes(state: list[tuple[str, ...]]) -> None:
    create_category()
    cache.invalidate_after_commit(["global", "category:politics", "global"])
    cache.invalidate_after_commit(["global", "tag:tinubu"])
    assert values("global", "category:politics", "tag:tinubu") == [None, None, None]
    assert state == []
    db.session.commit()
    assert values("global", "category:politics", "tag:tinubu") == ["1", "1", "1"]
    assert state == [("articles", "category:politics", "tag:tinubu")]
    db.session.commit()
    assert values("global") == ["1"] and len(state) == 1


@pytest.mark.parametrize(
    "mode", ["release", "rollback", "outer-rollback", "nested-parent-rollback"]
)
def test_savepoints_publish_only_surviving_intent(state: list[tuple[str, ...]], mode: str) -> None:
    create_category()
    cache.invalidate_after_commit(["global"])
    nested = db.session.begin_nested()
    cache.invalidate_after_commit(["tag:child"])
    if mode == "nested-parent-rollback":
        child = db.session.begin_nested()
        cache.invalidate_after_commit(["story:7"])
        child.commit()
        nested.rollback()
    elif mode == "rollback":
        nested.rollback()
    else:
        nested.commit()
    assert state == [] and values("global", "tag:child", "story:7") == [None, None, None]
    if mode == "outer-rollback":
        db.session.rollback()
        assert state == [] and values("global") == [None]
    else:
        db.session.commit()
        assert values("global") == ["1"]
        assert values("tag:child") == (["1"] if mode == "release" else [None])
        assert values("story:7") == [None]


def test_failed_nested_flush_preserves_outer_intent(state: list[tuple[str, ...]]) -> None:
    create_tag(slug="existing")
    db.session.commit()
    baseline = int(values("tag_dictionary")[0])
    cache.invalidate_after_commit(["global"])
    with pytest.raises(IntegrityError), db.session.begin_nested():
        cache.invalidate_after_commit(["tag:rolled-back"])
        db.session.add(Tag(slug="existing", name="Duplicate", kind="topic"))
        db.session.flush()
    db.session.commit()
    assert values("global", "tag:rolled-back") == ["1", None]
    assert values("tag_dictionary") == [str(baseline)]


def test_failed_outer_flush_and_reuse_discard_old_scopes(state: list[tuple[str, ...]]) -> None:
    create_tag(slug="existing")
    db.session.commit()
    baseline = int(values("tag_dictionary")[0])
    cache.invalidate_after_commit(["tag:never"])
    db.session.add(Tag(slug="existing", name="Duplicate", kind="topic"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    cache.invalidate_after_commit(["global"])
    db.session.commit()
    assert values("tag:never", "global", "tag_dictionary") == [None, "1", str(baseline)]


def test_session_close_discards_intent(state: list[tuple[str, ...]]) -> None:
    with Session(db.engine) as session:
        session.execute(select(1))
        cache.invalidate_after_commit(["tag:never"], session=session)
    cache.invalidate_after_commit(["global"])
    db.session.commit()
    assert values("tag:never", "global") == [None, "1"]


def test_app_lifecycle_uses_one_listener_and_own_dispatcher(
    integration_app: Flask,
    state: list[tuple[str, ...]],
) -> None:
    cache.invalidate_after_commit(["global"])
    second = create_app("testing")
    other_calls: list[tuple[str, ...]] = []
    with second.app_context():
        cache.init_cache(second, other_calls.append)
        cache.init_cache(second, other_calls.append)
        cache.invalidate_after_commit(["tag:second"])
        db.session.commit()
    db.session.commit()
    assert state == [("articles",)] and other_calls == [("tag:second",)]
    assert values("global", "tag:second") == ["1", "1"]


def test_generation_changes_on_full_or_partial_eviction(state: list[tuple[str, ...]]) -> None:
    first = cache.read_versions(["global", "tag:tinubu"])
    assert dict(first.versions) == {"global": 0, "tag:tinubu": 0}
    bumped = cache.bump_versions(["global"])
    assert bumped.generation == first.generation
    unrelated = cache.read_versions(["tag:tinubu"]).identity
    redis_client.client.delete("v:global")
    missing = cache.read_versions(["global"])
    assert missing.generation == first.generation and missing.versions == (("global", 0),)
    assert dict(missing.epochs)["global"] != dict(first.epochs)["global"]
    assert cache.read_versions(["tag:tinubu"]).identity == unrelated
    redis_client.client.flushdb()
    restarted = cache.read_versions(["global"])
    assert restarted.generation != missing.generation
    redis_client.client.set("v:global", "01")
    repaired = cache.bump_versions(["global"])
    assert repaired.identity != restarted.identity and repaired.versions == (("global", 1),)


@pytest.mark.parametrize("failure", ["redis", "dispatcher"])
def test_postcommit_failure_never_undoes_saved_article(
    state: list[tuple[str, ...]],
    integration_app: Flask,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    category = create_category(slug="politics")
    feed = create_feed(default_category=category)
    db.session.commit()

    def fail(*args: object, **kwargs: object) -> None:
        raise RedisConnectionError("must-not-log-sensitive-detail")

    if failure == "redis":
        monkeypatch.setattr(cache, "bump_versions", fail)
    else:
        integration_app.extensions["cache_dispatcher"] = fail
    result = save_article(_make_entry("https://example.com/postcommit"), feed)
    assert result.saved
    with db.engine.connect() as connection:
        assert connection.execute(select(db.func.count(Article.id))).scalar_one() == 1
    assert "must-not-log-sensitive-detail" not in caplog.text


def test_save_registers_precise_scopes_and_duplicate_registers_nothing(
    state: list[tuple[str, ...]],
) -> None:
    category = create_category(slug="politics")
    feed = create_feed(default_category=category)
    db.session.commit()
    value = _make_entry("https://example.com/scopes")
    result = save_article(value, feed)
    expected = {
        "global",
        "category:politics",
        f"publisher:{feed.publisher.slug}",
        f"story:{result.article.story_cluster_id}",
    }
    assert dict(cache.read_versions(expected).versions) == dict.fromkeys(expected, 1)
    assert len(state) == 1
    assert not save_article(value, feed).saved
    assert len(state) == 1


def test_dictionary_mutations_and_bulk_dml_publish_once_after_commit(
    state: list[tuple[str, ...]],
) -> None:
    tag = create_tag()
    alias = TagAlias(tag=tag, alias="first")
    db.session.add(alias)
    db.session.flush()
    assert values("tag_dictionary") == [None]
    db.session.commit()
    assert values("tag_dictionary") == ["1"] and state == []
    assert get_dictionary()[0].alias == "first"
    alias.alias = "second"
    db.session.flush()
    db.session.rollback()
    assert values("tag_dictionary") == ["1"]
    db.session.execute(update(Tag).where(Tag.id == tag.id).values(is_active=False))
    assert values("tag_dictionary") == ["1"]
    db.session.commit()
    assert values("tag_dictionary") == ["2"] and get_dictionary() == ()
    db.session.delete(alias)
    db.session.commit()
    assert values("tag_dictionary") == ["3"]


def test_seed_additions_publish_but_noop_and_dry_run_do_not(state: list[tuple[str, ...]]) -> None:
    seed_all(dry_run=True)
    assert values("tag_dictionary") == [None]
    seed_all()
    assert values("tag_dictionary") == ["1"]
    seed_all()
    assert values("tag_dictionary") == ["1"]


def test_outer_commit_failure_discards_registered_save_intent(
    state: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    feed = create_feed(default_category=create_category(slug="politics"))
    db.session.commit()

    def fail_commit() -> None:
        raise RuntimeError("injected outer commit failure")

    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", fail_commit)
        with pytest.raises(RuntimeError):
            save_article(_make_entry("https://example.com/failed-cache"), feed)
    assert values("global", "category:politics") == [None, None] and state == []
    assert save_article(_make_entry("https://example.com/working-cache"), feed).saved
    assert values("global", "category:politics") == ["1", "1"] and len(state) == 1


def test_postcommit_path_needs_no_sql_including_logging(state: list[tuple[str, ...]]) -> None:
    feed = create_feed(default_category=create_category(slug="politics"))
    db.session.commit()
    after = False
    queries: list[str] = []

    def mark(session: Session) -> None:
        nonlocal after
        if session.get_nested_transaction() is None:
            after = True

    def record(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        if after:
            queries.append(statement)

    event.listen(Session, "after_commit", mark, insert=True)
    event.listen(db.engine, "before_cursor_execute", record)
    try:
        result = save_article(_make_entry("https://example.com/no-postcommit-sql"), feed)
        assert result.saved and queries == []
    finally:
        event.remove(Session, "after_commit", mark)
        event.remove(db.engine, "before_cursor_execute", record)
    assert state


def test_join_invalidation_includes_existing_members_and_preserves_unrelated_identity(
    state: list[tuple[str, ...]],
) -> None:
    politics = create_category(slug="politics")
    health = create_category(slug="health")
    first_feed, second_feed = (
        create_feed(default_category=politics),
        create_feed(default_category=politics),
    )
    old_tag, new_tag = create_tag(slug="old"), create_tag(slug="new")
    db.session.commit()
    first_class = ClassificationResult(
        categories=(CategoryAssignment(politics.id, "feed"),),
        tags=(TagAssignment(old_tag.id, "alias_match"),),
    )
    first = save_article(
        _make_entry("https://example.com/first-member"), first_feed, classification=first_class
    )
    old_publisher = first_feed.publisher.slug
    untouched = cache.read_versions(["category:sports"]).identity
    second_class = ClassificationResult(
        categories=(
            CategoryAssignment(politics.id, "feed"),
            CategoryAssignment(health.id, "keyword"),
        ),
        tags=(TagAssignment(new_tag.id, "alias_match"),),
    )
    second = save_article(
        _make_entry("https://example.com/second-member"), second_feed, classification=second_class
    )
    assert first.article.story_cluster_id == second.article.story_cluster_id
    assert values("tag:old", f"publisher:{old_publisher}", "tag:new", "category:health") == [
        "2",
        "2",
        "1",
        "1",
    ]
    assert cache.read_versions(["category:sports"]).identity == untouched


def test_counter_overflow_rotates_only_its_epoch(state: list[tuple[str, ...]]) -> None:
    before = cache.read_versions(["global", "tag:stable"])
    redis_client.client.set("v:global", str(2**52))
    after = cache.bump_versions(["global"])
    assert after.versions == (("global", 1),)
    assert after.generation == before.generation
    assert dict(after.epochs)["global"] != dict(before.epochs)["global"]
    stable = cache.read_versions(["tag:stable"])
    assert stable.versions == (("tag:stable", 0),)
    assert dict(stable.epochs)["tag:stable"] == dict(before.epochs)["tag:stable"]


def test_generation_includes_server_identity_not_just_persisted_keys(
    state: list[tuple[str, ...]],
) -> None:
    snapshot = cache.read_versions(["global"])
    run_id = redis_client.client.info("server")["run_id"]
    persisted_generation = redis_client.client.get(cache.GENERATION_KEY)
    assert snapshot.generation == f"{run_id}:{persisted_generation}"
    assert snapshot.generation != persisted_generation
