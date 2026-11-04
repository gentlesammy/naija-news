"""Publisher and feed domain services.

Owns queries and operations on publishers and feeds per architecture.md §5.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.extensions import db
from app.models.publishers import Feed, FetchRun, Publisher

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedFailureInfo:
    """Diagnostic detail of a failing or disabled feed."""

    feed_id: int
    publisher_name: str
    is_active: bool
    consecutive_failures: int
    last_error: str | None


@dataclass(frozen=True)
class FeedStatusSummary:
    """Aggregated health overview of all registered feeds."""

    total_feeds: int
    active_feeds: int
    approved_feeds: int
    total_runs_24h: int
    success_rate_24h: float
    failing_feeds: list[FeedFailureInfo]


def get_due_feed_ids(*, reference_time: datetime | None = None) -> list[int]:
    """Retrieve IDs of active, approved feeds for active publishers that are due for fetching."""
    now = reference_time or datetime.now(UTC)

    query = (
        db.select(Feed.id)
        .join(Feed.publisher)
        .where(
            Feed.is_active.is_(True),
            Publisher.is_active.is_(True),
            Feed.approval_status == "approved",
            (Feed.next_fetch_at.is_(None) | (Feed.next_fetch_at <= now)),
        )
        .order_by(Feed.next_fetch_at.asc().nulls_first())
    )

    feed_ids: list[int] = list(db.session.execute(query).scalars().all())
    logger.info("scheduled_due_feeds_checked", extra={"count": len(feed_ids)})
    return feed_ids


def get_feed_status_summary(*, reference_time: datetime | None = None) -> FeedStatusSummary:
    """Summarise feed counts, 24-hour success rates, and failing feeds."""
    now = reference_time or datetime.now(UTC)
    since_24h = now - timedelta(hours=24)

    total_feeds = db.session.execute(db.select(db.func.count(Feed.id))).scalar_one()
    active_feeds = db.session.execute(
        db.select(db.func.count(Feed.id)).where(Feed.is_active.is_(True))
    ).scalar_one()
    approved_feeds = db.session.execute(
        db.select(db.func.count(Feed.id)).where(Feed.approval_status == "approved")
    ).scalar_one()

    runs_24h = db.session.execute(
        db.select(FetchRun.status, db.func.count(FetchRun.id))
        .where(FetchRun.started_at >= since_24h)
        .group_by(FetchRun.status)
    ).all()
    run_counts = dict(runs_24h)
    total_runs = sum(run_counts.values())
    success_runs = run_counts.get("ok", 0) + run_counts.get("not_modified", 0)
    success_rate = (success_runs / total_runs * 100) if total_runs > 0 else 100.0

    failing_rows = (
        db.session.execute(
            db.select(Feed)
            .where((Feed.consecutive_failures > 0) | (~Feed.is_active))
            .order_by(Feed.consecutive_failures.desc())
        )
        .scalars()
        .all()
    )

    failing_list = [
        FeedFailureInfo(
            feed_id=f.id,
            publisher_name=f.publisher.name,
            is_active=f.is_active,
            consecutive_failures=f.consecutive_failures,
            last_error=f.last_error,
        )
        for f in failing_rows
    ]

    return FeedStatusSummary(
        total_feeds=total_feeds,
        active_feeds=active_feeds,
        approved_feeds=approved_feeds,
        total_runs_24h=total_runs,
        success_rate_24h=success_rate,
        failing_feeds=failing_list,
    )
