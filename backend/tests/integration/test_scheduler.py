"""Integration tests for feed scheduler and distributed locking against PostgreSQL and Redis."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.extensions import db, redis_client
from app.ingestion.scheduler import fetch_feed_with_lock, get_due_feed_ids
from tests.factories import create_category, create_feed, create_publisher

pytestmark = [pytest.mark.integration]


def test_get_due_feed_ids_query(integration_app: object, clean_database: None) -> None:
    now = datetime.now(UTC)
    cat = create_category(slug="news", name="News")
    pub = create_publisher(
        slug="guardian",
        name="Guardian",
        website_url="https://guardian.ng",
        allowed_domains=["guardian.ng"],
    )

    # 1. Due: past next_fetch_at
    f_past = create_feed(
        publisher=pub,
        url="https://guardian.ng/past.xml",
        default_category=cat,
        approval_status="approved",
        is_active=True,
        next_fetch_at=now - timedelta(minutes=5),
    )
    # 2. Due: null next_fetch_at
    f_null = create_feed(
        publisher=pub,
        url="https://guardian.ng/null.xml",
        default_category=cat,
        approval_status="approved",
        is_active=True,
        next_fetch_at=None,
    )
    # 3. Not due: future next_fetch_at
    f_future = create_feed(
        publisher=pub,
        url="https://guardian.ng/future.xml",
        default_category=cat,
        approval_status="approved",
        is_active=True,
        next_fetch_at=now + timedelta(minutes=15),
    )
    # 4. Not due: inactive
    f_inactive = create_feed(
        publisher=pub,
        url="https://guardian.ng/inactive.xml",
        default_category=cat,
        approval_status="approved",
        is_active=False,
        next_fetch_at=now - timedelta(minutes=5),
    )
    # 5. Not due: pending approval
    f_pending = create_feed(
        publisher=pub,
        url="https://guardian.ng/pending.xml",
        default_category=cat,
        approval_status="pending",
        is_active=True,
        next_fetch_at=now - timedelta(minutes=5),
    )
    # 6. Not due: publisher is inactive
    pub_inactive = create_publisher(
        slug="inactive-pub",
        name="Inactive Pub",
        website_url="https://inactive.ng",
        allowed_domains=["inactive.ng"],
        is_active=False,
    )
    f_inactive_pub = create_feed(
        publisher=pub_inactive,
        url="https://inactive.ng/feed.xml",
        default_category=cat,
        approval_status="approved",
        is_active=True,
        next_fetch_at=now - timedelta(minutes=5),
    )
    db.session.commit()

    due_ids = get_due_feed_ids(reference_time=now)

    assert f_past.id in due_ids
    assert f_null.id in due_ids
    assert f_future.id not in due_ids
    assert f_inactive.id not in due_ids
    assert f_pending.id not in due_ids
    assert f_inactive_pub.id not in due_ids


def test_fetch_feed_with_lock_respects_existing_redis_lock(
    integration_app: object, clean_database: None
) -> None:
    feed_id = 9999
    lock_key = f"feed_lock:{feed_id}"

    # Pre-acquire the lock in Redis to simulate another worker holding it
    redis_client.client.set(lock_key, "held_by_worker_1", nx=True, ex=60)
    try:
        result = fetch_feed_with_lock(feed_id)
        assert result.status == "skipped"
        assert "locked by another worker" in (result.error or "")
    finally:
        redis_client.client.delete(lock_key)
