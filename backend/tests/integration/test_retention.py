"""Integration tests for data retention pruning against PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from freezegun import freeze_time

from app.extensions import db
from app.ingestion.retention import prune_expired_data
from app.models.articles import Article
from app.models.publishers import FetchRun, RejectedItem
from app.models.stories import StoryCluster
from tests.factories import (
    create_article,
    create_feed,
    create_fetch_run,
    create_publisher,
    create_rejected_item,
    create_story_cluster,
)

pytestmark = [pytest.mark.integration]


def test_retention_prunes_expired_articles_and_orphan_clusters(
    integration_app: object, clean_database: None
) -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    pub = create_publisher()
    feed = create_feed(publisher=pub)

    # Cluster 1: only has an expired article (>180 days) -> both should be pruned
    c1 = create_story_cluster()
    art1_expired = create_article(
        publisher=pub,
        feed=feed,
        story_cluster=c1,
        published_at=now - timedelta(days=185),
    )

    # Cluster 2: has one live article (<180 days) and one expired article -> cluster stays
    c2 = create_story_cluster()
    art2_live = create_article(
        publisher=pub,
        feed=feed,
        story_cluster=c2,
        published_at=now - timedelta(days=10),
    )
    art3_expired = create_article(
        publisher=pub,
        feed=feed,
        story_cluster=c2,
        published_at=now - timedelta(days=200),
    )
    db.session.commit()

    art1_id = art1_expired.id
    art2_id = art2_live.id
    art3_id = art3_expired.id
    c1_id = c1.id
    c2_id = c2.id

    result = prune_expired_data(reference_time=now, dry_run=False)

    assert result.articles_pruned == 2
    assert result.clusters_pruned == 1

    # Verify database state
    remaining_article_ids = set(db.session.execute(db.select(Article.id)).scalars().all())
    assert remaining_article_ids == {art2_id}
    assert art1_id not in remaining_article_ids
    assert art3_id not in remaining_article_ids

    remaining_cluster_ids = set(db.session.execute(db.select(StoryCluster.id)).scalars().all())
    assert c2_id in remaining_cluster_ids
    assert c1_id not in remaining_cluster_ids


def test_retention_reports_retired_images_as_zero(
    integration_app: object, clean_database: None
) -> None:
    assert prune_expired_data(dry_run=True).images_pruned == 0
    assert prune_expired_data().images_pruned == 0


def test_retention_prunes_old_logs(integration_app: object, clean_database: None) -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    feed = create_feed()

    # Fetch runs: 1 old (>30d), 1 fresh
    fr_old = create_fetch_run(feed=feed, started_at=now - timedelta(days=35))
    fr_fresh = create_fetch_run(feed=feed, started_at=now - timedelta(days=5))

    # Rejected items: 1 old (>30d), 1 fresh
    rej_old = create_rejected_item(feed=feed, created_at=now - timedelta(days=40))
    rej_fresh = create_rejected_item(feed=feed, created_at=now - timedelta(days=2))
    db.session.commit()

    fr_old_id = fr_old.id
    fr_fresh_id = fr_fresh.id
    rej_old_id = rej_old.id
    rej_fresh_id = rej_fresh.id

    result = prune_expired_data(reference_time=now, dry_run=False)

    assert result.fetch_runs_pruned == 1
    assert result.rejected_items_pruned == 1

    remaining_runs = set(db.session.execute(db.select(FetchRun.id)).scalars().all())
    assert remaining_runs == {fr_fresh_id}
    assert fr_old_id not in remaining_runs

    remaining_rej = set(db.session.execute(db.select(RejectedItem.id)).scalars().all())
    assert remaining_rej == {rej_fresh_id}
    assert rej_old_id not in remaining_rej


def test_retention_dry_run_leaves_database_untouched(
    integration_app: object, clean_database: None
) -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    feed = create_feed()

    c = create_story_cluster()
    art = create_article(
        feed=feed,
        story_cluster=c,
        published_at=now - timedelta(days=190),
    )
    fr = create_fetch_run(feed=feed, started_at=now - timedelta(days=45))
    rej = create_rejected_item(feed=feed, created_at=now - timedelta(days=45))
    db.session.commit()

    c_id = c.id
    art_id = art.id
    fr_id = fr.id
    rej_id = rej.id

    result = prune_expired_data(reference_time=now, dry_run=True)

    assert result.dry_run is True
    assert result.articles_pruned == 1
    assert result.clusters_pruned == 1
    assert result.fetch_runs_pruned == 1
    assert result.rejected_items_pruned == 1

    # Database was NOT mutated
    assert db.session.get(Article, art_id) is not None
    assert db.session.get(StoryCluster, c_id) is not None
    assert db.session.get(FetchRun, fr_id) is not None
    assert db.session.get(RejectedItem, rej_id) is not None


@freeze_time("2026-11-01 03:00:00")
def test_retention_with_freezegun(integration_app: object, clean_database: None) -> None:
    """Per architecture.md: retention job tested with frozen time."""
    frozen_now = datetime.now(UTC)
    feed = create_feed()

    art_old = create_article(feed=feed, published_at=frozen_now - timedelta(days=181))
    art_new = create_article(feed=feed, published_at=frozen_now - timedelta(days=179))
    db.session.commit()

    art_old_id = art_old.id
    art_new_id = art_new.id

    # Call without passing reference_time to verify freeze_time is honored
    result = prune_expired_data(dry_run=False)

    assert result.articles_pruned == 1
    assert db.session.get(Article, art_old_id) is None
    assert db.session.get(Article, art_new_id) is not None
