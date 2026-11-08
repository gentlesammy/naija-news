"""Seven-stage ingestion, additive duplicates, and honest entry failure accounting."""

from collections.abc import Generator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
import respx
from flask import Flask
from freezegun import freeze_time
from sqlalchemy import func

from app.core import cache, security
from app.core.entries import CategoryAssignment, ClassificationResult, TagAssignment
from app.extensions import db, redis_client
from app.ingestion import pipeline
from app.models.articles import Article, ArticleCategory, ArticleFlag, ArticleTag
from app.models.categories import UnmappedLabelObservation
from app.models.media import Image
from app.models.publishers import FetchRun, RejectedItem
from app.models.reviews import ReviewItem
from app.models.stories import StoryCluster
from app.models.tags import TagAlias
from app.services import articles
from tests.factories import create_category, create_feed, create_publisher, create_tag
from tests.integration.test_save import _make_entry

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 6, 12, tzinfo=UTC)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "feeds"


@pytest.fixture(autouse=True)
def frozen_clock() -> Generator[None, None, None]:
    with freeze_time("2026-11-06 12:00:00"):
        yield


@pytest.fixture
def scene(
    integration_app: Flask,
    clean_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[list[tuple[str, ...]], None, None]:
    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])
    redis_client.client.flushdb()
    calls: list[tuple[str, ...]] = []
    integration_app.extensions["cache_dispatcher"] = calls.append
    for slug, alias in (("tinubu", "tinubu"), ("cbn", "cbn"), ("abuja", "abuja")):
        tag = create_tag(slug=slug)
        db.session.add(TagAlias(tag_id=tag.id, alias=alias, is_acronym=alias == "cbn"))
    db.session.commit()
    yield calls
    db.session.rollback()
    redis_client.client.flushdb()


def rss(*items: tuple[str, str, str]) -> bytes:
    body = "".join(
        f"<item><title>{title}</title><link>{url}</link><guid>{guid}</guid>"
        "<description>News coverage from Abuja</description></item>"
        for title, url, guid in items
    )
    return f"<rss version='2.0'><channel><title>News</title>{body}</channel></rss>".encode()


def row_counts() -> tuple[int, ...]:
    return tuple(
        db.session.execute(db.select(func.count()).select_from(model)).scalar_one()
        for model in (
            Article,
            StoryCluster,
            ArticleCategory,
            ArticleTag,
            ArticleFlag,
            ReviewItem,
            UnmappedLabelObservation,
            Image,
        )
    )


@pytest.mark.parametrize(
    "adapter,fixture,domain,total",
    [
        ("rss", "rss_sample.xml", "punchng.com", 3),
        ("news_sitemap", "news_sitemap.xml", "thecable.ng", 2),
    ],
)
@respx.mock
def test_fixture_classification_and_unchanged_replay(
    scene: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
    adapter: str,
    fixture: str,
    domain: str,
    total: int,
) -> None:
    category = create_category(slug="politics")
    feed = create_feed(
        publisher=create_publisher(allowed_domains=[domain]),
        default_category=category,
        source_type=adapter,
        approval_status="approved",
    )
    db.session.commit()
    feed_id, url = feed.id, feed.url
    respx.get(url).respond(200, content=(FIXTURES / fixture).read_bytes())
    register = pipeline.prepare_refresh
    registered: list[set[str]] = []

    def stage7(scopes: set[str]) -> None:
        assert db.session().in_transaction()
        assert len(scene) == len(registered)
        registered.append(scopes)
        register(scopes)

    monkeypatch.setattr(pipeline, "prepare_refresh", stage7)
    result = pipeline.run_pipeline(feed_id)
    assert result.status == "ok" and result.items_new == total and result.items_failed == 0
    assert len(registered) == len(scene) == total
    tagged = (
        db.session.execute(
            db.select(ArticleTag.tag_id).join(Article).where(Article.title.ilike("%tinubu%"))
        )
        .scalars()
        .all()
    )
    assert len(tagged) >= 2
    before = row_counts()
    version = cache.read_versions(["global"]).identity
    replay = pipeline.run_pipeline(feed_id)
    assert replay.items_new == replay.items_failed == 0 and replay.items_duplicate == total
    assert row_counts() == before and len(scene) == total
    assert cache.read_versions(["global"]).identity == version


@respx.mock
def test_pipeline_three_outlets_share_classified_story(scene: list[tuple[str, ...]]) -> None:
    category = create_category(slug="politics")
    for index in range(3):
        feed = create_feed(default_category=category, approval_status="approved")
        db.session.commit()
        respx.get(feed.url).respond(
            200,
            content=rss(
                (
                    "President Tinubu meets CBN governor in Abuja",
                    f"https://example.com/story-{index}",
                    f"outlet-{index}",
                )
            ),
        )
        assert pipeline.run_pipeline(feed.id).items_new == 1
    cluster = db.session.execute(db.select(StoryCluster)).scalar_one()
    assert cluster.article_count == cluster.publisher_count == 3
    assert db.session.execute(db.select(func.count(ArticleTag.article_id))).scalar_one() == 9


@pytest.mark.parametrize("failure", ["classify", "save", "rejection"])
@respx.mock
def test_entry_failure_rolls_back_and_next_entry_succeeds(
    scene: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    feed = create_feed(
        default_category=create_category(slug="politics"), approval_status="approved", etag='"old"'
    )
    db.session.commit()
    feed_id = feed.id
    first_url = (
        "https://bad.example.net/first" if failure == "rejection" else "https://example.com/first"
    )
    respx.get(feed.url).respond(
        200,
        content=rss(
            ("Tinubu attends the first national conference", first_url, "first"),
            ("Tinubu attends another economic conference", "https://example.com/second", "second"),
        ),
        headers={"etag": '"new"'},
    )
    if failure == "classify":
        classify = pipeline.classify_entry
        attempts = 0

        def fail_first(*args: object, **kwargs: object) -> ClassificationResult:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("sensitive failure text")
            return classify(*args, **kwargs)

        monkeypatch.setattr(pipeline, "classify_entry", fail_first)
    elif failure == "save":
        classify = pipeline.classify_entry
        attempts = 0

        def bad_first(*args: object, **kwargs: object) -> ClassificationResult:
            nonlocal attempts
            attempts += 1
            selected = classify(*args, **kwargs)
            return (
                replace(selected, tags=(TagAssignment(999999, "alias_match"),))
                if attempts == 1
                else selected
            )

        monkeypatch.setattr(pipeline, "classify_entry", bad_first)
    else:

        def fail_rejection(*args: object, **kwargs: object) -> None:
            raise RuntimeError("sensitive failure text")

        monkeypatch.setattr(pipeline, "record_rejection", fail_rejection)
    result = pipeline.run_pipeline(feed_id)
    assert result.status == "error"
    assert (
        result.items_seen,
        result.items_new,
        result.items_failed,
        result.items_duplicate,
        result.items_rejected,
    ) == (2, 1, 1, 0, 0)
    assert db.session.execute(db.select(Article.guid)).scalars().all() == ["second"]
    assert db.session.execute(db.select(func.count(RejectedItem.id))).scalar_one() == 0
    run = db.session.execute(db.select(FetchRun)).scalar_one()
    assert (run.status, run.items_seen, run.items_new, run.error) == (
        "error",
        2,
        1,
        "entry_failures:1",
    )
    db.session.refresh(feed)
    assert feed.etag == '"old"' and feed.consecutive_failures == 1
    assert (feed.next_fetch_at - run.started_at).total_seconds() == feed.fetch_interval_seconds * 2
    events = [r for r in caplog.records if r.message == "pipeline_entry_failed"]
    assert len(events) == 1 and events[0].stage == (
        "record_rejection" if failure == "rejection" else failure
    )
    assert "sensitive failure text" not in caplog.text
    assert len(scene) == 1


@respx.mock
def test_stage7_outage_does_not_fail_pipeline(
    scene: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    feed = create_feed(
        default_category=create_category(slug="politics"), approval_status="approved"
    )
    db.session.commit()
    respx.get(feed.url).respond(
        200,
        content=rss(
            (
                "Tinubu meets CBN governor in Abuja",
                "https://example.com/outage",
                "outage",
            )
        ),
    )

    def fail(*args: object) -> None:
        raise RuntimeError("Redis unavailable")

    monkeypatch.setattr(cache, "bump_versions", fail)
    result = pipeline.run_pipeline(feed.id)
    assert result.status == "ok" and result.items_new == 1
    assert db.session.execute(db.select(func.count(Article.id))).scalar_one() == 1


@pytest.mark.parametrize("late", [False, True])
def test_url_duplicate_merges_manual_links_and_recovers_uniqueness_race(
    scene: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
    late: bool,
) -> None:
    old = create_category(slug="old")
    new = create_category(slug="new")
    manual = create_category(slug="manual")
    tag = create_tag(slug="editorial")
    feed = create_feed(default_category=old)
    second_feed = create_feed(publisher=feed.publisher, default_category=new)
    db.session.commit()
    value = _make_entry("https://example.com/shared")
    original = articles.save_article(value, feed, fetched_at=NOW).article
    original_id, cluster_id = original.id, original.story_cluster_id
    db.session.add(ArticleCategory(article_id=original_id, category_id=manual.id, source="manual"))
    db.session.add(ArticleTag(article_id=original_id, tag_id=tag.id, source="manual"))
    db.session.commit()
    lookup = articles._existing_article
    if late:

        def miss(value: object, feed_id: int, *, constraint: str | None = None) -> Article | None:
            return None if constraint is None else lookup(value, feed_id, constraint=constraint)

        monkeypatch.setattr(articles, "_existing_article", miss)
    selected = ClassificationResult(
        categories=(CategoryAssignment(new.id, "feed"), CategoryAssignment(manual.id, "keyword")),
        tags=(TagAssignment(tag.id, "alias_match"),),
        unmapped_labels=("novel label",),
    )
    result = articles.save_article(value, second_feed, classification=selected, fetched_at=NOW)
    assert not result.saved and result.metadata_updated and result.article.id == original_id
    assert result.article.story_cluster_id == cluster_id
    links = dict(
        db.session.execute(db.select(ArticleCategory.category_id, ArticleCategory.source)).all()
    )
    assert links == {old.id: "feed", new.id: "feed", manual.id: "manual"}
    assert db.session.execute(db.select(ArticleTag.source)).scalar_one() == "manual"
    assert db.session.execute(db.select(func.count(StoryCluster.id))).scalar_one() == 1
    assert len(scene) == 2 and f"category:{new.slug}" in scene[-1]
    assert db.session.execute(db.select(func.count(UnmappedLabelObservation.id))).scalar_one() == 1
    monkeypatch.setattr(articles, "_existing_article", lookup)
    before = row_counts()
    replay = articles.save_article(value, second_feed, classification=selected, fetched_at=NOW)
    assert not replay.metadata_updated and row_counts() == before and len(scene) == 2


@respx.mock
def test_url_duplicate_pipeline_classifies_and_preserves_manual_provenance(
    scene: list[tuple[str, ...]],
) -> None:
    old = create_category(slug="old")
    new = create_category(slug="new")
    keyword = create_category(slug="economy", keywords=["economy"], sort_order=-1)
    manual = create_category(slug="editorial")
    first = create_feed(default_category=old, approval_status="approved")
    second = create_feed(
        publisher=first.publisher, default_category=new, approval_status="approved"
    )
    db.session.commit()
    url = "https://example.com/shared-pipeline"
    respx.get(first.url).respond(
        200, content=rss(("Tinubu attends a national conference", url, "first"))
    )
    assert pipeline.run_pipeline(first.id).items_new == 1
    original = db.session.execute(db.select(Article)).scalar_one()
    tinubu_id = db.session.execute(
        db.select(TagAlias.tag_id).where(TagAlias.alias == "tinubu")
    ).scalar_one()
    link = db.session.get(ArticleTag, (original.id, tinubu_id))
    link.source = "manual"
    db.session.add(ArticleCategory(article_id=original.id, category_id=manual.id, source="manual"))
    db.session.commit()
    respx.get(second.url).respond(
        200,
        content=rss(
            (
                "Tinubu meets CBN governor about the economy",
                url,
                "second",
            )
        ),
    )
    result = pipeline.run_pipeline(second.id)
    assert result.items_duplicate == 1 and result.items_new == result.items_failed == 0
    assert set(db.session.execute(db.select(ArticleCategory.category_id)).scalars()) == {
        old.id,
        new.id,
        keyword.id,
        manual.id,
    }
    assert db.session.get(ArticleTag, (original.id, tinubu_id)).source == "manual"
    assert db.session.execute(db.select(func.count(ArticleTag.tag_id))).scalar_one() == 3
    assert len(scene) == 2
    assert {
        "category:old",
        "category:new",
        "category:economy",
        "category:editorial",
        "tag:cbn",
    } <= set(scene[-1])
    before = row_counts()
    pipeline.run_pipeline(second.id)
    assert row_counts() == before and len(scene) == 2


@respx.mock
def test_held_entry_is_saved_and_reviewed_without_joining_public_story(
    scene: list[tuple[str, ...]],
) -> None:
    feed = create_feed(
        default_category=create_category(slug="politics"), approval_status="approved"
    )
    db.session.commit()
    respx.get(feed.url).respond(
        200,
        content=rss(
            ("Tinubu meets CBN governor in Abuja", "https://example.com/normal", "normal"),
            ("Sponsored Tinubu meets CBN governor in Abuja", "https://example.com/held", "held"),
        ),
    )
    result = pipeline.run_pipeline(feed.id)
    assert result.items_new == 2 and result.items_failed == 0
    held = db.session.execute(db.select(Article).where(Article.guid == "held")).scalar_one()
    cluster = db.session.get(StoryCluster, held.story_cluster_id)
    assert held.visibility == "held" and cluster.article_count == cluster.publisher_count == 0
    assert cluster.lead_article_id is None
    review = db.session.execute(
        db.select(ReviewItem).where(
            ReviewItem.type == "article_flag",
            ReviewItem.entity_type == "article",
            ReviewItem.entity_id == held.id,
        )
    ).scalar_one()
    assert "sponsored_suspect" in review.details["flags"]
    assert len(scene) == 2


@respx.mock
def test_parse_failure_uses_backoff_and_auto_disable_repairs_public_story(
    scene: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    feed = create_feed(
        default_category=create_category(slug="politics"), approval_status="approved"
    )
    db.session.commit()
    respx.get(feed.url).respond(
        200,
        content=rss(
            (
                "Tinubu meets CBN governor in Abuja",
                "https://example.com/parse",
                "parse",
            )
        ),
    )
    assert pipeline.run_pipeline(feed.id).items_new == 1
    cluster_id = db.session.execute(db.select(Article.story_cluster_id)).scalar_one()
    feed.consecutive_failures = 19
    db.session.commit()

    def fail(*args: object, **kwargs: object) -> list[object]:
        raise ValueError("sensitive parse payload")

    monkeypatch.setattr(pipeline, "parse_source", fail)
    result = pipeline.run_pipeline(feed.id)
    assert result.status == "error" and result.error == "parse_failed:ValueError"
    db.session.refresh(feed)
    assert not feed.is_active and feed.consecutive_failures == 20
    db.session.expire_all()
    cluster = db.session.get(StoryCluster, cluster_id)
    assert cluster.article_count == cluster.publisher_count == cluster.score == 0
    assert cluster.lead_article_id is None and len(scene) == 2


@pytest.mark.parametrize("skip", ["missing", "inactive-feed", "inactive-publisher", "unapproved"])
@respx.mock
def test_unapproved_or_inactive_sources_do_not_start_fetch(
    scene: list[tuple[str, ...]],
    skip: str,
) -> None:
    feed = create_feed(approval_status="approved")
    if skip == "inactive-feed":
        feed.is_active = False
    elif skip == "inactive-publisher":
        feed.publisher.is_active = False
    elif skip == "unapproved":
        feed.approval_status = "pending"
    db.session.commit()
    result = pipeline.run_pipeline(999999 if skip == "missing" else feed.id)
    assert result.status == "skipped" and not respx.calls
    assert db.session.execute(db.select(func.count(FetchRun.id))).scalar_one() == 0
    assert scene == []


@respx.mock
def test_content_duplicate_retains_level3_skip_rule(
    scene: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    feed = create_feed(
        default_category=create_category(slug="politics"), approval_status="approved"
    )
    db.session.commit()
    title = "Tinubu meets CBN governor in Abuja"
    route = respx.get(feed.url).respond(
        200, content=rss((title, "https://example.com/original", "first"))
    )
    assert pipeline.run_pipeline(feed.id).items_new == 1
    before = row_counts()
    route.respond(200, content=rss((title, "https://example.com/new-slug", "new-guid")))

    def unexpected(*args: object, **kwargs: object) -> None:
        raise AssertionError("Level 3 should stop before classification")

    monkeypatch.setattr(pipeline, "classify_entry", unexpected)
    replay = pipeline.run_pipeline(feed.id)
    assert replay.status == "ok" and replay.items_duplicate == 1 and replay.items_failed == 0
    assert row_counts() == before and len(scene) == 1
