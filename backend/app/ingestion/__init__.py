"""The seven-stage ingestion pipeline (architecture.md §7)."""

from app.ingestion.pipeline import PipelineResult, compute_backoff_delay, run_pipeline
from app.ingestion.retention import RetentionResult, prune_expired_data
from app.ingestion.scheduler import fetch_feed_with_lock, get_due_feed_ids
from app.ingestion.sources import (
    NewsSitemapSourceAdapter,
    RawEntry,
    RSSSourceAdapter,
    SourceAdapter,
    get_adapter,
)
from app.ingestion.stages import (
    HOLD_FLAGS,
    DedupResult,
    FetchResult,
    Rejection,
    ValidatedEntry,
    check_duplicate,
    classify_entry,
    fetch_source,
    is_domain_allowed,
    normalise_title,
    parse_source,
    save_article,
    validate_entry,
)

__all__ = [
    "HOLD_FLAGS",
    "DedupResult",
    "FetchResult",
    "NewsSitemapSourceAdapter",
    "PipelineResult",
    "RSSSourceAdapter",
    "RawEntry",
    "Rejection",
    "RetentionResult",
    "SourceAdapter",
    "ValidatedEntry",
    "check_duplicate",
    "classify_entry",
    "compute_backoff_delay",
    "fetch_feed_with_lock",
    "fetch_source",
    "get_adapter",
    "get_due_feed_ids",
    "is_domain_allowed",
    "normalise_title",
    "parse_source",
    "prune_expired_data",
    "run_pipeline",
    "save_article",
    "validate_entry",
]
