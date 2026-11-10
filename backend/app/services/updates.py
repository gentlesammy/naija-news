"""Count committed first-public arrivals in one PostgreSQL statement snapshot."""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask import current_app
from sqlalchemy import func, literal, select
from sqlalchemy.sql.elements import ColumnElement

from app.core.public_versions import decode_update_version, encode_update_version
from app.errors import InvalidUpdateVersion, ServiceUnavailable
from app.extensions import db
from app.models.articles import Article
from app.models.public_reads import PublicReadState
from app.services.public_eligibility import eligible_article_ids


def poll_updates(*, since: str) -> dict[str, Any]:
    now = datetime.now(UTC)
    secret = current_app.config["SECRET_KEY"]
    version = None if since == "initial" else decode_update_version(since, secret=secret, now=now)
    with db.session.no_autoflush:
        state = (
            select(PublicReadState.generation, PublicReadState.last_arrival_seq)
            .where(PublicReadState.id == 1)
            .cte("observed_public_state")
        )
        count: ColumnElement[int]
        if version is None:
            count = literal(0)
        else:
            count = (
                select(func.count(Article.id))
                .where(
                    Article.public_arrival_seq > version.sequence,
                    Article.public_arrival_seq <= state.c.last_arrival_seq,
                    Article.id.in_(eligible_article_ids()),
                )
                .correlate(state)
                .scalar_subquery()
            )
        row = db.session.execute(
            select(state.c.generation, state.c.last_arrival_seq, count.label("new_count"))
        ).one_or_none()
        if row is None:
            raise ServiceUnavailable("Public read state is unavailable.")
        if version is not None and (
            version.generation != row.generation.hex or version.sequence > row.last_arrival_seq
        ):
            raise InvalidUpdateVersion("Update history changed; restart with since=initial.")
        return {
            "data": {
                "version": encode_update_version(
                    row.generation.hex,
                    row.last_arrival_seq,
                    expires_at=now + timedelta(hours=24),
                    secret=secret,
                ),
                "new_count": int(row.new_count),
            },
            "meta": {},
        }
