"""Frozen search ordering with fresh owning reads and bounded live page refill."""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from flask import current_app
from redis.exceptions import RedisError

from app.core import response_cache
from app.core.cache import read_versions
from app.core.http_cache import select_representation
from app.core.pagination import Cursor, cursor_binding, decode_cursor, encode_cursor
from app.core.response_cache import observe_snapshot
from app.core.search import NORMALIZATION_VERSION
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
from app.errors import InvalidCursor, SearchUnavailable
from app.extensions import db
from app.models.articles import Article
from app.schemas.search import SearchQuerySchema
from app.services.arrivals import read_state
from app.services.public_cache import read_ranked
from app.services.public_queries import ArticleView
from app.services.search import (
    RANK_VERSION,
    SearchBudget,
    SearchReader,
    SearchSpec,
    ranked_query,
    search_read,
)

SCOPES = ("global", "categories", "tags", "publishers")
ENDPOINT = "v1.search.list"


def _now() -> datetime:
    return datetime.now(UTC)


def _options(
    identity: str, generation: str, category: str | None, publisher: str | None
) -> dict[str, Any]:
    filters = {
        "q": identity,
        "generation": generation,
        "rank": RANK_VERSION,
        "normalization": NORMALIZATION_VERSION,
    }
    filters.update(
        {k: v for k, v in {"category": category, "publisher": publisher}.items() if v is not None}
    )
    return {
        "endpoint": ENDPOINT,
        "sort": "snapshot_order",
        "filters": filters,
        "secret": current_app.config["SECRET_KEY"],
        "now": _now(),
        "version": 2,
    }


def _identity() -> str:
    try:
        return read_versions(SCOPES).identity
    except (ValueError, TypeError, IndexError, OverflowError):
        raise RedisError("Search version identity unavailable.") from None


def _stable(expected: str) -> None:
    if _identity() != expected:
        raise SnapshotChanged("Search identity changed; restart the owning read.")


def _capture(
    reader: SearchReader, spec: SearchSpec, binding: str, before: str, now: datetime
) -> Snapshot:
    reuse = hashlib.sha256(
        json.dumps([binding, before, int(spec.epoch.timestamp())]).encode()
    ).hexdigest()
    existing = find_snapshot(reuse, binding)
    if existing is not None:
        _stable(before)
        return existing
    positions: list[tuple[str | int, ...]] = []
    size = 256
    result = db.session.execute(
        ranked_query(spec)
        .with_only_columns(Article.id)
        .limit(MAX_SNAPSHOT_ITEMS + 1)
        .execution_options(yield_per=500)
    )
    try:
        while True:
            reader.refresh_timeout()
            rows = result.fetchmany(500)
            reader.check()
            if not rows:
                break
            for row in rows:
                position = (row.id,)
                size += len(json.dumps(position, separators=(",", ":")).encode()) + 1
                if len(positions) >= MAX_SNAPSHOT_ITEMS or size > MAX_SNAPSHOT_BYTES:
                    raise SnapshotUnavailable("Search snapshot exceeds its capacity.")
                positions.append(position)
    finally:
        result.close()
    _stable(before)
    reader.check()
    return store_snapshot(reuse, binding, positions, now=now)


def _materialize(
    reader: SearchReader, spec: SearchSpec, snapshot: Snapshot, start: int, limit: int
) -> tuple[list[ArticleView], int | None]:
    found: list[tuple[int, ArticleView]] = []
    offset = start
    while offset < len(snapshot.positions) and len(found) <= limit:
        reader.check()
        chunk = snapshot.positions[offset : offset + 100]
        views = {a.id: a for a in reader.project(spec, [int(p[0]) for p in chunk])}
        for index, position in enumerate(chunk, offset + 1):
            if int(position[0]) in views:
                found.append((index, views[int(position[0])]))
                if len(found) > limit:
                    break
        offset += len(chunk)
    more = len(found) > limit
    return [a for _, a in found[:limit]], found[limit - 1][0] if more else None


def list_search_page(
    *,
    q: str,
    category: str | None = None,
    publisher: str | None = None,
    limit: int = 20,
    cursor: str | None = None,
    _cache: bool = False,
) -> dict[str, Any]:
    session = db.session()
    if session.in_transaction() or session.new or session.dirty or session.deleted:
        raise SearchUnavailable("Search requires a clean owning read session.")
    SearchQuerySchema().load(
        {
            "q": q,
            "limit": limit,
            **({"category": category} if category is not None else {}),
            **({"publisher": publisher} if publisher is not None else {}),
            **({"cursor": cursor} if cursor is not None else {}),
        }
    )
    budget = SearchBudget.start()
    for attempt in range(3):
        try:
            # Observe versions before the database snapshot starts, never label
            # an old REPEATABLE READ snapshot with a newly observed identity.
            before = _identity()
            with search_read(budget=budget) as reader:
                folded = reader.fold(q)
                generation = read_state().generation
                options = _options(folded.identity, generation, category, publisher)
                binding = cursor_binding(ENDPOINT, "snapshot_order", options["filters"])
                continuation = decode_cursor(cursor, **options) if cursor is not None else None
                spec = reader.prepare(
                    q=q,
                    category=category,
                    publisher=publisher,
                    _text=folded,
                    reference_time=datetime.fromtimestamp(response_cache.now(), UTC)
                    if _cache
                    else None,
                )
                start = 0
                snapshot = None
                if continuation is not None:
                    snapshot = load_snapshot(str(continuation.snapshot_id), binding, now=_now())
                    start = int(continuation.position[0])
                    if continuation.expires_at != snapshot.expires_at or not 1 <= start <= len(
                        snapshot.positions
                    ):
                        raise InvalidCursor("Search snapshot position/lifetime mismatch.")

                def check_snapshot(
                    selected: Snapshot, is_continuation: bool = continuation is not None
                ) -> None:
                    if any(len(p) != 1 for p in selected.positions):
                        if is_continuation:
                            raise InvalidCursor("Corrupt search snapshot; restart pagination.")
                        raise SnapshotUnavailable("Corrupt search snapshot; retry shortly.")

                def materialize(
                    spec: SearchSpec = spec,
                    binding: str = binding,
                    before: str = before,
                    options: dict[str, Any] = options,
                    start: int = start,
                    check_snapshot: Callable[[Snapshot], None] = check_snapshot,
                ) -> dict[str, Any]:
                    nonlocal snapshot
                    if snapshot is None:
                        snapshot = _capture(reader, spec, binding, before, now=options["now"])
                    check_snapshot(snapshot)
                    articles, boundary = _materialize(reader, spec, snapshot, start, limit)
                    token = (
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
                        "data": tuple(articles),
                        "meta": {
                            "next_cursor": token,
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
                        rank_epoch=spec.epoch.timestamp(),
                    )
                else:
                    body = materialize()
                _stable(before)
            # A fresh transaction verifies database generation even if a reset
            # did not publish Redis versions during the owning read.
            with search_read(budget=budget):
                if read_state().generation != generation:
                    raise SnapshotChanged("Search database generation changed.")
            _stable(before)
            budget.remaining_ms()
            finished = _now()
            if snapshot is None:
                raise SnapshotUnavailable("Search snapshot missing.")
            if snapshot.expires_at <= finished:
                if cursor is not None:
                    raise InvalidCursor("Search snapshot expired; restart pagination.")
                raise SnapshotUnavailable("Search snapshot expired during capture.")
            if _cache:
                try:
                    if load_snapshot(snapshot.id, binding, now=finished) != snapshot:
                        raise InvalidCursor("Search snapshot changed.")
                except InvalidCursor:
                    if cursor is not None:
                        raise
                    raise SnapshotChanged(
                        "Search snapshot disappeared during response fill."
                    ) from None
                _stable(before)
                budget.remaining_ms()
                if representation is not None:
                    select_representation(representation)
            observe_snapshot(snapshot)
            return body
        except SnapshotChanged:
            if attempt == 2:
                raise SearchUnavailable("Search changed repeatedly; retry shortly.") from None
        except RedisError:
            if cursor is not None:
                raise InvalidCursor("Search snapshot unavailable; restart pagination.") from None
            raise SnapshotUnavailable("Search snapshot store unavailable.") from None
    raise SearchUnavailable("Search navigation unavailable.")
