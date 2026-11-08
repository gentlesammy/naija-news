"""Seven ingestion stages; services own all database writes and transactions."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from app.ingestion.stages.classify import classify_entry
from app.ingestion.stages.dedup import check_duplicate
from app.ingestion.stages.fetch import fetch_source
from app.ingestion.stages.parse import parse_source
from app.ingestion.stages.refresh import prepare_refresh
from app.ingestion.stages.save import save_article
from app.ingestion.stages.validate import Rejection, validate_entry
from app.services.articles import existing_manual_assignments
from app.services.publishers import compute_backoff_delay as compute_backoff_delay
from app.services.publishers import (
    discard_ingestion_entry,
    finish_fetch_run,
    load_ingestion_feed,
    record_rejection,
    start_fetch_run,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineResult:
    status: str
    items_seen: int = 0
    items_new: int = 0
    items_rejected: int = 0
    items_duplicate: int = 0
    error: str | None = None
    items_failed: int = 0


def run_pipeline(feed_id: int) -> PipelineResult:
    feed = load_ingestion_feed(feed_id)
    if feed is None:
        return PipelineResult(status="skipped", error=f"Feed {feed_id} not found")
    if not feed.is_active:
        return PipelineResult(status="skipped", error="Feed is inactive")
    if not feed.publisher.is_active:
        return PipelineResult(status="skipped", error="Publisher is inactive")
    if feed.approval_status != "approved":
        return PipelineResult(status="skipped", error="Feed is not approved")

    started_at = datetime.now(UTC)
    run_id = start_fetch_run(feed_id, started_at)
    # Stage 1: Fetch; source types are confined to stage 2's adapter selection.
    fetched = fetch_source(feed.url, etag=feed.etag, last_modified=feed.last_modified)
    if fetched.is_not_modified:
        finish_fetch_run(feed_id, run_id, status="not_modified", http_status=304)
        return PipelineResult(status="not_modified")
    if not fetched.is_success:
        finish_fetch_run(
            feed_id, run_id, status="error", http_status=fetched.http_status, error=fetched.error
        )
        return PipelineResult(status="error", error=fetched.error)
    try:
        # Stage 2: Parse.
        entries = parse_source(feed.source_type, fetched.content, feed_url=feed.url)
    except Exception as exc:
        error: str | None = f"parse_failed:{type(exc).__name__}"
        discard_ingestion_entry()
        finish_fetch_run(
            feed_id, run_id, status="error", http_status=fetched.http_status, error=error
        )
        logger.warning(
            "pipeline_parse_failed", extra={"feed_id": feed_id, "error_type": type(exc).__name__}
        )
        return PipelineResult(status="error", error=error)

    seen = new = rejected = duplicates = failed = 0
    for raw in entries:
        seen += 1
        stage = "validate"
        try:
            # Stage 3: Only content rejections enter rejected_items.
            validated = validate_entry(raw, publisher=feed.publisher, fetched_at=started_at)
            if isinstance(validated, Rejection):
                stage = "record_rejection"
                record_rejection(
                    feed_id,
                    run_id,
                    reason=validated.reason,
                    raw_url=validated.raw_url,
                    raw_title=validated.raw_title,
                )
                rejected += 1
                continue
            stage = "dedup"
            duplicate = check_duplicate(validated, feed=feed)
            if duplicate.is_duplicate and duplicate.level in (1, 3):
                duplicates += 1
                continue
            stage = "classify"
            manual = (
                existing_manual_assignments(duplicate.existing_article.id)
                if duplicate.existing_article is not None
                else None
            )
            selected = classify_entry(
                validated,
                feed_id=feed_id,
                publisher_id=feed.publisher_id,
                default_category_id=feed.default_category_id,
                existing_categories=manual.categories if manual else (),
                existing_tags=manual.tags if manual else (),
            )
            stage = "save"
            # Stage 6 owns the commit; Stage 7 registers intent inside that same
            # transaction, with publication deferred until successful outer commit.
            saved = save_article(
                validated,
                feed=feed,
                classification=selected,
                fetched_at=started_at,
                register_refresh=prepare_refresh,
            )
            if saved.saved:
                new += 1
            else:
                duplicates += 1
        except Exception as exc:
            discard_ingestion_entry()
            failed += 1
            logger.warning(
                "pipeline_entry_failed",
                extra={
                    "feed_id": feed_id,
                    "fetch_run_id": run_id,
                    "entry_index": seen,
                    "stage": stage,
                    "error_type": type(exc).__name__,
                },
            )

    error = f"entry_failures:{failed}" if failed else None
    status = "error" if failed else "ok"
    finish_fetch_run(
        feed_id,
        run_id,
        status=status,
        http_status=fetched.http_status or 200,
        items_seen=seen,
        items_new=new,
        error=error,
        etag=fetched.etag,
        last_modified=fetched.last_modified,
    )
    logger.info(
        "pipeline_completed",
        extra={
            "feed_id": feed_id,
            "items_seen": seen,
            "items_new": new,
            "items_rejected": rejected,
            "items_duplicate": duplicates,
            "items_failed": failed,
            "status": status,
        },
    )
    return PipelineResult(
        status=status,
        items_seen=seen,
        items_new=new,
        items_rejected=rejected,
        items_duplicate=duplicates,
        items_failed=failed,
        error=error,
    )
