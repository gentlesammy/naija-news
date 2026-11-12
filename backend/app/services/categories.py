"""Read-only category selection with deterministic mapping and keyword rules."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, or_

from app.core.entries import CategoryAssignment
from app.core.text import contains_phrase, normalise_text
from app.errors import Conflict, NotFound
from app.extensions import db
from app.models.categories import Category, CategoryMapping


@dataclass(frozen=True)
class CategoryRule:
    category_id: int
    slug: str
    sort_order: int = 0
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class CategoryMappingRule:
    scope: str
    scope_id: int | None
    label: str
    category_id: int | None
    is_ignored: bool = False


@dataclass(frozen=True)
class CategoryResolution:
    categories: tuple[CategoryAssignment, ...]
    flags: tuple[str, ...] = ()
    unmapped_labels: tuple[str, ...] = ()


def select_categories(
    title: str,
    feed_labels: Sequence[str],
    *,
    feed_id: int,
    publisher_id: int,
    default_category_id: int | None,
    categories: Sequence[CategoryRule],
    mappings: Sequence[CategoryMappingRule],
    existing_categories: Sequence[CategoryAssignment] = (),
) -> CategoryResolution:
    """Pure selection: two automatic categories plus preserved manual links.

    Mapping precedence is applied per label, including explicit ignored labels.
    All labels are considered for unmapped observations, even after filling the
    category slots. No link is persisted or removed by classification.
    """
    ordered = sorted(categories, key=lambda c: (c.sort_order, c.slug, c.category_id))
    by_id = {c.category_id: c for c in ordered}
    by_slug = {normalise_text(c.slug): c.category_id for c in ordered}
    mapped: dict[tuple[int, str], CategoryMappingRule] = {}
    for mapping in mappings:
        if mapping.scope == "feed" and mapping.scope_id == feed_id:
            rank = 0
        elif mapping.scope == "publisher" and mapping.scope_id == publisher_id:
            rank = 1
        elif mapping.scope == "global" and mapping.scope_id is None:
            rank = 2
        else:
            continue
        key = (rank, normalise_text(mapping.label))
        if key in mapped and mapped[key] != mapping:
            raise Conflict("Multiple category mappings normalize to the same scoped label.")
        mapped[key] = mapping

    selected: dict[int, CategoryAssignment] = {}
    if default_category_id is not None:
        if default_category_id not in by_id:
            raise NotFound("The feed's default category no longer exists.")
        selected[default_category_id] = CategoryAssignment(default_category_id, "feed")

    mapped_ids: set[int] = set()
    unmapped: list[str] = []
    labels = sorted({normalise_text(label) for label in feed_labels} - {""})
    for label in labels:
        selected_mapping = next(
            (mapped[(rank, label)] for rank in range(3) if (rank, label) in mapped), None
        )
        if selected_mapping is not None:
            if selected_mapping.is_ignored:
                continue
            category_id = selected_mapping.category_id
            if category_id not in by_id:
                raise NotFound("A category mapping has no available target category.")
        else:
            category_id = by_slug.get(label)
            if category_id is None:
                unmapped.append(label)
                continue
        # Membership above narrows availability, but category_id may be optional
        # in the ignored-mapping value type; an ignored row already returned.
        if category_id is not None:
            mapped_ids.add(category_id)

    for category in ordered:
        if len(selected) >= 2:
            break
        if category.category_id in mapped_ids:
            selected.setdefault(
                category.category_id, CategoryAssignment(category.category_id, "feed")
            )

    normalised_title = normalise_text(title)
    for category in ordered:
        if len(selected) >= 2:
            break
        if any(
            contains_phrase(normalised_title, normalise_text(word)) for word in category.keywords
        ):
            selected.setdefault(
                category.category_id, CategoryAssignment(category.category_id, "keyword")
            )

    top_stories_id = by_slug.get("top stories")
    if not selected:
        if top_stories_id is None:
            raise NotFound("Top Stories category is missing; run flask seed.")
        selected[top_stories_id] = CategoryAssignment(top_stories_id, "feed")

    for assignment in sorted(existing_categories, key=lambda c: c.category_id):
        if assignment.source == "manual":
            selected[assignment.category_id] = assignment
    flags = ("uncategorised",) if set(selected) == {top_stories_id} else ()
    return CategoryResolution(tuple(selected.values()), flags, tuple(unmapped))


def resolve_categories(
    title: str,
    feed_labels: Sequence[str],
    *,
    feed_id: int,
    publisher_id: int,
    default_category_id: int | None,
    existing_categories: Sequence[CategoryAssignment] = (),
) -> CategoryResolution:
    """Load rules in two queries, with no commits, writes, or implicit autoflush."""
    with db.session.no_autoflush:
        category_rows = db.session.execute(db.select(Category)).scalars().all()
        mapping_rows = (
            db.session.execute(
                db.select(CategoryMapping).where(
                    or_(
                        and_(CategoryMapping.scope == "feed", CategoryMapping.scope_id == feed_id),
                        and_(
                            CategoryMapping.scope == "publisher",
                            CategoryMapping.scope_id == publisher_id,
                        ),
                        and_(CategoryMapping.scope == "global", CategoryMapping.scope_id.is_(None)),
                    )
                )
            )
            .scalars()
            .all()
        )
        return select_categories(
            title,
            feed_labels,
            feed_id=feed_id,
            publisher_id=publisher_id,
            default_category_id=default_category_id,
            categories=tuple(
                CategoryRule(c.id, c.slug, c.sort_order, tuple(c.keywords)) for c in category_rows
            ),
            mappings=tuple(
                CategoryMappingRule(
                    m.scope, m.scope_id, m.source_label_normalised, m.category_id, m.is_ignored
                )
                for m in mapping_rows
            ),
            existing_categories=existing_categories,
        )


def list_public_categories(**query: Any) -> dict[str, Any]:
    from app.services.public_cache import read_public
    from app.services.public_reference import list_reference

    return read_public("v1.categories.list", lambda: list_reference("categories", **query), **query)
