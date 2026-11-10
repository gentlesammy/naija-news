"""Stable reference discovery backed by immutable, bounded ID snapshots."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal
from typing import cast as typing_cast

from flask import current_app
from redis.exceptions import RedisError
from sqlalchemy import BigInteger, cast, func, select
from sqlalchemy.dialects.postgresql import ARRAY

from app.core.cache import read_versions
from app.core.pagination import Cursor, cursor_binding, decode_cursor, encode_cursor
from app.core.snapshots import (
    MAX_SNAPSHOT_BYTES,
    MAX_SNAPSHOT_ITEMS,
    Snapshot,
    SnapshotUnavailable,
    find_snapshot,
    load_snapshot,
    store_snapshot,
)
from app.errors import InvalidCursor, ValidationFailed
from app.extensions import db
from app.models.categories import Category
from app.models.publishers import Publisher
from app.models.tags import Tag
from app.services.public_queries import CategoryView, PublisherView, TagView

ReferenceKind = Literal["categories", "tags", "publishers"]


def list_reference(
    resource: ReferenceKind,
    *,
    limit: int = 20,
    cursor: str | None = None,
    kind: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValidationFailed("Limit must be from 1 to 100.")
    if resource != "tags" and (kind is not None or q is not None):
        raise ValidationFailed("Only tag discovery accepts kind or q.")
    now = datetime.now(UTC)
    models: dict[ReferenceKind, type[Category] | type[Tag] | type[Publisher]] = {
        "categories": Category,
        "tags": Tag,
        "publishers": Publisher,
    }
    model = models[resource]
    policy = "category_order" if resource == "categories" else "name_asc"
    filters = {key: value for key, value in {"kind": kind, "q": q}.items() if value is not None}
    endpoint = f"v1.{resource}.list"
    binding = cursor_binding(endpoint, policy, filters)
    options: dict[str, Any] = {
        "endpoint": endpoint,
        "sort": policy,
        "filters": filters,
        "secret": current_app.config["SECRET_KEY"],
        "now": now,
        "version": 2,
    }
    continuation = decode_cursor(cursor, **options) if cursor is not None else None
    # The query always rechecks current activation and literal filter membership.
    # Reference resources have different scalar result shapes, fixed by the enum.
    positions_query: Any
    if resource == "categories":
        positions_query = select(Category.sort_order, Category.slug, Category.id)
    else:
        positions_query = select(
            func.lower(model.name).collate("C"), model.slug.collate("C"), model.id
        )
    if resource == "tags":
        positions_query = positions_query.where(Tag.is_active.is_(True))
        if kind is not None:
            positions_query = positions_query.where(Tag.kind == kind)
        if q is not None:
            # Case-insensitive substring matching, with literal SQL wildcards.
            literal = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            positions_query = positions_query.where(Tag.name.ilike(f"%{literal}%", escape="\\"))
    elif resource == "publishers":
        positions_query = positions_query.where(Publisher.is_active.is_(True))
    positions_query = positions_query.order_by(*positions_query.selected_columns)
    with db.session.no_autoflush:
        snapshot: Snapshot | None = None
        start = 0
        if continuation is not None:
            if continuation.snapshot_id is None:
                raise InvalidCursor("Missing reference snapshot; restart pagination.")
            snapshot = load_snapshot(continuation.snapshot_id, binding, now=now)
            if continuation.expires_at != snapshot.expires_at:
                raise InvalidCursor("Snapshot lifetime mismatch.")
            try:
                start = snapshot.positions.index(continuation.position) + 1
            except ValueError as exc:
                raise InvalidCursor("Position does not belong to this snapshot.") from exc
        else:
            try:
                for _ in range(2):
                    before = read_versions([resource]).identity
                    reuse = hashlib.sha256(
                        json.dumps([binding, before, int(now.timestamp()) // 5]).encode()
                    ).hexdigest()
                    snapshot = find_snapshot(reuse, binding)
                    if snapshot is not None:
                        if read_versions([resource]).identity == before:
                            break
                        snapshot = None
                        continue
                    positions: list[tuple[str | int, ...]] = []
                    encoded_size = 256  # Reserve the fixed snapshot envelope.
                    result = db.session.execute(
                        positions_query.limit(MAX_SNAPSHOT_ITEMS + 1).execution_options(
                            yield_per=500
                        )
                    )
                    try:
                        for row in result:
                            position = typing_cast(tuple[str | int, ...], tuple(row))
                            encoded_size += (
                                len(json.dumps(position, separators=(",", ":")).encode()) + 1
                            )
                            if (
                                len(positions) >= MAX_SNAPSHOT_ITEMS
                                or encoded_size > MAX_SNAPSHOT_BYTES
                            ):
                                raise SnapshotUnavailable(
                                    "Reference snapshot exceeds its capacity."
                                )
                            positions.append(position)
                    finally:
                        result.close()
                    if read_versions([resource]).identity != before:
                        continue
                    snapshot = store_snapshot(reuse, binding, positions, now=now)
                    break
            except RedisError as exc:
                raise SnapshotUnavailable(
                    "Reference discovery requires the snapshot store."
                ) from exc
            if snapshot is None:
                raise SnapshotUnavailable("Metadata changed during capture; retry shortly.")
        remaining = snapshot.positions[start:]
        if not remaining:
            return {"data": (), "meta": {"next_cursor": None, "has_more": False}}
        # One bound array and WITH ORDINALITY let SQL skip inactive/deleted rows
        # and fill the page, without per-ID queries or materializing every object.
        ordered = (
            func.unnest(cast([p[-1] for p in remaining], ARRAY(BigInteger)))
            .table_valued("id", with_ordinality="ordinal")
            .render_derived()
            .alias("snapshot_ids")
        )
        query = (
            positions_query.order_by(None)
            .with_only_columns(
                model.id,
                model.slug,
                model.name,
                ordered.c.ordinal,
            )
            .select_from(model)
            .join(ordered, ordered.c.id == model.id)
            .order_by(ordered.c.ordinal)
        )
        if resource == "tags":
            query = query.add_columns(Tag.kind)
        elif resource == "publishers":
            query = query.add_columns(Publisher.website_url)
        rows = db.session.execute(query.limit(limit + 1)).all()
        page = rows[:limit]
        more = len(rows) > limit
        next_cursor = None
        if more:
            last_position = remaining[page[-1].ordinal - 1]
            next_cursor = encode_cursor(
                Cursor(last_position, snapshot.expires_at, snapshot.id), **options
            )
        if resource == "tags":
            data: tuple[CategoryView, ...] = tuple(
                TagView(r.id, r.slug, r.name, r.kind) for r in page
            )
        elif resource == "publishers":
            data = tuple(PublisherView(r.id, r.slug, r.name, r.website_url) for r in page)
        else:
            data = tuple(CategoryView(r.id, r.slug, r.name) for r in page)
        return {"data": data, "meta": {"next_cursor": next_cursor, "has_more": more}}
