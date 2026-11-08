"""Pipeline stage functions."""

from app.ingestion.stages.classify import classify_entry
from app.ingestion.stages.dedup import DedupResult, check_duplicate
from app.ingestion.stages.fetch import FetchResult, fetch_source
from app.ingestion.stages.parse import parse_source
from app.ingestion.stages.refresh import prepare_refresh
from app.ingestion.stages.save import save_article
from app.ingestion.stages.validate import (
    HOLD_FLAGS,
    Rejection,
    ValidatedEntry,
    is_domain_allowed,
    normalise_title,
    validate_entry,
)

__all__ = [
    "HOLD_FLAGS",
    "DedupResult",
    "FetchResult",
    "Rejection",
    "ValidatedEntry",
    "check_duplicate",
    "classify_entry",
    "fetch_source",
    "is_domain_allowed",
    "normalise_title",
    "parse_source",
    "prepare_refresh",
    "save_article",
    "validate_entry",
]
