"""Real PostgreSQL assignment, rollback, review, and independent-session races."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event, Lock
from time import monotonic

import pytest
from flask import Flask
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.entries import CategoryAssignment, ClassificationResult, TagAssignment, ValidatedEntry
from app.extensions import db
from app.models.articles import Article, ArticleCategory, ArticleFlag, ArticleTag
from app.models.categories import UnmappedLabelObservation
from app.models.media import Image
from app.models.publishers import Feed
from app.models.reviews import ReviewItem
from app.models.stories import ClusterDecision, StoryCluster
from app.services import articles, stories
from app.services.clustering import ClusterProposal, ScoredCandidate
from app.services.reviews import canonical_pair, suggest_cluster
from tests.factories import create_category, create_feed, create_publisher, create_tag

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 5, 12, tzinfo=UTC)
TITLE = "President meets central bank governor in Abuja"


@dataclass(frozen=True)
class Scene:
    feeds: tuple[int, ...]
    category: int
    tags: tuple[int, ...]

    def classification(self) -> ClassificationResult:
        return ClassificationResult(
            categories=(CategoryAssignment(self.category, "feed"),),
            tags=tuple(TagAssignment(tag, "alias_match") for tag in self.tags),
        )


@pytest.fixture
def scene(integration_app: Flask, clean_database: None) -> Scene:
    category = create_category(slug="politics")
    feeds = tuple(
        create_feed(
            publisher=create_publisher(slug=slug),
            default_category=category,
            approval_status="approved",
        ).id
        for slug in ("punch", "vanguard", "channels")
    )
    result = Scene(feeds, category.id, tuple(create_tag().id for _ in range(2)))
    db.session.commit()
    return result


def entry(key: str, *, title: str = TITLE, **changes: object) -> ValidatedEntry:
    url = f"https://example.com/{key}"
    value = ValidatedEntry(
        url,
        url,
        hashlib.sha256(url.encode()).hexdigest(),
        hashlib.sha256(title.encode()).hexdigest(),
        title,
        title.lower(),
        "Coverage summary",
        NOW,
        key,
        None,
        None,
    )
    return replace(value, **changes)


def save(scene: Scene, key: str, feed_index: int = 0, **changes: object) -> Article:
    result = articles.save_article(
        entry(key, **changes),
        db.session.get(Feed, scene.feeds[feed_index]),
        classification=scene.classification(),
        fetched_at=NOW,
    )
    assert result.saved and result.article is not None
    return result.article


def counts() -> tuple[int, ...]:
    return tuple(
        db.session.execute(select(func.count()).select_from(model)).scalar_one()
        for model in (
            Article,
            StoryCluster,
            Image,
            ArticleCategory,
            ArticleTag,
            ArticleFlag,
            ReviewItem,
            UnmappedLabelObservation,
        )
    )


def test_three_outlets_join_one_story_and_unrelated_coverage_stays_separate(scene: Scene) -> None:
    first = save(scene, "first", 0)
    cluster_id = first.story_cluster_id
    second = save(scene, "second", 1)
    third = save(scene, "third", 2)
    assert {cluster_id, second.story_cluster_id, third.story_cluster_id} == {cluster_id}
    cluster = db.session.get(StoryCluster, cluster_id)
    assert (cluster.article_count, cluster.publisher_count) == (3, 3)
    assert cluster.score == pytest.approx(3**0.8)
    assert cluster.lead_article_id == first.id
    unrelated = articles.save_article(
        entry("unrelated", title="Zoologists discover penguin colony beneath Antarctic glacier"),
        db.session.get(Feed, scene.feeds[0]),
        classification=ClassificationResult(
            categories=(CategoryAssignment(scene.category, "feed"),)
        ),
        fetched_at=NOW,
    )
    assert unrelated.article.story_cluster_id != cluster_id
    assert db.session.execute(select(func.count(StoryCluster.id))).scalar_one() == 2


def test_links_manual_provenance_flags_and_bounded_daily_observations(scene: Scene) -> None:
    category = create_category(slug="business")
    db.session.commit()
    selected = replace(
        scene.classification(),
        categories=(
            CategoryAssignment(scene.category, "feed"),
            CategoryAssignment(scene.category, "manual"),
            CategoryAssignment(category.id, "keyword"),
        ),
        tags=(TagAssignment(scene.tags[0], "alias_match"), TagAssignment(scene.tags[0], "manual")),
        flags=("uncategorised", "spam_suspect"),
        unmapped_labels=(" Novel Label! ", "novel label", "x" * 150, " "),
    )
    value = entry("classified", flags=["uncategorised", "spam_suspect"])
    result = articles.save_article(
        value, db.session.get(Feed, scene.feeds[0]), classification=selected, fetched_at=NOW
    )
    article = result.article
    assert article.visibility == "held"
    categories = dict(
        db.session.execute(
            select(ArticleCategory.category_id, ArticleCategory.source).where(
                ArticleCategory.article_id == article.id
            )
        ).all()
    )
    assert categories == {scene.category: "manual", category.id: "keyword"}
    assert db.session.execute(
        select(ArticleTag.source).where(ArticleTag.article_id == article.id)
    ).scalars().all() == ["manual"]
    assert set(db.session.execute(select(ArticleFlag.flag)).scalars()) == {
        "uncategorised",
        "spam_suspect",
    }
    observations = db.session.execute(select(UnmappedLabelObservation)).scalars().all()
    assert {o.source_label_normalised for o in observations} == {"novel label", "x" * 100}
    assert all(o.observed_day == NOW.date() and o.sample_title == TITLE for o in observations)
    review = db.session.execute(select(ReviewItem)).scalar_one()
    assert review.type == "article_flag" and review.priority == 1
    before = counts()
    replay = articles.save_article(
        value, db.session.get(Feed, scene.feeds[0]), classification=selected, fetched_at=NOW
    )
    assert not replay.saved and replay.article.id == article.id
    assert counts() == before


@pytest.mark.parametrize("excluded", ["entry-hold", "classification-hold", "feed", "publisher"])
def test_ineligible_article_keeps_isolated_zero_public_aggregates(
    scene: Scene, excluded: str
) -> None:
    public = save(scene, "public")
    selected = scene.classification()
    value = entry("ineligible")
    feed = db.session.get(Feed, scene.feeds[1])
    if excluded == "entry-hold":
        value = replace(value, flags=["sponsored_suspect"])
    elif excluded == "classification-hold":
        selected = replace(selected, flags=("spam_suspect",))
    elif excluded == "feed":
        feed.is_active = False
    else:
        feed.publisher.is_active = False
    db.session.commit()
    result = articles.save_article(value, feed, classification=selected, fetched_at=NOW)
    cluster = db.session.get(StoryCluster, result.article.story_cluster_id)
    assert cluster.id != public.story_cluster_id
    assert (cluster.article_count, cluster.publisher_count, cluster.score) == (0, 0, 0)
    assert cluster.lead_article_id is None and cluster.primary_category_id is None


@pytest.mark.parametrize("duplicate_key", ["url", "guid"])
def test_duplicates_leave_no_images_clusters_or_links(scene: Scene, duplicate_key: str) -> None:
    original = save(scene, "duplicate", image_url="https://example.com/shared.jpg")
    value = entry("duplicate") if duplicate_key == "url" else entry("changed-url", guid="duplicate")
    value = replace(
        value, image_url="https://example.com/must-not-register.jpg", flags=["spam_suspect"]
    )
    before = counts()
    result = articles.save_article(
        value,
        db.session.get(Feed, scene.feeds[0]),
        classification=scene.classification(),
        fetched_at=NOW,
    )
    assert not result.saved and result.article.id == original.id
    assert counts() == before


@pytest.mark.parametrize("duplicate_key", ["url", "guid"])
def test_database_unique_collision_recovers_only_matching_article(
    scene: Scene,
    monkeypatch: pytest.MonkeyPatch,
    duplicate_key: str,
) -> None:
    original = save(scene, "late-duplicate")
    existing_lookup = articles._existing_article

    def miss_precheck(
        value: ValidatedEntry, feed_id: int, *, constraint: str | None = None
    ) -> Article | None:
        if constraint is None:
            return None
        return existing_lookup(value, feed_id, constraint=constraint)

    monkeypatch.setattr(articles, "_existing_article", miss_precheck)
    value = (
        entry("late-duplicate", guid="different-guid")
        if duplicate_key == "url"
        else entry("late-new-url", guid="late-duplicate")
    )
    value = replace(value, image_url="https://example.com/late-rollback.jpg")
    before = counts()
    result = articles.save_article(
        value,
        db.session.get(Feed, scene.feeds[0]),
        classification=scene.classification(),
        fetched_at=NOW,
    )
    assert not result.saved and result.article.id == original.id
    assert counts() == before


def test_unexpected_image_unique_violation_is_not_a_duplicate(
    scene: Scene,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = save(scene, "image-collision", image_url="https://example.com/collision.jpg")
    image = db.session.get(Image, original.image_id)
    image_hash = image.source_url_hash
    before = counts()

    def broken_registration(source_url: str | None) -> int | None:
        db.session.add(Image(source_url=source_url, source_url_hash=image_hash, status="pending"))
        db.session.flush()
        return None

    with monkeypatch.context() as patch:
        patch.setattr(articles, "_register_image", broken_registration)
        with pytest.raises(IntegrityError):
            save(scene, "not-an-article-duplicate", 1, image_url="https://example.com/other.jpg")
    assert counts() == before
    assert save(scene, "image-recovery", 1).story_cluster_id == original.story_cluster_id


@pytest.mark.parametrize("failure", ["after-links", "after-reviews", "integrity", "commit"])
def test_failure_rolls_back_all_entry_writes_and_session_recovers(
    scene: Scene,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    first = save(scene, "surviving")
    before = counts()
    value = entry("fails", image_url="https://example.com/rollback.jpg", flags=["uncategorised"])
    selected = replace(scene.classification(), unmapped_labels=("unknown",))
    with monkeypatch.context() as patch:
        if failure == "after-links":

            def fail(cluster_id: int, *, reference_time: datetime) -> StoryCluster:
                raise RuntimeError("injected aggregate failure")

            patch.setattr(stories, "recompute_cluster", fail)
            error = RuntimeError
        elif failure == "after-reviews":
            record_reviews = stories.record_assignment_reviews

            def fail_after_reviews(assignment: stories.StoryAssignment) -> None:
                record_reviews(assignment)
                raise RuntimeError("injected failure after aggregate and review writes")

            patch.setattr(stories, "record_assignment_reviews", fail_after_reviews)
            error = RuntimeError
        elif failure == "commit":

            def fail_commit() -> None:
                raise RuntimeError("injected outer commit failure")

            patch.setattr(db.session, "commit", fail_commit)
            error = RuntimeError
        else:
            selected = replace(selected, tags=(TagAssignment(999999, "manual"),))
            error = IntegrityError
        with pytest.raises(error):
            articles.save_article(
                value, db.session.get(Feed, scene.feeds[1]), classification=selected, fetched_at=NOW
            )
    assert counts() == before
    db.session.expire_all()
    assert db.session.get(StoryCluster, first.story_cluster_id).article_count == 1
    assert save(scene, "after-failure", 1).story_cluster_id == first.story_cluster_id


def test_shared_pending_image_is_reused(scene: Scene) -> None:
    first = save(scene, "image-one", image_url="https://example.com/shared.jpg")
    second = save(scene, "image-two", 1, image_url="https://example.com/shared.jpg")
    assert first.image_id == second.image_id
    assert db.session.execute(select(func.count(Image.id))).scalar_one() == 1
    assert db.session.get(Image, first.image_id).status == "pending"


def test_locked_membership_and_manual_lead_survive_metadata_repair(scene: Scene) -> None:
    first = save(scene, "quality-lead", image_url="https://example.com/lead.jpg")
    second = save(scene, "manual-lead", 1)
    cluster_id = first.story_cluster_id
    cluster = db.session.get(StoryCluster, cluster_id)
    cluster.is_locked, cluster.lead_article_id = True, second.id
    db.session.commit()
    third = save(scene, "new-singleton", 2)
    assert third.story_cluster_id != cluster_id
    stories.acquire_assignment_lock()
    repaired = stories.recompute_cluster(cluster_id, reference_time=NOW)
    assert repaired.lead_article_id == second.id and repaired.article_count == 2
    second.visibility = "hidden"
    db.session.flush()
    repaired = stories.recompute_cluster(cluster_id, reference_time=NOW)
    assert repaired.lead_article_id == first.id and repaired.article_count == 1
    first.duplicate_of_id = second.id
    db.session.flush()
    repaired = stories.recompute_cluster(cluster_id, reference_time=NOW)
    assert repaired.is_locked and repaired.article_count == repaired.publisher_count == 0
    assert repaired.lead_article_id is None and repaired.primary_category_id is None
    assert first.story_cluster_id == second.story_cluster_id == cluster_id


def test_category_and_lead_ties_are_deterministic(scene: Scene) -> None:
    business = create_category(slug="business", sort_order=0)
    db.session.commit()
    selected = replace(
        scene.classification(),
        categories=(
            CategoryAssignment(scene.category, "feed"),
            CategoryAssignment(business.id, "keyword"),
        ),
    )
    a = articles.save_article(
        entry("tie-a", summary="   "),
        db.session.get(Feed, scene.feeds[0]),
        classification=selected,
        fetched_at=NOW,
    ).article
    b = articles.save_article(
        entry("tie-b", summary="Substantive summary"),
        db.session.get(Feed, scene.feeds[1]),
        classification=selected,
        fetched_at=NOW,
    ).article
    cluster = db.session.get(StoryCluster, a.story_cluster_id)
    assert b.story_cluster_id == cluster.id
    assert cluster.primary_category_id == business.id
    assert cluster.lead_article_id == b.id
    b.summary = ""
    db.session.flush()
    stories.acquire_assignment_lock()
    assert stories.recompute_cluster(cluster.id, reference_time=NOW).lead_article_id == a.id


def test_suggestions_are_idempotent_and_respect_distinct_decisions(scene: Scene) -> None:
    target = save(scene, "target")
    other = articles.save_article(
        entry("isolated"), db.session.get(Feed, scene.feeds[1]), fetched_at=NOW
    ).article
    a, b = canonical_pair(target.story_cluster_id, other.story_cluster_id)
    item_id = suggest_cluster(other.story_cluster_id, target.story_cluster_id, 0.27)
    assert suggest_cluster(other.story_cluster_id, target.story_cluster_id, 0.28) == item_id
    review = db.session.get(ReviewItem, item_id)
    db.session.refresh(review)
    assert review.details["cluster_a_id"] == a and review.details["cluster_b_id"] == b
    assert review.details["score"] == 0.28
    review.status = "dismissed"
    db.session.flush()
    new_id = suggest_cluster(other.story_cluster_id, target.story_cluster_id, 0.27)
    assert new_id != item_id
    db.session.add(ClusterDecision(cluster_a_id=b, cluster_b_id=a, decision="distinct"))
    db.session.flush()
    assert suggest_cluster(other.story_cluster_id, target.story_cluster_id, 0.29) is None


def test_grey_zone_review_is_saved_with_article(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = save(scene, "target-grey")
    candidate = ScoredCandidate(target.id, target.story_cluster_id, 0.45, 0, 0.27)
    monkeypatch.setattr(
        stories,
        "propose_for_entry",
        lambda *args, **kwargs: ClusterProposal("suggest", candidate, 1),
    )
    created = save(scene, "grey-new", 1)
    assert created.story_cluster_id != target.story_cluster_id
    review = db.session.execute(
        select(ReviewItem).where(ReviewItem.type == "cluster_suggestion")
    ).scalar_one()
    assert review.entity_id == created.story_cluster_id


@pytest.mark.parametrize("changed", ["locked", "held"])
def test_join_proposal_is_rechecked_before_assignment(
    scene: Scene,
    monkeypatch: pytest.MonkeyPatch,
    changed: str,
) -> None:
    target = save(scene, "recheck-target")
    best = ScoredCandidate(target.id, target.story_cluster_id, 1, 1, 1)
    if changed == "locked":
        target.story_cluster.is_locked = True
    else:
        target.visibility = "held"
    db.session.commit()
    monkeypatch.setattr(
        stories, "propose_for_entry", lambda *args, **kwargs: ClusterProposal("join", best, 1)
    )
    article = save(scene, "safe-fallback", 1)
    assert article.story_cluster_id != target.story_cluster_id


@pytest.mark.parametrize("reason", ["count", "span"])
def test_large_cluster_review_is_bounded_and_idempotent(scene: Scene, reason: str) -> None:
    cluster_id = None
    for index in range(17 if reason == "count" else 4):
        published = NOW + timedelta(hours=index * 24) if reason == "span" else NOW
        # Distinct reports about the same event, not identical content duplicates.
        article = save(
            scene,
            f"large-{index}",
            index % 3,
            title=f"{TITLE} update {index}",
            published_at=published,
        )
        cluster_id = cluster_id or article.story_cluster_id
        assert article.story_cluster_id == cluster_id
        below_bound = index < 15 if reason == "count" else index < 3
        if below_bound:
            assert (
                db.session.execute(
                    select(ReviewItem.id).where(ReviewItem.type == "large_cluster")
                ).first()
                is None
            )
    cluster = db.session.get(StoryCluster, cluster_id)
    assert cluster.publisher_count == 3
    reviews = (
        db.session.execute(select(ReviewItem).where(ReviewItem.type == "large_cluster"))
        .scalars()
        .all()
    )
    assert len(reviews) == 1 and reviews[0].entity_id == cluster_id
    assert set(reviews[0].details) == {"article_count", "span_hours"}


@pytest.mark.parametrize("same_article", [False, True])
def test_two_independent_connections_serialize_assignment(
    integration_app: Flask,
    scene: Scene,
    monkeypatch: pytest.MonkeyPatch,
    same_article: bool,
) -> None:
    barrier = Barrier(2, timeout=30)
    first_has_lock, release_first, second_requested = Event(), Event(), Event()
    order_lock = Lock()
    lock_calls = 0
    pids: set[int] = set()
    roles: dict[str, int] = {}
    acquire = stories.acquire_assignment_lock

    def controlled_lock() -> None:
        nonlocal lock_calls
        pid = db.session.execute(select(func.pg_backend_pid())).scalar_one()
        with order_lock:
            lock_calls += 1
            first = lock_calls == 1
            roles["first" if first else "second"] = pid
        if not first:
            if not first_has_lock.wait(30):
                raise TimeoutError("first writer did not acquire its database lock")
            second_requested.set()
        acquire()
        if first:
            first_has_lock.set()
            if not release_first.wait(30):
                raise TimeoutError("test did not release the first writer")

    monkeypatch.setattr(stories, "acquire_assignment_lock", controlled_lock)

    def worker(index: int) -> tuple[bool, int, int]:
        with integration_app.app_context():
            try:
                db.session.execute(text("SET LOCAL lock_timeout = '30s'"))
                pid = db.session.execute(select(func.pg_backend_pid())).scalar_one()
                with order_lock:
                    pids.add(pid)
                feed = db.session.get(Feed, scene.feeds[0 if same_article else index])
                barrier.wait()
                result = articles.save_article(
                    entry(
                        "racing" if same_article else f"race-{index}",
                        image_url="https://example.com/race.jpg",
                    ),
                    feed,
                    classification=scene.classification(),
                    fetched_at=NOW,
                )
                assert result.article is not None
                return result.saved, result.article.id, result.article.story_cluster_id
            finally:
                db.session.remove()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        try:
            assert first_has_lock.wait(30)
            assert second_requested.wait(30)
            deadline = monotonic() + 15
            with db.engine.connect() as observer:
                # Poll actual server lock state, bounded by a deadline; no sleeps
                # or assumptions about scheduler timing establish the race.
                while monotonic() < deadline:
                    blocked_by = observer.execute(
                        select(func.pg_blocking_pids(roles["second"]))
                    ).scalar_one()
                    if roles["first"] in blocked_by:
                        break
                else:
                    pytest.fail("second writer never blocked on the assignment lock")
        finally:
            release_first.set()
        results = [future.result(timeout=45) for future in futures]
    assert len(pids) == 2
    assert len({result[2] for result in results}) == 1
    assert sum(result[0] for result in results) == (1 if same_article else 2)
    cluster = db.session.get(StoryCluster, results[0][2])
    assert cluster.article_count == cluster.publisher_count == (1 if same_article else 2)
    assert counts()[:3] == (1 if same_article else 2, 1, 1)
