"""Explain the actual SQLAlchemy-generated public reads, with bound parameters."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from flask import Flask
from sqlalchemy import event, text

from app.core.public_versions import encode_update_version
from app.extensions import db
from app.services import public_articles, public_stories, updates
from app.services.arrivals import read_state


def capture_plans(app: Flask) -> dict[str, Any]:
    with app.app_context():
        state = read_state()
        boundary = max(0, state.watermark - 100)
        token = encode_update_version(
            state.generation,
            boundary,
            expires_at=datetime.now(UTC) + timedelta(hours=24),
            secret=app.config["SECRET_KEY"],
        )
        catchup_token = encode_update_version(
            state.generation,
            max(0, state.watermark - 10_000),
            expires_at=datetime.now(UTC) + timedelta(hours=24),
            secret=app.config["SECRET_KEY"],
        )
        page = public_articles.list_articles(limit=20)
        cursor = page["meta"]["next_cursor"]
        db.session.remove()
        operations: dict[str, Callable[[], object]] = {
            "articles_first_page": lambda: public_articles.list_articles(limit=20),
            "articles_continuation": lambda: public_articles.list_articles(limit=20, cursor=cursor),
            "articles_category_tag": lambda: public_articles.list_articles(
                limit=20, category="bench-cat-02", tag="bench-tag-014"
            ),
            "stories_ranked": lambda: public_stories.list_stories(limit=20),
            "updates_100_arrivals": lambda: updates.poll_updates(since=token),
            "updates_10000_arrivals": lambda: updates.poll_updates(since=catchup_token),
        }
        result: dict[str, Any] = {}
        for name, operation in operations.items():
            captured: list[tuple[str, Any]] = []

            def observe(conn, cursor, statement, parameters, context, executemany, bucket=captured):
                if statement.lstrip().upper().startswith(("SELECT", "WITH")):
                    bucket.append((statement, parameters))

            event.listen(db.engine, "before_cursor_execute", observe)
            try:
                operation()
            finally:
                event.remove(db.engine, "before_cursor_execute", observe)
                db.session.remove()
            explained = []
            with db.engine.connect() as connection:
                for statement, parameters in captured:
                    # Only a constant EXPLAIN prefix is added to trusted, captured
                    # SQLAlchemy SQL. Driver parameters stay bound, never interpolated.
                    plan = connection.exec_driver_sql(
                        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, parameters
                    ).scalar_one()
                    explained.append({"sql": statement, "parameters": parameters, "plan": plan})
            result[name] = {"statement_count": len(captured), "statements": explained}
        with db.engine.connect() as connection:
            settings = {
                name: connection.execute(text(statement)).scalar_one()
                for name, statement in {
                    "server_version": "SHOW server_version",
                    "shared_buffers": "SHOW shared_buffers",
                    "work_mem": "SHOW work_mem",
                    "max_connections": "SHOW max_connections",
                }.items()
            }
        return {
            "format": "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)",
            "settings": settings,
            "operations": result,
        }
