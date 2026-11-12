"""SQL-ranked stories with immutable order/scores and live public projections."""

import math
from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import Any

from flask import current_app
from sqlalchemy import Float, Numeric, Text, case, cast, func, literal, select

from app.core.pagination import Cursor, cursor_binding, decode_cursor, encode_cursor
from app.core.response_cache import observe_snapshot
from app.core.snapshots import SnapshotUnavailable, load_snapshot
from app.errors import InvalidCursor, NotFound, ValidationFailed
from app.extensions import db
from app.models.articles import Article
from app.models.categories import Category
from app.models.stories import StoryCluster
from app.services.public_articles import list_articles
from app.services.public_eligibility import eligible_article_ids
from app.services.public_queries import get_public_story, get_public_tag, project_stories
from app.services.public_snapshots import capture_snapshot, snapshot_id_rows


def _reference_time(now: datetime) -> datetime:
    return datetime.fromtimestamp(int(now.timestamp()) // 5 * 5, UTC)


def list_stories(
    *,
    limit: int = 20,
    cursor: str | None = None,
    category: str | None = None,
    tag: str | None = None,
) -> dict[str, Any]:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValidationFailed("Limit must be from 1 to 100.")
    now = datetime.now(UTC)
    filters = {k: v for k, v in {"category": category, "tag": tag}.items() if v is not None}
    binding = cursor_binding("v1.stories.list", "snapshot_order", filters)
    options: dict[str, Any] = {
        "endpoint": "v1.stories.list",
        "sort": "snapshot_order",
        "filters": filters,
        "secret": current_app.config["SECRET_KEY"],
        "now": now,
        "version": 2,
    }
    continuation = decode_cursor(cursor, **options) if cursor is not None else None
    snapshot = None
    start = 0
    if continuation is not None:
        if continuation.snapshot_id is None:
            raise InvalidCursor("Story snapshot missing; restart pagination.")
        snapshot = load_snapshot(continuation.snapshot_id, binding, now=now)
        ordinal = int(continuation.position[0])
        if continuation.expires_at != snapshot.expires_at or not 1 <= ordinal <= len(
            snapshot.positions
        ):
            raise InvalidCursor("Story snapshot position/lifetime mismatch.")
        start = ordinal
    with db.session.no_autoflush:
        category_id = None
        if category is not None:
            category_id = db.session.execute(
                select(Category.id).where(Category.slug == category)
            ).scalar_one_or_none()
            if category_id is None:
                raise NotFound("Category not found.")
        tag_id = get_public_tag(tag).id if tag is not None else None
        # Both filters must match the same eligible member. Ranking still counts
        # every public member, not merely the subset carrying matching metadata.
        matching = select(Article.story_cluster_id).where(
            Article.id.in_(eligible_article_ids(category_id=category_id, tag_id=tag_id))
        )
        if snapshot is None:
            grouped = (
                select(
                    Article.story_cluster_id.label("id"),
                    func.count(func.distinct(Article.publisher_id)).label("publishers"),
                    func.max(Article.published_at).label("updated"),
                )
                .where(Article.id.in_(eligible_article_ids()))
                .group_by(Article.story_cluster_id)
                .subquery()
            )
            age = func.greatest(
                0, func.extract("epoch", literal(_reference_time(now)) - grouped.c.updated) / 3600
            )
            half_lives = age / float(current_app.config["CLUSTERING_SCORE_HALF_LIFE_HOURS"])
            # Numeric power avoids PostgreSQL float underflow errors for ancient
            # rows; Python's existing decay also rounds to zero at >=1075 halves.
            decay = case(
                (half_lives >= 1075, 0.0),
                else_=cast(func.power(cast(2, Numeric), cast(-half_lives, Numeric)), Float),
            )
            score = (func.power(cast(grouped.c.publishers, Float), 0.8) * decay).label("score")
            ranked = (
                select(grouped.c.id, grouped.c.updated, score)
                .where(grouped.c.id.in_(matching))
                .subquery()
            )
            query = select(cast(ranked.c.score, Text), ranked.c.id).order_by(
                ranked.c.score.desc(), ranked.c.updated.desc(), ranked.c.id.desc()
            )
            snapshot = capture_snapshot(
                binding, ["global", "categories", "tags", "publishers"], query, now=now
            )
        observe_snapshot(snapshot)
        try:
            if any(len(p) != 2 or not isinstance(p[0], str) for p in snapshot.positions):
                raise ValueError("Invalid frozen story score")
            scores = {int(p[-1]): float(p[0]) for p in snapshot.positions}
            if any(not math.isfinite(value) or value < 0 for value in scores.values()):
                raise ValueError("Invalid frozen story score")
        except (ValueError, OverflowError) as exc:
            if continuation is not None:
                raise InvalidCursor("Corrupt story snapshot; restart pagination.") from exc
            raise SnapshotUnavailable("Story snapshot unavailable; retry shortly.") from exc
        if start >= len(snapshot.positions):
            return {"data": (), "meta": {"next_cursor": None, "has_more": False}}
        ordered = snapshot_id_rows(snapshot, start)
        rows = db.session.execute(
            select(StoryCluster.id, ordered.c.ordinal)
            .join(ordered, ordered.c.id == StoryCluster.id)
            .where(StoryCluster.id.in_(matching))
            .order_by(ordered.c.ordinal)
            .limit(limit + 1)
        ).all()
        page, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            next_cursor = encode_cursor(
                Cursor((start + page[-1].ordinal,), snapshot.expires_at, snapshot.id), **options
            )
        views = project_stories(
            [r.id for r in page], reference_time=_reference_time(snapshot.created_at)
        )
        return {
            "data": tuple(replace(view, score=scores[view.id]) for view in views),
            "meta": {"next_cursor": next_cursor, "has_more": more},
        }


def story_detail(story_id: int, *, limit: int = 20, cursor: str | None = None) -> dict[str, Any]:
    page = list_articles(limit=limit, cursor=cursor, _story_id=story_id)
    view = get_public_story(story_id, reference_time=_reference_time(datetime.now(UTC)))
    return {
        "data": {**asdict(view), "articles": page["data"]},
        "meta": {
            "next_cursor": page["meta"]["next_cursor"],
            "has_more": page["meta"]["has_more"],
        },
    }
