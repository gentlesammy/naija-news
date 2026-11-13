"""Bounded publisher autocomplete with frozen prefix/fuzzy mode and live membership."""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from flask import current_app
from redis.exceptions import RedisError
from sqlalchemy import Numeric, case, cast, func, select
from sqlalchemy.dialects.postgresql import REAL

from app.core.cache import read_versions
from app.core.http_cache import select_representation
from app.core.pagination import Cursor, cursor_binding, decode_cursor, encode_cursor
from app.core.response_cache import observe_snapshot
from app.core.search import NORMALIZATION_VERSION, query_identity
from app.core.snapshots import (
    MAX_SNAPSHOT_BYTES,
    MAX_SNAPSHOT_ITEMS,
    Snapshot,
    SnapshotChanged,
    SnapshotUnavailable,
    find_snapshot,
    load_snapshot,
    store_snapshot,
)
from app.errors import InvalidCursor, InvalidPublisherQuery, SearchUnavailable
from app.extensions import db
from app.models.publishers import Publisher
from app.schemas.publishers import PublisherSearchQuerySchema
from app.services.arrivals import read_state
from app.services.public_cache import read_ranked
from app.services.public_queries import PublisherView
from app.services.search import SearchBudget, SearchReader, search_read

ENDPOINT = "v1.publishers.query"
RANK_VERSION = "publisher_name_v1"
Mode = Literal["prefix", "fuzzy"]


def _now() -> datetime:
    return datetime.now(UTC)


def _name(value: Any) -> Any:
    # Must match c510001's GIN expression exactly, including collation placement.
    return func.lower(func.public.search_fold_v1(value).collate("C"))


def _membership(folded: str, mode: Mode) -> Any:
    name = _name(Publisher.name)
    if mode == "prefix":
        escaped = folded.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return name.like(escaped + "%", escape="\\")
    return name.op("OPERATOR(public.%)")(folded) & (
        # pg_trgm scores are float4. Compare at the same precision so exactly
        # 0.30 cannot pass by float4 -> float8 promotion of its binary value.
        func.public.similarity(name, folded) > cast(0.30, REAL)
    )


def _identity() -> str:
    try:
        return read_versions(("publishers",)).identity
    except (ValueError, TypeError, IndexError, OverflowError):
        raise RedisError("Publisher query identity unavailable.") from None


def _stable(before: str) -> None:
    if _identity() != before:
        raise SnapshotChanged("Publishers changed; restart the owning read.")


def _capture(
    reader: SearchReader, folded: str, binding: str, before: str, now: datetime
) -> Snapshot:
    reuse = hashlib.sha256(
        json.dumps([binding, before, int(now.timestamp()) // 5]).encode()
    ).hexdigest()
    existing = find_snapshot(reuse, binding)
    if existing is not None:
        _stable(before)
        return existing
    prefix_exists = db.session.execute(
        select(
            select(Publisher.id)
            .where(Publisher.is_active.is_(True), _membership(folded, "prefix"))
            .exists()
        )
    ).scalar_one()
    mode: Mode = "prefix" if prefix_exists or len(folded) < 3 else "fuzzy"
    name = _name(Publisher.name)
    priority = (
        case((name == folded, 0), else_=1)
        if mode == "prefix"
        else func.pg_catalog.round(cast(func.public.similarity(name, folded), Numeric), 6).desc()
    )
    query = (
        select(Publisher.id)
        .where(Publisher.is_active.is_(True), _membership(folded, mode))
        .order_by(priority, name, Publisher.slug.collate("C"), Publisher.id)
        .limit(MAX_SNAPSHOT_ITEMS + 1)
        .execution_options(yield_per=500)
    )
    positions: list[tuple[str | int, ...]] = []
    size = 256
    result = db.session.execute(query)
    try:
        while True:
            reader.refresh_timeout()
            rows = result.fetchmany(500)
            reader.check()
            if not rows:
                break
            for row in rows:
                position = (mode, row.id)
                size += len(json.dumps(position, separators=(",", ":")).encode()) + 1
                if len(positions) >= MAX_SNAPSHOT_ITEMS or size > MAX_SNAPSHOT_BYTES:
                    raise SnapshotUnavailable("Publisher query exceeds snapshot capacity.")
                positions.append(position)
    finally:
        result.close()
    _stable(before)
    reader.check()
    return store_snapshot(reuse, binding, positions, now=now)


def _mode(snapshot: Snapshot, folded: str, *, continuation: bool) -> Mode:
    if not snapshot.positions:
        return "prefix"  # No continuation or rows; the empty selection needs no mode.
    mode = snapshot.positions[0][0]
    if (
        mode not in {"prefix", "fuzzy"}
        or (mode == "fuzzy" and len(folded) < 3)
        or any(len(p) != 2 or p[0] != mode for p in snapshot.positions)
    ):
        if continuation:
            raise InvalidCursor("Corrupt publisher query snapshot; restart pagination.")
        raise SnapshotUnavailable("Corrupt publisher query snapshot; retry shortly.")
    return "prefix" if mode == "prefix" else "fuzzy"


def _materialize(
    reader: SearchReader, snapshot: Snapshot, folded: str, mode: Mode, start: int, limit: int
) -> tuple[tuple[PublisherView, ...], int | None]:
    found: list[tuple[int, PublisherView]] = []
    offset = start
    while offset < len(snapshot.positions) and len(found) <= limit:
        reader.check()
        ids = [p[-1] for p in snapshot.positions[offset : offset + 100]]
        rows = db.session.execute(
            select(Publisher.id, Publisher.slug, Publisher.name, Publisher.website_url).where(
                Publisher.id.in_(ids), Publisher.is_active.is_(True), _membership(folded, mode)
            )
        ).all()
        views = {r.id: PublisherView(r.id, r.slug, r.name, r.website_url) for r in rows}
        for ordinal, item_id in enumerate(ids, offset + 1):
            if item_id in views:
                found.append((ordinal, views[item_id]))
                if len(found) > limit:
                    break
        offset += len(ids)
    more = len(found) > limit
    return tuple(a for _, a in found[:limit]), found[limit - 1][0] if more else None


def list_publisher_query(
    *, q: str, limit: int = 20, cursor: str | None = None, _cache: bool = False
) -> dict[str, Any]:
    session = db.session()
    if session.in_transaction() or session.new or session.dirty or session.deleted:
        raise SearchUnavailable("Publisher query requires a clean owning read session.")
    arguments = PublisherSearchQuerySchema().load(
        {"q": q, "limit": limit, **({"cursor": cursor} if cursor is not None else {})}
    )
    q, limit = arguments["q"], arguments["limit"]
    budget = SearchBudget.start()
    for attempt in range(3):
        try:
            before = _identity()
            with search_read(budget=budget) as reader:
                folded = db.session.execute(select(_name(q))).scalar_one()
                if not isinstance(folded, str):
                    raise SearchUnavailable("Publisher normalization unavailable.")
                identity = query_identity(folded, error=InvalidPublisherQuery)
                generation = read_state().generation
                options: dict[str, Any] = {
                    "endpoint": ENDPOINT,
                    "sort": "snapshot_order",
                    "filters": {
                        "q": identity,
                        "generation": generation,
                        "rank": RANK_VERSION,
                        "normalization": NORMALIZATION_VERSION,
                    },
                    "secret": current_app.config["SECRET_KEY"],
                    "now": _now(),
                    "version": 2,
                }
                binding = cursor_binding(ENDPOINT, "snapshot_order", options["filters"])
                token = decode_cursor(cursor, **options) if cursor is not None else None
                start = 0
                snapshot = None
                if token is not None:
                    snapshot = load_snapshot(str(token.snapshot_id), binding, now=_now())
                    start = int(token.position[0])
                    if token.expires_at != snapshot.expires_at or not 1 <= start <= len(
                        snapshot.positions
                    ):
                        raise InvalidCursor("Publisher snapshot position/lifetime mismatch.")
                # Only an owning transaction may change this transaction-local setting.
                db.session.execute(
                    select(func.pg_catalog.set_config("pg_trgm.similarity_threshold", "0.30", True))
                )

                def check_snapshot(
                    selected: Snapshot,
                    folded: str = folded,
                    is_continuation: bool = token is not None,
                ) -> Mode:
                    return _mode(selected, folded, continuation=is_continuation)

                def materialize(
                    folded: str = folded,
                    binding: str = binding,
                    before: str = before,
                    options: dict[str, Any] = options,
                    start: int = start,
                    check_snapshot: Callable[[Snapshot], Mode] = check_snapshot,
                ) -> dict[str, Any]:
                    nonlocal snapshot
                    if snapshot is None:
                        snapshot = _capture(reader, folded, binding, before, options["now"])
                    mode = check_snapshot(snapshot)
                    data, boundary = _materialize(reader, snapshot, folded, mode, start, limit)
                    next_cursor = (
                        encode_cursor(
                            Cursor((boundary,), snapshot.expires_at, snapshot.id),
                            **(options | {"now": _now()}),
                        )
                        if boundary is not None
                        else None
                    )
                    if _cache:
                        observe_snapshot(snapshot)
                    return {
                        "data": data,
                        "meta": {
                            "next_cursor": next_cursor,
                            "has_more": boundary is not None,
                        },
                    }

                representation = None

                def check_identity(before: str = before) -> None:
                    _stable(before)

                if _cache:
                    body, representation, snapshot = read_ranked(
                        ENDPOINT,
                        options=options,
                        identity=before,
                        limit=limit,
                        cursor=cursor,
                        snapshot=snapshot,
                        check=check_identity,
                        check_snapshot=check_snapshot,
                        load=materialize,
                    )
                else:
                    body = materialize()
                _stable(before)
            with search_read(budget=budget):
                if read_state().generation != generation:
                    raise SnapshotChanged("Publisher query database generation changed.")
            _stable(before)
            budget.remaining_ms()
            finished = _now()
            if snapshot is None:
                raise SnapshotUnavailable("Publisher query snapshot missing.")
            if snapshot.expires_at <= finished:
                if cursor is not None:
                    raise InvalidCursor("Publisher query expired; restart pagination.")
                raise SnapshotUnavailable("Publisher query expired during capture.")
            if _cache:
                try:
                    if load_snapshot(snapshot.id, binding, now=finished) != snapshot:
                        raise InvalidCursor("Publisher snapshot changed.")
                except InvalidCursor:
                    if cursor is not None:
                        raise
                    raise SnapshotChanged(
                        "Publisher snapshot disappeared during response fill."
                    ) from None
                _stable(before)
                budget.remaining_ms()
                if representation is not None:
                    select_representation(representation)
            observe_snapshot(snapshot)
            return body
        except SnapshotChanged:
            if attempt == 2:
                raise SearchUnavailable("Publishers changed repeatedly; retry shortly.") from None
        except RedisError:
            if cursor is not None:
                raise InvalidCursor("Publisher snapshot unavailable; restart pagination.") from None
            raise SnapshotUnavailable("Publisher query snapshot store unavailable.") from None
    raise SearchUnavailable("Publisher query unavailable.")
