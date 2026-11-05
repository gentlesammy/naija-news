"""Ingestion stage 5: read-only classification of a normalized entry."""

from collections.abc import Sequence

from app.core.entries import CategoryAssignment, ClassificationResult, TagAssignment, ValidatedEntry
from app.services.categories import resolve_categories
from app.services.tags import match_tags


def classify_entry(
    entry: ValidatedEntry,
    *,
    feed_id: int,
    publisher_id: int,
    default_category_id: int | None = None,
    existing_categories: Sequence[CategoryAssignment] = (),
    existing_tags: Sequence[TagAssignment] = (),
) -> ClassificationResult:
    """Return proposed links, extra flags, and observations; do not persist.

    The input deliberately has no source-type field. Existing manual assignments
    can be supplied when classifying a duplicate or reclassifying an article.
    """
    categories = resolve_categories(
        entry.title,
        entry.feed_categories,
        feed_id=feed_id,
        publisher_id=publisher_id,
        default_category_id=default_category_id,
        existing_categories=existing_categories,
    )
    tags = match_tags(entry.title, entry.summary, existing_tags=existing_tags)
    return ClassificationResult(
        categories.categories, tags, categories.flags, categories.unmapped_labels
    )
