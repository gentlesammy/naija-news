"""Chronological public article reads with a commit-ordered traversal boundary."""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask import current_app
from sqlalchemy import select, tuple_

from app.core.pagination import Cursor, decode_cursor, encode_cursor
from app.core.public_versions import encode_update_version
from app.errors import InvalidCursor, NotFound, ValidationFailed
from app.extensions import db
from app.models.articles import Article
from app.models.categories import Category
from app.services.arrivals import read_state
from app.services.public_eligibility import eligible_article_ids
from app.services.public_queries import (
    get_public_article,
    get_public_publisher,
    get_public_tag,
    project_articles,
)


def list_articles(
    *,
    limit: int = 20,
    cursor: str | None = None,
    category: str | None = None,
    tag: str | None = None,
    publisher: str | None = None,
    since: datetime | None = None,
    _story_id: int | None = None,
) -> dict[str, Any]:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValidationFailed("Limit must be from 1 to 100.")
    if since is not None and since.utcoffset() is None:
        raise ValidationFailed("Publication bound must be timezone-aware.")
    now = datetime.now(UTC)
    filters = {
        k: v
        for k, v in {
            "category": category,
            "tag": tag,
            "publisher": publisher,
            "since": since.astimezone(UTC).isoformat() if since is not None else None,
        }.items()
        if v is not None
    }
    options: dict[str, Any] = {
        "endpoint": "v1.articles.list" if _story_id is None else f"v1.stories.{_story_id}.members",
        "sort": "published_desc",
        "filters": filters,
        "secret": current_app.config["SECRET_KEY"],
        "now": now,
        "version": 2,
    }
    # Authenticate and validate scope/expiry before even the state/filter SQL.
    continuation = decode_cursor(cursor, **options) if cursor is not None else None
    with db.session.no_autoflush:
        state = read_state()
        if continuation is not None:
            if (
                continuation.generation != state.generation
                or continuation.watermark is None
                or continuation.watermark > state.watermark
            ):
                raise InvalidCursor("Traversal state changed; restart pagination.")
            watermark = continuation.watermark
            expires = continuation.expires_at
        else:
            watermark, expires = state.watermark, now + timedelta(minutes=15)
        category_id = None
        if category is not None:
            category_id = db.session.execute(
                select(Category.id).where(Category.slug == category)
            ).scalar_one_or_none()
            if category_id is None:
                raise NotFound("Category not found.")
        tag_id = get_public_tag(tag).id if tag is not None else None
        publisher_id = get_public_publisher(publisher).id if publisher is not None else None
        query = (
            eligible_article_ids(
                category_id=category_id, tag_id=tag_id, publisher_id=publisher_id, since=since
            )
            .add_columns(Article.published_at)
            .where(Article.public_arrival_seq <= watermark)
        )
        if _story_id is not None:
            query = query.where(Article.story_cluster_id == _story_id)
        if continuation is not None:
            stamp, article_id = continuation.position
            query = query.where(
                tuple_(Article.published_at, Article.id)
                < tuple_(datetime.fromisoformat(str(stamp)), article_id)
            )
        rows = db.session.execute(
            query.order_by(Article.published_at.desc(), Article.id.desc()).limit(limit + 1)
        ).all()
        more = len(rows) > limit
        page = rows[:limit]
        next_cursor = None
        if more:
            last = page[-1]
            next_cursor = encode_cursor(
                Cursor(
                    (last.published_at.astimezone(UTC).isoformat(), last.id),
                    expires,
                    watermark=watermark,
                    generation=state.generation,
                ),
                **options,
            )
        return {
            "data": project_articles([row.id for row in page]),
            "meta": {
                "next_cursor": next_cursor,
                "has_more": more,
                "updates_version": encode_update_version(
                    state.generation,
                    watermark,
                    expires_at=now + timedelta(hours=24),
                    secret=current_app.config["SECRET_KEY"],
                ),
            },
        }


def article_detail(article_id: int) -> dict[str, Any]:
    return {"data": get_public_article(article_id), "meta": {}}
