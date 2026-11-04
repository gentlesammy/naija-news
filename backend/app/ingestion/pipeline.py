"""Pipeline coordinator connecting Stages 1, 2, 3, 4, and 6.

Enforces execution ordering, audit tracking in fetch_runs and rejected_items,
and failure backoff logic per architecture.md §7.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.extensions import db
from app.ingestion.stages.dedup import check_duplicate
from app.ingestion.stages.fetch import fetch_source
from app.ingestion.stages.parse import parse_source
from app.ingestion.stages.save import save_article
from app.ingestion.stages.validate import Rejection, validate_entry
from app.models.publishers import Feed, FetchRun, RejectedItem

logger = logging.getLogger(__name__)

# Max backoff: 6 hours (21,600 seconds)
MAX_BACKOFF_SECONDS = 6 * 3600
# Feed auto-disabled after 20 consecutive failures
AUTO_DISABLE_FAILURES_THRESHOLD = 20


@dataclass(frozen=True)
class PipelineResult:
    """Summary of a feed ingestion pipeline execution."""

    status: str  # "ok" | "not_modified" | "error" | "skipped"
    items_seen: int = 0
    items_new: int = 0
    items_rejected: int = 0
    items_duplicate: int = 0
    error: str | None = None


def compute_backoff_delay(interval_seconds: int, failures: int) -> int:
    """Calculate exponential backoff delay capped at 6 hours: interval * 2^failures."""
    # 2^failures, capping failures at 10 to prevent overflow
    multiplier = 2 ** min(failures, 10)
    delay = interval_seconds * multiplier
    return int(min(delay, MAX_BACKOFF_SECONDS))


def run_pipeline(feed_id: int) -> PipelineResult:
    """Execute the ingestion pipeline for a single approved feed."""
    feed = db.session.execute(db.select(Feed).where(Feed.id == feed_id)).scalars().first()
    if feed is None:
        logger.error("pipeline_feed_not_found", extra={"feed_id": feed_id})
        return PipelineResult(status="skipped", error=f"Feed {feed_id} not found")

    if not feed.is_active:
        logger.info("pipeline_feed_inactive", extra={"feed_id": feed_id})
        return PipelineResult(status="skipped", error="Feed is inactive")

    if not feed.publisher.is_active:
        logger.info(
            "pipeline_publisher_inactive",
            extra={"feed_id": feed_id, "publisher_id": feed.publisher_id},
        )
        return PipelineResult(status="skipped", error="Publisher is inactive")

    if feed.approval_status != "approved":
        logger.warning(
            "pipeline_feed_unapproved",
            extra={"feed_id": feed_id, "approval_status": feed.approval_status},
        )
        return PipelineResult(
            status="skipped",
            error=f"Feed is not approved (status: {feed.approval_status})",
        )

    started_at = datetime.now(UTC)
    fetch_run = FetchRun(
        feed_id=feed.id,
        started_at=started_at,
        status="running",
        items_seen=0,
        items_new=0,
    )
    db.session.add(fetch_run)
    db.session.commit()

    # --- Stage 1: Fetch ---
    fetch_res = fetch_source(
        feed.url,
        etag=feed.etag,
        last_modified=feed.last_modified,
    )

    now = datetime.now(UTC)

    # Handle 304 Not Modified
    if fetch_res.is_not_modified:
        fetch_run.status = "not_modified"
        fetch_run.http_status = 304
        fetch_run.finished_at = now
        feed.consecutive_failures = 0
        feed.last_error = None
        feed.last_fetched_at = started_at
        feed.next_fetch_at = started_at + timedelta(seconds=feed.fetch_interval_seconds)
        db.session.commit()
        logger.info("pipeline_feed_not_modified", extra={"feed_id": feed.id})
        return PipelineResult(status="not_modified")

    # Handle Fetch Failure
    if not fetch_res.is_success:
        fetch_run.status = "error"
        fetch_run.http_status = fetch_res.http_status
        fetch_run.error = fetch_res.error
        fetch_run.finished_at = now

        feed.consecutive_failures += 1
        feed.last_error = fetch_res.error

        delay = compute_backoff_delay(feed.fetch_interval_seconds, feed.consecutive_failures)
        feed.next_fetch_at = started_at + timedelta(seconds=delay)

        if feed.consecutive_failures >= AUTO_DISABLE_FAILURES_THRESHOLD:
            feed.is_active = False
            logger.error(
                "feed_auto_disabled_consecutive_failures",
                extra={"feed_id": feed.id, "failures": feed.consecutive_failures},
            )

        db.session.commit()
        return PipelineResult(status="error", error=fetch_res.error)

    # --- Stage 2: Parse ---
    try:
        raw_entries = parse_source(
            feed.source_type,
            fetch_res.content,
            feed_url=feed.url,
        )
    except Exception as exc:
        fetch_run.status = "error"
        fetch_run.http_status = fetch_res.http_status
        fetch_run.error = f"Parse failure: {exc}"
        fetch_run.finished_at = datetime.now(UTC)

        feed.consecutive_failures += 1
        feed.last_error = fetch_run.error
        delay = compute_backoff_delay(feed.fetch_interval_seconds, feed.consecutive_failures)
        feed.next_fetch_at = started_at + timedelta(seconds=delay)
        db.session.commit()
        return PipelineResult(status="error", error=fetch_run.error)

    items_seen = 0
    items_new = 0
    items_rejected = 0
    items_duplicate = 0

    # --- Stages 3, 4, 6: Processing entries with failure isolation ---
    for raw in raw_entries:
        items_seen += 1

        # Stage 3: Normalise and validate
        val_res = validate_entry(raw, publisher=feed.publisher, fetched_at=started_at)
        if isinstance(val_res, Rejection):
            rejected_item = RejectedItem(
                feed_id=feed.id,
                fetch_run_id=fetch_run.id,
                reason=val_res.reason,
                raw_url=val_res.raw_url,
                raw_title=val_res.raw_title,
            )
            db.session.add(rejected_item)
            db.session.commit()
            items_rejected += 1
            continue

        # Stage 4: Check existing / deduplication
        dedup_res = check_duplicate(val_res, feed=feed)
        if dedup_res.is_duplicate:
            db.session.commit()
            items_duplicate += 1
            continue

        # Stage 6: Save article
        save_res = save_article(val_res, feed=feed, fetched_at=started_at)
        if save_res.saved:
            items_new += 1
        else:
            items_duplicate += 1

    # --- Finalize Pipeline Run ---
    completed_at = datetime.now(UTC)
    fetch_run.status = "ok"
    fetch_run.http_status = fetch_res.http_status or 200
    fetch_run.items_seen = items_seen
    fetch_run.items_new = items_new
    fetch_run.finished_at = completed_at

    feed.consecutive_failures = 0
    feed.last_error = None
    feed.etag = fetch_res.etag
    feed.last_modified = fetch_res.last_modified
    feed.last_fetched_at = started_at
    feed.next_fetch_at = started_at + timedelta(seconds=feed.fetch_interval_seconds)

    db.session.commit()

    logger.info(
        "pipeline_completed_successfully",
        extra={
            "feed_id": feed.id,
            "items_seen": items_seen,
            "items_new": items_new,
            "items_rejected": items_rejected,
            "items_duplicate": items_duplicate,
        },
    )

    return PipelineResult(
        status="ok",
        items_seen=items_seen,
        items_new=items_new,
        items_rejected=items_rejected,
        items_duplicate=items_duplicate,
    )
