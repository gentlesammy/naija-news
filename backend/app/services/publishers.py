"""Publisher and feed domain services.

Owns queries and operations on publishers and feeds per architecture.md §5.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.cache import invalidate_after_commit
from app.errors import Conflict
from app.extensions import db
from app.models.articles import Article
from app.models.publishers import Feed, FetchRun, Publisher, RejectedItem
from app.services.cache_scopes import cluster_scopes
from app.services.stories import acquire_assignment_lock, recompute_cluster

logger = logging.getLogger(__name__)
MAX_BACKOFF_SECONDS = 6 * 3600
AUTO_DISABLE_FAILURES_THRESHOLD = 20


def compute_backoff_delay(interval_seconds: int, failures: int) -> int:
    return int(min(interval_seconds * 2 ** min(failures, 10), MAX_BACKOFF_SECONDS))


def load_ingestion_feed(feed_id: int) -> Feed | None:
    return db.session.get(Feed, feed_id)


def start_fetch_run(feed_id: int, started_at: datetime) -> int:
    try:
        run = FetchRun(
            feed_id=feed_id, started_at=started_at, status="running", items_seen=0, items_new=0
        )
        db.session.add(run)
        db.session.flush()
        run_id = run.id
        db.session.commit()
        return run_id
    except Exception:
        db.session.rollback()
        raise


def record_rejection(
    feed_id: int,
    run_id: int,
    *,
    reason: str,
    raw_url: str | None,
    raw_title: str | None,
) -> None:
    try:
        db.session.add(
            RejectedItem(
                feed_id=feed_id,
                fetch_run_id=run_id,
                reason=reason[:64],
                raw_url=raw_url[:2000] if raw_url else None,
                raw_title=raw_title[:500] if raw_title else None,
            )
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def discard_ingestion_entry() -> None:
    """Discard read/classification state after a failed entry; no rejection is invented."""
    db.session.rollback()


def finish_fetch_run(
    feed_id: int,
    run_id: int,
    *,
    status: str,
    http_status: int | None,
    items_seen: int = 0,
    items_new: int = 0,
    error: str | None = None,
    etag: str | None = None,
    last_modified: str | None = None,
) -> None:
    """Own feed/run state and backoff; failed entries retain prior validators for retry."""
    try:
        # Auto-disable changes eligibility: lock before feed rows, as saves do.
        acquire_assignment_lock()
        feed = db.session.execute(
            db.select(Feed)
            .where(Feed.id == feed_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one()
        run = db.session.get(FetchRun, run_id)
        if run is None or run.feed_id != feed_id:
            raise Conflict("Fetch run does not belong to feed.")
        run.status, run.http_status = status, http_status
        run.items_seen, run.items_new = items_seen, items_new
        run.finished_at = datetime.now(UTC)
        run.error = error
        if status == "error":
            feed.consecutive_failures += 1
            feed.last_error = error
            delay = compute_backoff_delay(feed.fetch_interval_seconds, feed.consecutive_failures)
            if feed.consecutive_failures >= AUTO_DISABLE_FAILURES_THRESHOLD and feed.is_active:
                cluster_ids = list(
                    db.session.execute(
                        db.select(Article.story_cluster_id)
                        .where(Article.feed_id == feed_id)
                        .distinct()
                    ).scalars()
                )
                scopes: set[str] = set()
                for cluster_id in cluster_ids:
                    scopes.update(cluster_scopes(cluster_id))
                feed.is_active = False
                db.session.flush()
                for cluster_id in cluster_ids:
                    recompute_cluster(cluster_id, reference_time=run.finished_at)
                if scopes:
                    invalidate_after_commit(scopes)
                logger.error("feed_auto_disabled_consecutive_failures", extra={"feed_id": feed_id})
        else:
            feed.consecutive_failures = 0
            feed.last_error = None
            feed.last_fetched_at = run.started_at
            delay = feed.fetch_interval_seconds
            if status == "ok":
                feed.etag, feed.last_modified = etag, last_modified
        feed.next_fetch_at = run.started_at + timedelta(seconds=delay)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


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


def list_public_publishers(**query: Any) -> dict[str, Any]:
    if "q" in query:
        from app.services.publisher_search import list_publisher_query

        return list_publisher_query(**query, _cache=True)

    from app.services.public_cache import read_public
    from app.services.public_reference import list_reference

    return read_public("v1.publishers.list", lambda: list_reference("publishers", **query), **query)


def get_public_publisher_detail(slug: str) -> dict[str, Any]:
    from app.services.public_cache import read_public
    from app.services.public_queries import get_public_publisher

    return read_public(
        "v1.publishers.detail", lambda: {"data": get_public_publisher(slug), "meta": {}}, slug=slug
    )
