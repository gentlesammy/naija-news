"""Domain response policies; SQL and schemas stay outside the model-free cache."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import local
from typing import Any

from flask import current_app
from marshmallow import Schema, ValidationError
from sqlalchemy import select

from app.core import query_cache, response_cache
from app.core.http_cache import select_representation
from app.core.pagination import cursor_binding, decode_cursor
from app.core.response_cache import Representation
from app.core.snapshots import Snapshot, SnapshotUnavailable, load_snapshot
from app.errors import InvalidCursor
from app.extensions import db
from app.models.articles import Article
from app.schemas.articles import ArticleDetailSchema, ArticleListSchema
from app.schemas.categories import CategoryListSchema
from app.schemas.publishers import PublisherDetailSchema, PublisherListSchema
from app.schemas.search import SearchListSchema
from app.schemas.stories import StoryDetailSchema, StoryListSchema
from app.schemas.tags import TagDetailSchema, TagListSchema
from app.services.arrivals import read_state
from app.services.public_queries import ArticleView, CategoryView, PublisherView, TagView


@dataclass(frozen=True)
class Policy:
    schema: type[Schema]
    sort: str | None
    scopes: tuple[str, ...]
    filters: tuple[str, ...] = ()
    time_varying: bool = False


_NEWS = ("global", "categories", "tags", "publishers")
_POLICIES = {
    "v1.articles.list": Policy(
        ArticleListSchema, "published_desc", _NEWS, ("category", "tag", "publisher", "since")
    ),
    "v1.articles.detail": Policy(ArticleDetailSchema, None, _NEWS),
    "v1.categories.list": Policy(CategoryListSchema, "category_order", ("categories",)),
    "v1.tags.list": Policy(TagListSchema, "name_asc", ("tags",), ("kind", "q")),
    "v1.tags.detail": Policy(TagDetailSchema, None, ("tags",)),
    "v1.publishers.list": Policy(PublisherListSchema, "name_asc", ("publishers",)),
    "v1.publishers.detail": Policy(PublisherDetailSchema, None, ("publishers",)),
    "v1.stories.list": Policy(StoryListSchema, "snapshot_order", _NEWS, ("category", "tag"), True),
    "v1.stories.detail": Policy(StoryDetailSchema, "published_desc", _NEWS, time_varying=True),
}

RANKED_POLICIES = {
    "v1.search.list": Policy(SearchListSchema, "snapshot_order", _NEWS, time_varying=True),
    "v1.publishers.query": Policy(PublisherListSchema, "snapshot_order", ("publishers",)),
}


def _article_view(value: dict[str, Any]) -> ArticleView:
    return ArticleView(
        id=value["id"],
        title=value["title"],
        summary=value["summary"],
        url=value["url"],
        published_at=value["published_at"],
        publisher=PublisherView(**value["publisher"]),
        categories=tuple(CategoryView(**v) for v in value["categories"]),
        tags=tuple(TagView(**v) for v in value["tags"]),
        story_id=value["story_id"],
        image=None,
    )


def read_ranked(
    endpoint: str,
    *,
    options: dict[str, Any],
    identity: str,
    limit: int,
    cursor: str | None,
    snapshot: Snapshot | None,
    check: Callable[[], None],
    check_snapshot: Callable[[Snapshot], object],
    load: Callable[[], dict[str, Any]],
    rank_epoch: float | None = None,
) -> tuple[dict[str, Any], Representation, Snapshot]:
    """Called inside the navigation-owned read; final verification stays with its owner."""
    policy = RANKED_POLICIES[endpoint]
    schema = response_schema(policy.schema)
    binding = cursor_binding(endpoint, "snapshot_order", options["filters"])
    application = hashlib.sha256(
        (
            str(current_app.config["SQLALCHEMY_DATABASE_URI"])
            + "\0"
            + current_app.config["SECRET_KEY"]
        ).encode()
    ).hexdigest()
    variant = {
        "revision": 1,
        "endpoint": endpoint,
        "binding": binding,
        "limit": limit,
        "cursor": hashlib.sha256(cursor.encode()).hexdigest() if cursor else None,
        "snapshot": snapshot.id if snapshot else None,
        "mode": snapshot.positions[0][0]
        if endpoint == "v1.publishers.query" and snapshot is not None and snapshot.positions
        else None,
        "epoch": int(rank_epoch) // 5 if rank_epoch is not None else None,
        "application": application,
    }

    def validate(representation: Representation) -> None:
        try:
            body = schema.load(representation.payload)
        except ValidationError as exc:
            raise ValueError("Corrupt ranked response projection") from exc
        if len(representation.snapshots) != 1:
            raise ValueError("Ranked response must reference its original snapshot")
        selected = representation.snapshots[0]
        if selected.binding != binding or (snapshot is not None and selected.id != snapshot.id):
            raise ValueError("Ranked response snapshot mismatch")
        check_snapshot(selected)
        if (
            policy.time_varying
            and representation.identity is not None
            and (rank_epoch is None or representation.expires_at > rank_epoch + 5)
        ):
            raise ValueError("Search response crosses its original rank epoch")
        start = decode_cursor(cursor, **options).position[0] if cursor is not None else 0
        ordinal = {p[-1]: i for i, p in enumerate(selected.positions, 1)}
        positions = [ordinal.get(row["id"], 0) for row in body["data"]]
        if len(positions) > limit or any(
            a >= b for a, b in zip([int(start), *positions], positions, strict=False)
        ):
            raise ValueError("Cached result is outside its page boundary")
        meta = body["meta"]
        if meta["has_more"]:
            token = decode_cursor(meta["next_cursor"], **options)
            if (
                len(positions) != limit
                or token.snapshot_id != selected.id
                or (token.expires_at != selected.expires_at or token.position != (positions[-1],))
            ):
                raise ValueError("Cached continuation boundary mismatch")
        elif meta["next_cursor"] is not None:
            raise ValueError("Unexpected cached continuation")

    representation = query_cache.read_representation(
        variant=variant,
        identity=identity,
        check=check,
        load=lambda: dict(schema.dump(load())),
        validate=validate,
        time_varying=policy.time_varying,
        deadline=rank_epoch + 5 if rank_epoch is not None else None,
    )
    validate(representation)
    decoded = schema.load(representation.payload)
    restore = _article_view if endpoint == "v1.search.list" else lambda v: PublisherView(**v)
    return (
        {"data": tuple(restore(v) for v in decoded["data"]), "meta": decoded["meta"]},
        representation,
        representation.snapshots[0],
    )


class _ResponseSchemas(local):
    """Reuse contract fields without sharing mutable schema state across threads/apps."""

    def __init__(self) -> None:
        self.schemas: dict[type[Schema], Schema] = {}


def response_schema(schema_type: type[Schema]) -> Schema:
    registry: _ResponseSchemas | None = current_app.extensions.get("public_response_schemas")
    if registry is None:
        registry = _ResponseSchemas()
        registry = current_app.extensions.setdefault("public_response_schemas", registry)
    schema = registry.schemas.get(schema_type)
    if schema is None:
        schema = schema_type()
        registry.schemas[schema_type] = schema
    return schema


def read_public(
    endpoint: str, load: Callable[[], dict[str, Any]], **arguments: Any
) -> dict[str, Any]:
    if endpoint == "v1.publishers.list" and "q" in arguments:
        # Query navigation has its own binding and owning reads. Stage 5.7 must
        # select a distinct bounded policy before caching those representations.
        raise ValueError("Publisher query mode requires its own response-cache policy.")
    policy = _POLICIES[endpoint]
    schema = response_schema(policy.schema)
    # Never publish or reuse session-local, uncommitted state. Real HTTP requests
    # start with a clean owning session; callers with an existing transaction bypass.
    session = db.session()
    pristine = not session.in_transaction() and not (
        session.new or session.dirty or session.deleted
    )
    if not pristine and policy.sort in {"snapshot_order", "name_asc", "category_order"}:
        # Navigation IDs are shared too. Caller-local snapshots/changes cannot
        # enter that store, and this service cannot roll back the caller.
        raise SnapshotUnavailable("Snapshot navigation requires a clean owning read session.")
    normalized = {key: value for key, value in arguments.items() if value is not None}
    if policy.sort is not None:
        normalized.setdefault("limit", 20)
    if "since" in normalized:
        normalized["since"] = normalized["since"].astimezone(UTC).isoformat()
    current = response_cache.now()
    clock = datetime.fromtimestamp(current, UTC)
    filters = {key: normalized[key] for key in policy.filters if key in normalized}
    bound_endpoint = endpoint
    if endpoint == "v1.stories.detail":
        bound_endpoint = f"v1.stories.{arguments['story_id']}.members"
    deadline = None
    cursor = normalized.get("cursor")
    if cursor is not None:
        if policy.sort is None:
            raise InvalidCursor("This resource does not accept a cursor.")
        continuation = decode_cursor(
            cursor,
            endpoint=bound_endpoint,
            sort=policy.sort,
            filters=filters,
            secret=current_app.config["SECRET_KEY"],
            now=clock,
            version=2,
        )
        deadline = continuation.expires_at.timestamp()
        if policy.sort == "published_desc":
            state = read_state()
            if (
                continuation.generation != state.generation
                or continuation.watermark is None
                or continuation.watermark > state.watermark
            ):
                raise InvalidCursor("Traversal state changed; restart pagination.")
        else:
            if continuation.snapshot_id is None:
                raise InvalidCursor("Snapshot missing; restart pagination.")
            snapshot = load_snapshot(
                continuation.snapshot_id,
                cursor_binding(bound_endpoint, policy.sort, filters),
                now=clock,
            )
            position_valid = (
                1 <= int(continuation.position[0]) <= len(snapshot.positions)
                if policy.sort == "snapshot_order"
                else continuation.position in snapshot.positions
            )
            if continuation.expires_at != snapshot.expires_at or not position_valid:
                raise InvalidCursor("Snapshot position/lifetime mismatch.")
        normalized["cursor"] = hashlib.sha256(cursor.encode()).hexdigest()
    scopes = list(policy.scopes)
    scopes.extend(
        f"{key}:{normalized[key]}" for key in ("category", "tag", "publisher") if key in normalized
    )
    if endpoint == "v1.stories.detail":
        scopes.append(f"story:{arguments['story_id']}")
    elif endpoint == "v1.articles.detail":
        with session.no_autoflush:
            story_id = session.execute(
                select(Article.story_cluster_id).where(Article.id == arguments["article_id"])
            ).scalar_one_or_none()
        if story_id is not None:
            scopes.append(f"story:{story_id}")
    namespace = hashlib.sha256(
        (
            str(current_app.config["SQLALCHEMY_DATABASE_URI"])
            + "\0"
            + current_app.config["SECRET_KEY"]
        ).encode()
    ).hexdigest()
    variant = {
        "revision": 1,
        "endpoint": endpoint,
        "sort": policy.sort,
        "arguments": normalized,
        "application": namespace,
        "epoch": int(current) // 5 if policy.time_varying else None,
    }

    def materialize() -> dict[str, Any]:
        if pristine:
            # This path owns only read transactions. End any earlier attempt's
            # snapshot before reading again, including under REPEATABLE READ.
            # Caller-owned transactions took the bypass path below.
            session.rollback()
        return dict(schema.dump(load()))

    validated: tuple[dict[str, Any], dict[str, Any]] | None = None

    def validate(payload: dict[str, Any]) -> object:
        nonlocal validated
        try:
            decoded = dict(schema.load(payload))
        except ValidationError as exc:
            raise ValueError("Corrupt public cache projection") from exc
        validated = (payload, decoded)
        return decoded

    if pristine:
        representation = response_cache.read_representation(
            variant=variant,
            scopes=scopes,
            load=materialize,
            validate=validate,
            deadline=deadline,
            time_varying=policy.time_varying,
        )
    else:
        representation = Representation(materialize())
    select_representation(representation)
    # A verified hit has already been deserialized. Reuse only that exact payload;
    # version retries or a later materialization must not return an earlier value.
    if validated is not None and validated[0] is representation.payload:
        return validated[1]
    return dict(schema.load(representation.payload))
