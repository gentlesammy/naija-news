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

from app.core import response_cache
from app.core.http_cache import select_representation
from app.core.pagination import cursor_binding, decode_cursor
from app.core.response_cache import Representation
from app.core.snapshots import SnapshotUnavailable, load_snapshot
from app.errors import InvalidCursor
from app.extensions import db
from app.models.articles import Article
from app.schemas.articles import ArticleDetailSchema, ArticleListSchema
from app.schemas.categories import CategoryListSchema
from app.schemas.publishers import PublisherDetailSchema, PublisherListSchema
from app.schemas.stories import StoryDetailSchema, StoryListSchema
from app.schemas.tags import TagDetailSchema, TagListSchema
from app.services.arrivals import read_state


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
